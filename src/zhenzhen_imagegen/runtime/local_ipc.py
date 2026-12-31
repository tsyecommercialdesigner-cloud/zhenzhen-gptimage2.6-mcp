"""Authenticated, length-bounded loopback transport for a single backend."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import secrets
import struct
from collections.abc import Callable
from contextvars import ContextVar

interaction: ContextVar[Callable | None] = ContextVar("interaction", default=None)


async def confirm(message):
    callback = interaction.get()
    return await callback(message) if callback else None


MAX_FRAME = 4 * 1024 * 1024
HANDSHAKE_TIMEOUT = 5.0
PROTOCOL_VERSION = 2


class IPCError(RuntimeError):
    pass


class IPCIncompatible(IPCError):
    pass


class IPCOutcomeUnknown(IPCError):
    """A request may have been accepted; the caller must not replay it."""


def configuration_identity(config, config_dir, token: str, version: str) -> str:
    """Compare effective settings without publishing their secret values."""
    value = {
        "directory": str(config.data_dir.resolve()),
        "config_dir": str(config_dir.resolve()),
        "env_file": str(config.env_file.resolve()),
        "effective": config.identity,
        "schema": 5,
        "capabilities": 2,
        "service": "zhenzhen-imagegen-mcp",
        "version": version,
        "protocol": PROTOCOL_VERSION,
    }
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hmac.new(token.encode("utf-8"), encoded, hashlib.sha256).hexdigest()


async def read_frame(reader: asyncio.StreamReader, *, timeout: float) -> dict:
    try:
        async with asyncio.timeout(timeout):
            size = struct.unpack("!I", await reader.readexactly(4))[0]
            if size == 0 or size > MAX_FRAME:
                raise IPCError("invalid IPC frame length")
            payload = await reader.readexactly(size)
        value = json.loads(payload)
    except (
        UnicodeDecodeError,
        json.JSONDecodeError,
        asyncio.IncompleteReadError,
        TimeoutError,
        struct.error,
    ) as exc:
        raise IPCError("invalid or interrupted IPC frame") from exc
    if not isinstance(value, dict):
        raise IPCError("invalid IPC frame")
    return value


async def write_frame(
    writer: asyncio.StreamWriter, value: dict, *, timeout: float
) -> None:
    try:
        payload = json.dumps(
            value, default=str, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")
        if len(payload) > MAX_FRAME:
            raise IPCError("IPC frame exceeds limit")
        async with asyncio.timeout(timeout):
            writer.write(struct.pack("!I", len(payload)) + payload)
            await writer.drain()
    except (OSError, TimeoutError) as exc:
        raise IPCError("IPC connection closed") from exc


class IPCServer:
    def __init__(
        self, backend, token: str, identity: str, *, max_connections: int = 32
    ):
        self.backend = backend
        self.token = token
        self.identity = identity
        self.max_connections = max_connections
        self.connections = 0
        self.clients = 0
        self.writers: set[asyncio.StreamWriter] = set()
        self.tasks: set[asyncio.Task] = set()
        self.server = None
        self.closing = False
        self.stop_requested = asyncio.Event()
        self.local: dict[str, tuple] = {}

    async def start(self) -> int:
        self.server = await asyncio.start_server(
            self._accept, "127.0.0.1", 0, limit=MAX_FRAME + 4
        )
        return self.server.sockets[0].getsockname()[1]

    async def _accept(self, reader, writer):
        if self.closing or self.connections >= self.max_connections:
            writer.close()
            await writer.wait_closed()
            return
        self.connections += 1
        self.writers.add(writer)
        try:
            hello = await read_frame(reader, timeout=HANDSHAKE_TIMEOUT)
            token = hello.get("token")
            if not isinstance(token, str) or not hmac.compare_digest(token, self.token):
                return
            if (
                hello.get("protocol") != PROTOCOL_VERSION
                or hello.get("identity") != self.identity
            ):
                await write_frame(
                    writer, {"status": "incompatible"}, timeout=HANDSHAKE_TIMEOUT
                )
                return
            await write_frame(writer, {"status": "ready"}, timeout=HANDSHAKE_TIMEOUT)
            request = await read_frame(reader, timeout=HANDSHAKE_TIMEOUT)
            if self.closing:
                return
            if request == {"op": "ping"}:
                await write_frame(
                    writer, {"status": "ready"}, timeout=HANDSHAKE_TIMEOUT
                )
                return
            if request == {"op": "stop"}:
                await write_frame(
                    writer, {"status": "stopping"}, timeout=HANDSHAKE_TIMEOUT
                )
                self.stop_requested.set()
                return
            if request.get("op") in ("review", "approve", "decline"):
                plan = request.get("plan_id", "")
                entry = self.local.get(plan)
                if not entry or entry[0].done() or request.get("action") != entry[3]:
                    raise IPCError("inactive plan")
                if request["op"] == "review":
                    await write_frame(
                        writer, {"message": entry[1], "challenge": entry[2]}, timeout=5
                    )
                elif request.get("challenge") == entry[2]:
                    approved = request["op"] == "approve"
                    entry[0].set_result(approved)
                    await write_frame(writer, {"confirmed": approved}, timeout=5)
                return
            if request == {"op": "hold"}:
                await write_frame(writer, {"status": "held"}, timeout=HANDSHAKE_TIMEOUT)
                # The idle connection represents a live stdio frontend. EOF
                # releases it; it does not cancel accepted business calls.
                self.clients += 1
                try:
                    await reader.read(1)
                finally:
                    self.clients -= 1
                return
            if (
                request.get("op") != "call"
                or not isinstance(request.get("name"), str)
                or not isinstance(request.get("args"), dict)
            ):
                raise IPCError("invalid request")
            responses: dict[str, asyncio.Future] = {}

            local = asyncio.get_running_loop().create_future()

            async def ask(message):
                nonce = secrets.token_hex(24)
                responses[nonce] = asyncio.get_running_loop().create_future()
                try:
                    await write_frame(
                        writer,
                        {"status": "confirm", "nonce": nonce, "message": message},
                        timeout=5,
                    )
                    decision = await asyncio.wait_for(responses[nonce], 300)
                    if decision is not None:
                        return decision
                    if local.done():
                        return False
                    plan = secrets.token_hex(16)
                    action = {
                        "authorize_cleanup": "approve-cleanup",
                        "set_retention_policy": "enable-auto-cleanup",
                    }.get(request["name"], "approve-recovery")
                    permit = asyncio.get_running_loop().create_future()
                    self.local[plan] = (permit, message, secrets.token_hex(32), action)
                    local.set_result(
                        {
                            "ok": False,
                            "data": None,
                            "warnings": [],
                            "error": {
                                "code": "AUTHORIZATION_REQUIRED",
                                "message": "请在本机交互终端确认原操作，批准后可能执行首次收费提交。禁止重新发起生成。",
                                "plan_id": plan,
                                "expires_in_seconds": 300,
                                "next_action": f"zhenzhen-imagegen {action} --plan-id {plan} （需使用同一配置及数据目录）",
                                "retryable": False,
                            },
                        }
                    )
                    try:
                        return await asyncio.wait_for(permit, 300)
                    finally:
                        self.local.pop(plan, None)
                except (TimeoutError, IPCError):
                    return False
                finally:
                    responses.pop(nonce, None)

            token_ctx = interaction.set(ask)
            try:
                task = asyncio.create_task(
                    self.backend.call(request["name"], request["args"])
                )
            finally:
                interaction.reset(token_ctx)
            self.tasks.add(task)

            def finished(done):
                self.tasks.discard(done)
                if not done.cancelled():
                    done.exception()  # consume without logging sensitive arguments

            task.add_done_callback(finished)

            # EOF is not cancellation. Only an explicit MCP cancellation
            # frame cancels the waiting business coroutine, preserving the
            # scheduler's existing "no further attempts" cancellation rule.
            async def watch():
                try:
                    while True:
                        signal = await read_frame(reader, timeout=610)
                        if signal == {"op": "cancel"}:
                            task.cancel()
                            return
                        pending = responses.get(signal.get("nonce", ""))
                        if (
                            pending
                            and not pending.done()
                            and signal.get("op") == "decision"
                        ):
                            value = signal.get("allow")
                            pending.set_result(None if value is None else value is True)
                finally:
                    for pending in responses.values():
                        if not pending.done():
                            pending.set_result(False)

            watcher = asyncio.create_task(watch())
            try:
                await asyncio.wait((task, local), return_when=asyncio.FIRST_COMPLETED)
                result = local.result() if local.done() else await asyncio.shield(task)
            finally:
                if not watcher.done():
                    watcher.cancel()
                await asyncio.gather(watcher, return_exceptions=True)
            if request["name"] == "get_runtime_status" and result.get("ok"):
                result["data"]["service"]["clients"] = self.clients
            if isinstance(result.get("_preview"), bytes):
                result["_preview"] = {
                    "base64": base64.b64encode(result["_preview"]).decode("ascii")
                }
            await write_frame(
                writer, {"status": "ok", "result": result}, timeout=HANDSHAKE_TIMEOUT
            )
        except (IPCError, OSError, ValueError, RuntimeError, TypeError):
            return
        finally:
            self.connections -= 1
            self.writers.discard(writer)
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass

    async def close(self):
        self.closing = True
        for permit, *_ in list(self.local.values()):
            if not permit.done():
                permit.set_result(False)
        if self.server:
            self.server.close()
        # A frontend can outlive the owner. Release its hold before waiting
        # for the listening server's last transport to disconnect.
        for writer in tuple(self.writers):
            writer.close()
        active = tuple(self.tasks)
        for task in active:
            task.cancel()
        if active:
            await asyncio.gather(*active, return_exceptions=True)
        if self.server:
            await self.server.wait_closed()


async def connect(endpoint, identity: str):
    writer = None
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection("127.0.0.1", endpoint.port), HANDSHAKE_TIMEOUT
        )
        await write_frame(
            writer,
            {
                "token": endpoint.token,
                "identity": identity,
                "protocol": PROTOCOL_VERSION,
            },
            timeout=HANDSHAKE_TIMEOUT,
        )
        reply = await read_frame(reader, timeout=HANDSHAKE_TIMEOUT)
        if reply.get("status") == "incompatible":
            raise IPCIncompatible("backend configuration or protocol is incompatible")
        if reply.get("status") != "ready":
            raise IPCError("backend handshake failed")
        return reader, writer
    except BaseException:
        if writer is not None:
            writer.close()
            await writer.wait_closed()
        raise


class RemoteBackend:
    def __init__(self, endpoint, identity: str):
        self.endpoint, self.identity = endpoint, identity

    async def call(self, name, arguments):
        reader, writer = await connect(self.endpoint, self.identity)
        try:
            # Once writing begins, an interruption cannot distinguish whether
            # the backend accepted the request. Never retry it automatically.
            try:
                await write_frame(
                    writer,
                    {"op": "call", "name": name, "args": arguments},
                    timeout=HANDSHAKE_TIMEOUT,
                )
                reply = await read_frame(reader, timeout=610)
                while reply.get("status") == "confirm":
                    decision = await confirm(reply["message"])
                    await write_frame(
                        writer,
                        {"op": "decision", "allow": decision, "nonce": reply["nonce"]},
                        timeout=5,
                    )
                    reply = await read_frame(reader, timeout=610)
            except asyncio.CancelledError:
                try:
                    await asyncio.shield(
                        write_frame(writer, {"op": "cancel"}, timeout=1)
                    )
                except (IPCError, OSError):
                    pass
                raise
            except IPCError as exc:
                raise IPCOutcomeUnknown(
                    "query the original task or idempotency key"
                ) from exc
            if reply.get("status") != "ok" or not isinstance(reply.get("result"), dict):
                raise IPCOutcomeUnknown("query the original task or idempotency key")
            result = reply["result"]
            if isinstance(result.get("_preview"), dict):
                result["_preview"] = base64.b64decode(
                    result["_preview"]["base64"], validate=True
                )
            return result
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass
