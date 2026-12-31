"""Fixed API origins, explicit proxy selection, and one deadline per operation."""

import asyncio
import json
import logging
import socket
import ssl
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from importlib.metadata import version
from urllib.parse import quote
from uuid import UUID

import httpx

from ..domain.models import SEED, T8, Invalid

HOSTS = {SEED: "api.seedance.nz", T8: "ai.t8star.org"}
LIMITS = {SEED: (20, 10, 30), T8: (12, 6, 30), "download": (6, 3, 15)}
TIMES = {
    "upload": (15, 60, 120, 10),
    "estimate": (10, 30, 15, 10),
    "submit": (15, 120, 60, 10),
    "query": (10, 30, 10, 10),
    "sync": (15, None, 120, 10),
    "download": (15, 120, 15, 10),
}
ROOT = "/v1/image/generations"
PATHS = {
    SEED: {
        "upload": "/v1/files/upload",
        "estimate": ROOT + "/estimate",
        "submit": ROOT,
        "query": ROOT + "/",
    },
    T8: {
        "submit": "/v1/images/generations?async=true",
        "images": "/v1/images/generations",
        "flux": "/v1/images/generations",
        "chat": "/v1/chat/completions",
        "query": "/v1/images/tasks/",
    },
}
LOG = logging.getLogger(__name__)


def product():
    return version("zhenzhen-imagegen-mcp")


def limits(name):
    total, keep, expiry = LIMITS[name]
    return httpx.Limits(
        max_connections=total, max_keepalive_connections=keep, keepalive_expiry=expiry
    )


def timeout(op, remaining):
    return httpx.Timeout(tuple(min(remaining, x or remaining) for x in TIMES[op]))


def bypass(env):
    items = {}
    for k in ("NO_PROXY", "no_proxy"):
        for raw in env.get(k, "").split(","):
            val = raw.strip()
            if val == "[::1]":
                val = "::1"
            if val:
                items.setdefault(val.lower(), val)
    return ",".join(items.values())


def proxy(url, env):
    ignore = bypass(env)
    port = url.port or (443 if url.scheme == "https" else 80)
    host = f"{url.host}:{port}"
    if (
        "*" in ignore.split(",")
        or url.host in ignore.split(",")
        or any(
            h == suffix or h.endswith("." + suffix)
            for entry in ignore.split(",")
            if (suffix := entry.lower().removeprefix("*.").lstrip("."))
            for h in (host, url.host)
        )
    ):
        return None
    for k in (url.scheme + "_proxy", "all_proxy"):
        raw = env.get(k, env.get(k.upper()))
        if raw:
            try:
                parsed = httpx.URL(raw)
                if (
                    parsed.scheme in ("http", "https")
                    and parsed.host
                    and parsed.path == "/"
                    and not parsed.query
                    and not parsed.fragment
                ):
                    return raw
            except (httpx.InvalidURL, ValueError):
                pass
            raise Invalid("proxy", (), "PROXY_CONFIG_INVALID")
    return None


def tls(env, host=None):
    # For a pinned download, CONNECT uses the validated IP and TLS verifies the original host.
    class TargetTLS(ssl.SSLContext):
        def wrap_bio(
            self,
            incoming,
            outgoing,
            server_side=False,
            server_hostname=None,
            session=None,
        ):
            return super().wrap_bio(
                incoming,
                outgoing,
                server_side=server_side,
                server_hostname=host or server_hostname,
                session=session,
            )

    ctx = TargetTLS(ssl.PROTOCOL_TLS_CLIENT)
    ctx.load_default_certs()
    if env.get("SSL_CERT_FILE") or env.get("SSL_CERT_DIR"):
        try:
            ctx.load_verify_locations(
                cafile=env.get("SSL_CERT_FILE"), capath=env.get("SSL_CERT_DIR")
            )
        except OSError:
            raise Invalid("ca", (), "TLS_VERIFICATION_FAILED") from None
    return ctx


def authorize(url, account):
    if (
        url.scheme != "https"
        or url.host != HOSTS[account.provider]
        or url.port not in (None, 443)
        or url.userinfo
    ):
        raise Invalid("origin")
    return {
        "Authorization": "Bearer " + account.token,
        "Accept": "application/json",
        "User-Agent": "zhenzhen-imagegen-mcp/" + product(),
    }


class NetworkError(Exception):
    def __init__(
        self, phase, cause, *, safe=False, header=None, status=None, retry_after=None
    ):
        (
            self.phase,
            self.cause,
            self.safe,
            self.header,
            self.status,
            self.retry_after,
        ) = phase, cause, safe, header, status, retry_after
        self.details: dict = {}
        super().__init__(phase, cause)


def classify(op, exc):
    x = exc
    visited = set()
    while x and id(x) not in visited:
        visited.add(id(x))
        if isinstance(x, ssl.SSLError):
            return NetworkError(op, "TLS_VERIFICATION_FAILED")
        if isinstance(
            x, (ConnectionRefusedError, ConnectionAbortedError)
        ) and isinstance(exc, httpx.ConnectError):
            return NetworkError(op, "CONNECTION_INTERRUPTED", safe=True)
        if isinstance(x, socket.gaierror):
            return NetworkError(
                op, "DNS_RESOLUTION_FAILED", safe=x.errno == socket.EAI_AGAIN
            )
        x = x.__cause__ or x.__context__
    for cls, code, safe in [
        (httpx.ConnectTimeout, "CONNECT_TIMEOUT", True),
        (httpx.PoolTimeout, "POOL_TIMEOUT", True),
        (httpx.WriteTimeout, "WRITE_TIMEOUT", False),
        (httpx.ReadTimeout, "READ_TIMEOUT", False),
        (TimeoutError, "READ_TIMEOUT", False),
        (httpx.ProxyError, "PROXY_CONNECTION_FAILED", False),
        (httpx.ConnectError, "CONNECTION_INTERRUPTED", False),
    ]:
        if isinstance(exc, cls):
            return NetworkError(op, code, safe=safe)
    return NetworkError(op, "CONNECTION_INTERRUPTED")


def valid_id(key):
    return (
        isinstance(key, str)
        and 0 < len(key) <= 512
        and key.isprintable()
        and key.strip() == key
        and key not in (".", "..")
    )


@dataclass(frozen=True)
class Reply:
    status: int
    body: dict = field(repr=False)
    header: str | None = field(default=None, repr=False)
    retry_after: int | None = None
    quota: str | None = None


class Budget:
    def __init__(self):
        self.uses = {"upload": deque(), "estimate": deque()}
        self.blocked = {}

    def take(self, op, now):
        if op not in self.uses:
            return
        q = self.uses[op]
        while q and q[0] <= now - 86400:
            q.popleft()
        limit = 30 if op == "upload" else 120
        if (
            self.blocked.get(op, 0) > now
            or (len(q) >= limit and q[-limit] > now - 60)
            or (op == "upload" and len(q) >= 10000)
        ):
            raise NetworkError(op, "RATE_LIMITED")
        q.append(now)


class API:
    decode: Callable = staticmethod(asyncio.to_thread)

    def __init__(self, account, client, proxied):
        self.account, self.client, self.proxied = account, client, proxied
        self.last_checked_at: int | None = None
        self.remote_status = "unverified"
        self.budget = Budget()
        self.budget_clock = time.monotonic
        self.wall_clock = time.time
        self.upload_slots = asyncio.Semaphore(3)

    def check(self, ctx):
        if ctx.credential_identity != self.account.identity:
            raise Invalid("provider", (), "CREDENTIAL_IDENTITY_MISMATCH")

    async def request(
        self, op, ctx, body=None, *, remote=None, upload=None, maximum=None
    ):
        self.check(ctx)
        if op in {"submit", "chat", "images", "flux"} and not 1 <= ctx.attempt <= 3:
            raise Invalid("attempt")
        p = self.account.provider
        path = PATHS[p][op]
        if op == "query":
            if not isinstance(remote, str) or not valid_id(remote):
                raise Invalid("remote_task_id")
            path += quote(remote, safe="")
        url = httpx.URL("https://" + HOSTS[p] + path)
        headers = authorize(url, self.account)
        if op == "submit" and p == SEED:
            try:
                valid = str(UUID(ctx.idempotency_key)) == ctx.idempotency_key
            except (ValueError, AttributeError, TypeError):
                valid = False
            if not valid:
                raise Invalid("idempotency_key")
            headers["Idempotency-Key"] = ctx.idempotency_key
            if maximum:
                headers["X-Max-Cost"] = format(maximum.amount, "f")
        start = time.monotonic()
        remaining = ctx.deadline - start
        if remaining <= 0:
            raise NetworkError(op, "DEADLINE_EXCEEDED")
        method = "GET" if op == "query" else "POST"
        req = self.client.build_request(
            method,
            url,
            headers=headers,
            json=body,
            files={"file": upload} if upload else None,
            timeout=timeout(op if op in TIMES else "sync", remaining),
        )
        req.headers.pop("cookie", None)
        if not upload and int(req.headers.get("content-length", "0")) > (
            1048576 if p == SEED else 67108864
        ):
            raise Invalid("request", (), "REQUEST_TOO_LARGE")
        self.budget.take(op, self.budget_clock())
        header = status = None
        cause = None
        if op == "submit" and p == SEED and not ctx.save_id:
            raise Invalid("save_id")
        try:
            async with asyncio.timeout_at(ctx.deadline):
                res = await self.client.send(req, stream=True, follow_redirects=False)
                try:
                    status = res.status_code
                    if 300 <= status < 400:
                        raise NetworkError(op, "REDIRECT_REJECTED")
                    if op == "submit" and p == SEED:
                        ids = res.headers.get_list("X-Task-Id")
                        if ids:
                            if len(set(ids)) != 1 or not valid_id(ids[0]):
                                raise NetworkError(op, "CONFLICTING_TASK_ID")
                            await self.evidence(ctx, "header", ids[0])
                            header = ids[0]
                    delay = res.headers.get("retry-after", "")
                    retry = (
                        int(delay)
                        if delay.isascii() and delay.isdigit() and len(delay) < 10
                        else None
                    )
                    if status == 429 and retry and op in self.budget.uses:
                        self.budget.blocked[op] = self.budget_clock() + retry
                    data = bytearray()
                    async for part in res.aiter_bytes():
                        if len(data) + len(part) > (67108864 if p == T8 else 1048576):
                            raise NetworkError(op, "RESPONSE_TOO_LARGE")
                        data.extend(part)
                    try:
                        doc = json.loads(data, parse_float=Decimal)
                    except (ValueError, RecursionError):
                        doc = None
                    if not isinstance(doc, dict):
                        if 200 <= status < 300:
                            raise NetworkError(op, "INVALID_PROVIDER_RESPONSE")
                        doc = {}
                    if op == "submit" and p == SEED:
                        for k in ("task_id", "id"):
                            if valid_id(doc.get(k)):
                                saved_header, header = header, None
                                await self.evidence(ctx, k, doc[k])
                                header = saved_header
                    quota = res.headers.get("X-Prompt-Enhancement-Quota", "")
                    return Reply(
                        status,
                        doc,
                        header,
                        retry,
                        quota
                        if quota.replace(".", "", 1).isdigit() and len(quota) < 64
                        else None,
                    )
                finally:
                    await res.aclose()
        except NetworkError as err:
            failure = err
        except (OSError, httpx.HTTPError, httpx.InvalidURL) as err:
            failure = classify(op, err)
        finally:
            self.last_checked_at = int(self.wall_clock() * 1000)
            self.remote_status = (
                "authentication_failed"
                if status in (401, 403)
                else "rate_limited"
                if status == 429
                else "unavailable"
                if status is None or status >= 500
                else "reachable"
            )
            LOG.info(
                "provider=%s op=%s method=%s path=%s status=%s elapsed_ms=%d proxy=%s attempt=%s",
                p,
                op,
                method,
                PATHS[p][op],
                status,
                int((time.monotonic() - start) * 1000),
                self.proxied,
                getattr(ctx, "attempt", None),
                extra={
                    "event": "provider",
                    "provider": p,
                    "phase_name": op,
                    "http_status": status,
                    "elapsed_ms": int((time.monotonic() - start) * 1000),
                },
            )
        cause = failure.cause
        raise NetworkError(
            op,
            cause,
            safe=failure.safe and status is None,
            header=header,
            status=status,
        ) from None

    @staticmethod
    async def evidence(ctx, source, key):
        try:
            await ctx.save_id(source, key)
        except Exception:  # noqa: BLE001 - arbitrary persistence errors must not expose evidence
            raise NetworkError("submit", "EVIDENCE_WRITE_FAILED") from None
