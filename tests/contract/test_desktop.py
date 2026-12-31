"""P5: real stdio and loopback on isolated fixture data, no upstream access."""

import asyncio
import json
import os
import sys
from contextlib import asynccontextmanager
from importlib.metadata import version
from pathlib import Path

import httpx
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from test_artifact_pipeline import delivered
from test_scheduling import Lab

from zhenzhen_imagegen.bootstrap.composition import load_config, owned
from zhenzhen_imagegen.mcp_api.schemas.examples import EXAMPLES
from zhenzhen_imagegen.mcp_api.schemas.tools import TOOLS
from zhenzhen_imagegen.providers.registry import REGISTRY
from zhenzhen_imagegen.runtime.control import request_stop
from zhenzhen_imagegen.runtime.discovery import read_endpoint
from zhenzhen_imagegen.runtime.local_ipc import IPCServer, RemoteBackend, interaction


@asynccontextmanager
async def stdio(root, module):
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        in {
            "PATH",
            "SYSTEMROOT",
            "WINDIR",
            "TEMP",
            "TMP",
            "USERPROFILE",
            "HOME",
            "APPDATA",
            "LOCALAPPDATA",
            "PYTHONPATH",
            "PATHEXT",
        }
    }
    cmd = StdioServerParameters(
        command=sys.executable,
        args=["-m", module, "--config-dir", str(root), "--data-dir", str(root)],
        env=env,
    )
    async with stdio_client(cmd) as streams, ClientSession(*streams) as client:
        info = (await client.initialize()).serverInfo
        assert info.name == "zhenzhen-imagegen-mcp" and info.version == version(
            info.name
        )
        yield client


@pytest.mark.asyncio
async def test_stdio(tmp_path):
    root = tmp_path / "data"
    async with delivered(root, size="800x1024") as (_, _, tid):
        pass
    (root / ".env").write_text(
        "ZHENZHEN_IMAGE_API_KEY=test-only\nZHENZHEN_GPTIMAGEGEN_API_KEY=test-only\n"
    )
    try:
        async with (
            stdio(root, "zhenzhen_imagegen.mcp_api.main") as a,
            stdio(root, "zhenzhen_gptimage.mcp_api.main") as b,
        ):
            process = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "zhenzhen_imagegen.mcp_api.main",
                "status",
                "--json",
                "--config-dir",
                str(root),
                "--data-dir",
                str(root),
                stdout=asyncio.subprocess.PIPE,
            )
            stdout, _ = await process.communicate()
            report = json.loads(stdout)
            assert (
                process.returncode == 0
                and report["snapshot"]["service"]["clients"] == 2
            ), report
            assert report["snapshot"]["queue"]["generation_slots_held"] == 0
            tools = (await a.list_tools()).tools
            assert (
                len(tools) == 30
                and {t.name for t in tools} == TOOLS.keys() == EXAMPLES.keys()
            )
            for t in tools:
                assert t.description and t.inputSchema["examples"] == [EXAMPLES[t.name]]
                assert all(
                    v.get("description") for v in t.inputSchema["properties"].values()
                )
            assert len((await b.list_tools()).tools) == 30

            async def call(c, n, args):
                reply = await c.call_tool(n, args)
                assert (
                    reply.structuredContent
                    and reply.isError is not reply.structuredContent["ok"]
                ), str(reply)[:250]
                return reply.structuredContent

            assert (await call(a, "list_providers", {}))["data"][
                "default_provider"
            ] == "apiSeedanceNz"
            assert (await call(a, "get_capabilities", {}))["ok"]
            assert not (await call(a, "get_model_info", {"model": "absent"}))["ok"]
            for route in REGISTRY.models:
                out = await call(
                    a,
                    "get_model_info",
                    {"provider": route.provider, "model": route.model},
                )
                assert out["data"]["example"]["request"]["model"] == route.model
            assert (await call(a, "get_task", {"task_id": tid}))["data"][
                "status"
            ] == "succeeded"
            result = await call(a, "get_task", {"task_id": tid})
            warning = next(
                i
                for i in result["data"]["warning_details"]
                if i["code"] == "SIZE_MISMATCH"
            )
            assert (
                warning["actual_size"]["width"] == 796
                and warning["delta"]["width"] == -4
            )
            assert warning in result["warning_details"]
            img = await b.call_tool("get_image", {"task_id": tid})
            assert [x.type for x in img.content] == ["text", "image"]
            assert (
                img.structuredContent
                and Path(img.structuredContent["data"]["local_path"]).is_file()
            )
            assert (
                len(
                    (
                        await b.call_tool(
                            "get_image", {"task_id": tid, "include_preview": False}
                        )
                    ).content
                )
                == 1
            )
            resources = (await a.list_resources()).resources
            assert len(resources) == 11
            bodies = {
                str(r.uri): (await a.read_resource(r.uri)).contents[0]
                for r in resources
            }
            from mcp.types import TextResourceContents
            from pydantic import AnyUrl

            route = "zhenzhen-image-g-v2.6-flare"
            body = (
                await a.read_resource(
                    AnyUrl(f"imagegen://models/apiSeedanceNz/{route}")
                )
            ).contents[0]
            assert (
                isinstance(body, TextResourceContents)
                and json.loads(body.text)["data"]["example"]["request"]["model"]
                == route
            )
            old = bodies["gptimage://tool-guide"]
            new = bodies["imagegen://tool-examples"]
            assert isinstance(old, TextResourceContents) and isinstance(
                new, TextResourceContents
            )
            assert old.text == new.text
            assert len((await a.list_resource_templates()).resourceTemplates) == 1
            assert (
                await a.get_prompt(
                    "optimize_ecommerce_prompt",
                    {
                        "requirement": "cup",
                        "image_purpose": "banner",
                        "product_facts": "blue",
                    },
                )
            ).messages
            assert (
                await call(a, "save_prompt_template", EXAMPLES["save_prompt_template"])
            )["ok"]
            assert (
                await call(
                    b, "render_prompt_template", EXAMPLES["render_prompt_template"]
                )
            )["data"]["prompt"] == "Blue cup"
    finally:
        if (root / ".shared-backend" / "endpoint.json").exists():
            ep = read_endpoint(root)
            assert ep and await request_stop(ep, ep.identity)
            for _ in range(80):
                if not (root / "state.sqlite3-wal").exists():
                    break
                await asyncio.sleep(0.05)


@pytest.mark.asyncio
async def test_local_reference_reaches_scheduler(tmp_path):
    root = tmp_path / "db"
    (tmp_path / ".env").write_text("ZHENZHEN_IMAGE_API_KEY=offline\n")
    lab = Lab(root)
    ref = tmp_path / "ref.png"
    ref.write_bytes(lab.data)

    async def allow(message):
        return True

    async with owned(
        load_config(tmp_path, root),
        transport=lambda _: httpx.MockTransport(lab.handler),
        download=httpx.MockTransport(lambda req: httpx.Response(200, content=lab.data)),
    ) as backend:
        token = interaction.set(allow)
        try:
            req = dict(EXAMPLES["generate_image"]["request"])
            req["references"] = [{"local_path": str(ref)}]
            result = await backend.call(
                "generate_image", {"request": req, "wait": True}
            )
            assert result["ok"] and result["data"]["status"] == "succeeded", result
            assert lab.count["upload"] == lab.count["submit"] == 1
        finally:
            interaction.reset(token)


@pytest.mark.asyncio
async def test_real_graph(tmp_path):
    root = tmp_path / "db"
    tmp_path.joinpath(".env").write_text(
        "ZHENZHEN_IMAGE_API_KEY=offline\nZHENZHEN_GPTIMAGEGEN_API_KEY=offline\n"
    )
    lab = Lab(root)
    config = load_config(tmp_path, root)
    async with owned(
        config,
        transport=lambda _: httpx.MockTransport(lab.handler),
        download=httpx.MockTransport(lambda req: httpx.Response(200, content=lab.data)),
    ) as backend:
        server = IPCServer(backend, "token", "identity")
        from types import SimpleNamespace

        ep = SimpleNamespace(token="token", port=await server.start())
        client = RemoteBackend(ep, "identity")
        calls = []

        async def answer(message):
            calls.append(message)
            return len(calls) > 1

        token = interaction.set(answer)
        try:
            assert not (
                await client.call(
                    "generate_image", {**EXAMPLES["generate_image"], "approved": True}
                )
            )["ok"]
            data = await client.call("generate_image", EXAMPLES["generate_image"])
            assert data["ok"], data
            assert (
                not lab.count and data["data"]["next_action"]["tool"] == "recover_task"
            )
            tid = data["data"]["task_id"]
            timeout = await client.call(
                "wait_image_tasks", {"task_ids": [tid], "timeout_seconds": 1}
            )
            assert timeout["data"]["wait_timeout"] and not lab.count
            assert timeout["data"]["next_action"]["arguments"]["task_ids"] == [tid]
            pending = asyncio.create_task(
                client.call(
                    "wait_image_tasks", {"task_ids": [tid], "timeout_seconds": 15}
                )
            )
            await asyncio.sleep(0.1)
            pending.cancel()
            with pytest.raises(asyncio.CancelledError):
                await pending
            assert not lab.count
            assert (await client.call("recover_task", {"task_id": tid}))["ok"]
            out = await client.call(
                "wait_image_tasks", {"task_ids": [tid], "timeout_seconds": 16}
            )
            assert out["data"]["tasks"][0]["status"] == "succeeded", out
            assert lab.count["submit"] == 1
            assert (
                await client.call(
                    "export_image",
                    {"task_id": tid, "destination": str(tmp_path / "one.png")},
                )
            )["ok"]
            assert (tmp_path / "one.png").read_bytes() == lab.data
            assert (
                await client.call(
                    "estimate_image_cost", EXAMPLES["estimate_image_cost"]
                )
            )["ok"]
            assert lab.count["submit"] == 1
        finally:
            interaction.reset(token)
            await server.close()


def test_controls(tmp_path, monkeypatch):
    import shutil
    from types import SimpleNamespace

    from zhenzhen_imagegen.application.desktop import storage
    from zhenzhen_imagegen.bootstrap.config import options

    assert options(tmp_path).preview.enabled
    for bad in (
        "approved=true",
        "[concurrency]\nmax_downloads=4",
        "[storage]\nreference_total_mib=999",
        "[concurrency]\nmax_generation=true",
        "[preview]\nmax_bytes=1",
        "[maintenance]\ncleanup_check_interval_seconds=899",
    ):
        (tmp_path / "config.toml").write_text(bad)
        with pytest.raises(ValueError):
            options(tmp_path)
    for mib, status in [(8192, "normal"), (4096, "low"), (2048, "critical")]:
        monkeypatch.setattr(
            shutil,
            "disk_usage",
            lambda _, free=mib: SimpleNamespace(free=free * 1048576),
        )
        assert storage(tmp_path, 0)["status"] == status

    def fail(*args):
        raise OSError

    monkeypatch.setattr(shutil, "disk_usage", fail)
    assert storage(tmp_path, 0)["status"] == "exhausted"


@pytest.mark.asyncio
async def test_config_lifecycle(tmp_path, monkeypatch):
    from fastmcp import Client

    from zhenzhen_imagegen.bootstrap.composition import periodic
    from zhenzhen_imagegen.mcp_api.server import create
    from zhenzhen_imagegen.runtime.local_ipc import configuration_identity

    root = tmp_path / "db"
    async with delivered(root) as (_, _, tid):
        pass
    old = load_config(tmp_path, root)
    (tmp_path / "config.toml").write_text(
        "[preview]\nenabled=false\n[concurrency]\nmax_generation=1\nmax_unfinished=2\nmax_downloads=1"
    )
    new = load_config(tmp_path, root)
    assert old.options.preview.enabled and configuration_identity(
        old, tmp_path, "x", "1"
    ) != configuration_identity(new, tmp_path, "x", "1")
    async with owned(
        new, transport=lambda _: httpx.MockTransport(lambda _: pytest.fail("network"))
    ) as backend:
        async with Client(create(backend, resources=False)) as client:
            assert not await client.list_resources() and not await client.list_prompts()
            discovered = (
                await client.call_tool("list_providers", {})
            ).structured_content
            assert discovered and discovered["ok"]
            assert (
                len((await client.call_tool("get_image", {"task_id": tid})).content)
                == 1
            )
        import shutil
        from types import SimpleNamespace

        target = tmp_path / "other-volume"
        target.mkdir()
        real_usage = shutil.disk_usage

        def disk(path):
            if path == target:
                return SimpleNamespace(free=1)
            return real_usage(path)

        def forbidden(*args):
            pytest.fail("runtime status traversed directories")

        with monkeypatch.context() as mp:
            mp.setattr(shutil, "disk_usage", disk)
            mp.setattr(os, "scandir", forbidden)
            status = await backend.call("get_runtime_status", {})
            assert status["ok"] and status["data"]["storage"]["free_bytes"] != 1
            full = await backend.call(
                "export_image", {"task_id": tid, "destination": str(target / "one.png")}
            )
            assert full["error"]["code"] == "INSUFFICIENT_DISK_SPACE", full
            assert not (target / "one.png").exists()
            unmapped = await backend.call(
                "export_image", {"task_id": tid, "destination": "sandbox/one.png"}
            )
            assert unmapped["error"]["code"] == "HOST_PATH_UNMAPPED", unmapped
        for mode in ("degraded", "maintenance_required", "stopping", "ready"):
            backend.app.engine.mode = mode
            data = (await backend.call("get_runtime_status", {}))["data"]
            assert data["service"]["status"] == mode and data["queue"]["capacity"] == 2
            assert (
                data["queue"]["generation_limit"] == 1
                and data["workers"]["download_limit"] == 1
            )
            assert not data["retention"]["enabled"]
        assert not (await backend.call("get_runtime_status", {"approved": True}))["ok"]
    ticks = []

    class Timer:
        async def sweep(self):
            ticks.append("sweep")
            if len(ticks) == 2:
                raise OSError

        async def sleep(self, interval):
            if len(ticks) == 4:
                raise asyncio.CancelledError
            ticks.append(interval)

    clock = Timer()
    with pytest.raises(asyncio.CancelledError):
        await periodic(clock, 900, clock.sleep)
    assert ticks == [900, "sweep", 900, "sweep"]


def test_event_stream(tmp_path):
    import logging

    from zhenzhen_imagegen.bootstrap.config import Logging
    from zhenzhen_imagegen.domain.models import TaskStatus
    from zhenzhen_imagegen.runtime.events import events

    logger = logging.getLogger("zhenzhen_imagegen.scheduler")
    opts = Logging.model_validate({"level": "DEBUG"})
    with events(tmp_path, opts, REGISTRY.models, "0.2.1") as sink:
        for route in REGISTRY.models:
            for status in TaskStatus:
                logger.debug(
                    "SENTINEL",
                    extra={
                        "model": route.model,
                        "provider": route.provider,
                        "status": status,
                        "prompt": "SENTINEL",
                        "url": "https://invalid/?key=SENTINEL",
                    },
                )
        from logging.handlers import RotatingFileHandler

        assert isinstance(sink, RotatingFileHandler)
        sink.doRollover()
    path = tmp_path / "logs" / "imagegen.log.1"
    data = path.read_text()
    assert "SENTINEL" not in data
    rows = [json.loads(line) for line in data.splitlines()]
    assert {r.get("model") for r in rows if "model" in r} == {
        r.model for r in REGISTRY.models
    }
    assert {r.get("status") for r in rows if "status" in r} == set(TaskStatus)
    (tmp_path / "bad").mkdir()
    (tmp_path / "bad" / "logs").touch()
    with events(tmp_path / "bad", opts, REGISTRY.models, "0.2.1") as fallback:
        assert isinstance(fallback, logging.NullHandler)


@pytest.mark.asyncio
async def test_offline_cli(tmp_path):
    import subprocess

    root = tmp_path / "private-db"

    def run(action, *flags, legacy=False, expected=0):
        module = (
            "zhenzhen_gptimage.mcp_api.backend_control"
            if legacy
            else "zhenzhen_imagegen.mcp_api.main"
        )
        p = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                "-m",
                module,
                action,
                "--json",
                "--config-dir",
                str(tmp_path),
                "--data-dir",
                str(root),
                *flags,
            ],
            capture_output=True,
            check=False,
        )
        assert (
            b"SENTINEL" not in p.stdout + p.stderr
            and str(root).encode() not in p.stdout
        )
        assert p.returncode == expected, p.stderr[:250]
        return json.loads(p.stdout)

    (tmp_path / ".env").write_text("ZHENZHEN_IMAGE_API_KEY=SENTINEL\n")
    for cmd in ("status", "config-check", "upgrade-check", "storage", "doctor"):
        assert run(cmd)["version"] == "0.2.1"
        assert not root.exists()
    assert run("status", legacy=True)["runtime"] == "absent"
    async with delivered(root) as (_, _, _):
        pass
    path = root / "state.sqlite3"
    before = path.read_bytes()
    report = tmp_path / "diag.json"
    assert run("doctor")["checks"]["artifacts"]["status"] == "SKIPPED"
    data = run("doctor", "--deep", "--report", "--output", str(report))
    assert len(data["checks"]) == 9 and data["checked"] == 1 and not data["failures"]
    assert json.loads(report.read_text("utf8")) == data
    assert path.read_bytes() == before
    import sqlite3
    from contextlib import closing

    with closing(sqlite3.connect(path)) as db:
        db.execute("pragma user_version=99")
    conflict = path.read_bytes()
    assert run("upgrade-check", expected=1)["compatible"] is False
    bad = run("doctor", expected=1)
    assert (
        bad["checks"]["database"]["status"] == "FAIL"
        and bad["checks"]["tasks"]["status"] == "SKIPPED"
    )
    assert run("storage")["estimated"]
    assert path.read_bytes() == conflict


@pytest.mark.asyncio
async def test_ipc_controls(tmp_path):
    from types import SimpleNamespace

    from zhenzhen_imagegen.runtime.local_ipc import (
        MAX_FRAME,
        IPCError,
        IPCIncompatible,
        confirm,
        connect,
        read_frame,
        write_frame,
    )

    approvals = []

    class Service:
        async def call(self, name, args):
            if await confirm("本机审批") is True:
                approvals.append(name)
            return {"ok": True}

    server = IPCServer(Service(), "token", "identity")
    ep = SimpleNamespace(port=await server.start(), token="token")
    try:
        with pytest.raises(IPCIncompatible):
            await connect(ep, "other")

        async def op(**request):
            reader, writer = await connect(ep, "identity")
            try:
                await write_frame(writer, request, timeout=1)
                return await read_frame(reader, timeout=1)
            finally:
                writer.close()
                await writer.wait_closed()

        with pytest.raises(IPCError):
            await op(data="x" * MAX_FRAME)
        data = await RemoteBackend(ep, "identity").call("recover_task", {})
        assert not approvals and data["error"]["code"] == "AUTHORIZATION_REQUIRED"
        plan = data["error"]["plan_id"]
        review = await op(op="review", plan_id=plan, action="approve-recovery")
        assert not approvals
        assert (
            await op(
                op="approve",
                action="approve-recovery",
                plan_id=plan,
                challenge=review["challenge"],
            )
        )["confirmed"]
        await asyncio.sleep(0.01)
        assert approvals == ["recover_task"]
        with pytest.raises(IPCError):
            await op(op="review", plan_id=plan, action="approve-recovery")
        refused = await RemoteBackend(ep, "identity").call("recover_task", {})
        denied = refused["error"]["plan_id"]
        info = await op(op="review", plan_id=denied, action="approve-recovery")
        rejected = await op(
            op="decline",
            plan_id=denied,
            action="approve-recovery",
            challenge=info["challenge"],
        )
        assert rejected == {"confirmed": False}
        with pytest.raises(IPCError):
            await op(
                op="approve",
                plan_id=denied,
                action="approve-recovery",
                challenge=info["challenge"],
            )
        # Simulate a Desktop keeping the stdio bridge alive while stopping the owner.
        held, connection = await connect(ep, "identity")
        await write_frame(connection, {"op": "hold"}, timeout=1)
        assert (await read_frame(held, timeout=1))["status"] == "held"
        # A pending interaction belongs to the issuing instance, including
        # when a replacement backend is started for the same data directory.
        pending = await RemoteBackend(ep, "identity").call("recover_task", {})
        pending_id = pending["error"]["plan_id"]
        challenge = await op(op="review", plan_id=pending_id, action="approve-recovery")
        await asyncio.wait_for(server.close(), timeout=2)
        assert await asyncio.wait_for(held.read(), timeout=1) == b""
        connection.close()
        await connection.wait_closed()
        assert not server.tasks and not server.local
        server = IPCServer(Service(), "replacement", "new-identity")
        ep.port = await server.start()
        with pytest.raises((IPCError, EOFError, OSError)):
            await connect(ep, "identity")
        ep.token = "replacement"
        with pytest.raises(IPCIncompatible):
            await connect(ep, "identity")
        reader, writer = await connect(ep, "new-identity")
        try:
            await write_frame(
                writer,
                {
                    "op": "approve",
                    "action": "approve-recovery",
                    "plan_id": pending_id,
                    "challenge": challenge["challenge"],
                },
                timeout=1,
            )
            with pytest.raises(IPCError):
                await read_frame(reader, timeout=1)
        finally:
            writer.close()
            await writer.wait_closed()
        assert approvals == ["recover_task"]
    finally:
        await server.close()


def test_automatic_round():
    from zhenzhen_imagegen.repository.retention import automatic_round

    rows = [
        {
            "task_id": str(i),
            "image_index": 0,
            "created_at": i,
            "artifact_type": "static",
        }
        for i in range(102)
    ]
    assert automatic_round(rows[::-1]) == rows[:100]
    layers = [
        {
            "task_id": "layers",
            "image_index": i,
            "completed_at": 99,
            "artifact_type": "layer_group",
        }
        for i in range(3)
    ]
    assert automatic_round(layers + rows[:99]) == rows[:99]
    assert automatic_round(layers + rows[:97]) == rows[:97] + layers


@pytest.mark.asyncio
async def test_legacy_static(tmp_path):
    import hashlib
    from contextlib import closing

    from test_artifact_pipeline import image
    from test_v5_migration import legacy, m

    path = legacy(tmp_path, 4, "recovery_pending")
    source = tmp_path / "images" / "old.0.png"
    source.parent.mkdir()
    source.write_bytes(image((796, 800)))
    sha = m.file_hash(source)
    digest = hashlib.sha256(
        json.dumps([(0, sha, 796, 800)], separators=(",", ":")).encode()
    ).hexdigest()
    with closing(m.connect(path)) as db:
        db.execute(
            "UPDATE tasks SET error_category='SIZE_MISMATCH' WHERE task_id='old'"
        )
        db.execute(
            "insert into pending_image_artifacts values('old',0,?,?,'image/png',?,796,800,NULL,'{}')",
            (str(source), sha, source.stat().st_size),
        )
        db.execute("insert into static_size_candidates values('old',?,NULL)", (digest,))
    m.upgrade_locked(path)
    config = load_config(tmp_path, tmp_path)
    calls = []

    async def confirm(_):
        calls.append(1)
        return len(calls) > 1

    async with owned(
        config, transport=lambda _: httpx.MockTransport(Lab(tmp_path).handler)
    ) as backend:
        token = interaction.set(confirm)
        try:
            resp = await backend.call("get_task", {"task_id": "old"})
            args = {"task_id": "old", "candidate_digest": digest}
            assert resp["data"]["next_action"] == {
                "tool": "accept_static_size",
                "arguments": args,
            }, resp
            assert not (
                await backend.call(
                    "accept_static_size", {**args, "candidate_digest": sha}
                )
            )["ok"]
            assert not (await backend.call("accept_static_size", args))["ok"]
            for _ in range(2):
                out = await backend.call("accept_static_size", args)
                assert (
                    out["ok"]
                    and out["data"]["status"] == "succeeded"
                    and "SIZE_MISMATCH" in out["warnings"]
                ), out
            assert len(calls) == 2 and m.file_hash(source) == sha
        finally:
            interaction.reset(token)


@pytest.mark.asyncio
async def test_batch_confirm_and_slot(tmp_path, monkeypatch):
    import time
    from types import SimpleNamespace

    from zhenzhen_imagegen.application import desktop

    root = tmp_path / "db"
    (tmp_path / ".env").write_text("ZHENZHEN_IMAGE_API_KEY=offline\n")
    lab = Lab(root)

    async def fail(op, n, req):
        if op == "submit":
            raise httpx.ReadTimeout("SENTINEL")

    lab.hook = fail
    calls = []
    allow = True

    async def answer(message):
        calls.append(message)
        if allow and "估价" in message:
            clock.monotonic = time.monotonic
        return allow

    async with owned(
        load_config(tmp_path, root),
        transport=lambda _: httpx.MockTransport(lab.handler),
    ) as backend:
        token = interaction.set(answer)
        try:
            req = EXAMPLES["generate_image"]["request"]
            requests = [{**req, "idempotency_key": str(i)} for i in range(2)]
            result = await backend.call(
                "generate_batch", {"requests": requests, "wait": False}
            )
            assert result["ok"] and len(calls) == 1, result
            rows = result["data"]["items"]
            ids = [i["task"]["task_id"] for i in rows]
            status = {}
            for _ in range(80):
                status = await backend.call("get_task", {"task_id": ids[0]})
                if status["data"]["status"] == "unknown" and lab.count["submit"] == 2:
                    break
                await asyncio.sleep(0.1)
            assert lab.count["submit"] == 2 and status["data"]["status"] == "unknown", (
                status
            )
            assert "SENTINEL" not in json.dumps(status)
            args = {**EXAMPLES["close_task"], "task_id": ids[0]}
            allow = False
            assert not (await backend.call("close_task", {**args, "approved": True}))[
                "ok"
            ]
            assert not (await backend.call("close_task", args))["ok"]
            allow = True
            closed = await backend.call("close_task", args)
            assert closed["ok"] and closed["data"]["generation_slot_held"], closed
            release = {
                **args,
                "expected_status": "closed",
                "release_unresolved_slot": True,
            }
            allow = False
            assert not (await backend.call("close_task", release))["ok"]
            assert "超额" in calls[-1]
            allow = True
            released = await backend.call("close_task", release)
            assert (
                released["ok"]
                and not released["data"]["generation_slot_held"]
                and released["data"]["idempotency_key"] == "0"
            ), released
            ref = tmp_path / "ref.png"
            ref.write_bytes(lab.data)
            estimate = {
                "request": {
                    **EXAMPLES["estimate_image_cost"]["request"],
                    "references": [{"local_path": str(ref)}],
                }
            }
            allow = False
            await backend.call("estimate_image_cost", estimate)
            assert not lab.count["upload"] and "估价" in calls[-1], calls
            allow = True
            # Confirmation after 70s is within the 300s approval window.
            clock = SimpleNamespace(
                monotonic=lambda: time.monotonic() - 70, time=time.time
            )
            monkeypatch.setattr(desktop, "time", clock)
            quoted = await backend.call("estimate_image_cost", estimate)
            assert (
                quoted["ok"] and lab.count["upload"] == 1 and lab.count["submit"] == 2
            ), quoted
        finally:
            interaction.reset(token)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "stage", ["database", "logging", "remote", "scheduled", "desktop", "ready"]
)
async def test_graph_rollback(tmp_path, monkeypatch, stage):
    from zhenzhen_imagegen.bootstrap import composition

    root = tmp_path / "data"
    order = []
    config = load_config(tmp_path, root)

    def wrap(key, f):
        @asynccontextmanager
        async def wrapped(*args, **kwargs):
            async with f(*args, **kwargs) as instance:
                order.append(key)
                try:
                    if stage == key:
                        raise RuntimeError("injected")
                    yield instance
                finally:
                    order.append("-" + key)

        return wrapped

    def fail(*args):
        raise RuntimeError("injected")

    import zhenzhen_imagegen.runtime.events as logs

    with monkeypatch.context() as mp, pytest.raises(RuntimeError, match="injected"):
        for key, attr in [
            ("database", "database_owner"),
            ("remote", "remote_services"),
            ("scheduled", "scheduled_services"),
        ]:
            mp.setattr(composition, attr, wrap(key, getattr(composition, attr)))
        if stage == "logging":
            mp.setattr(logs, "events", fail)
        if stage == "desktop":
            from zhenzhen_imagegen.application import desktop

            mp.setattr(desktop, "Desktop", fail)
        async with owned(
            config,
            transport=lambda _: httpx.MockTransport(lambda _: pytest.fail("network")),
        ):
            assert stage == "ready"
            fail()
    names = [n for n in order if not n.startswith("-")]
    assert names and order == names + ["-" + n for n in reversed(names)]
    async with composition.database_owner(root) as db:
        assert (await db.fetchone("PRAGMA user_version"))[0] == 5


@pytest.mark.skipif(sys.platform != "win32", reason="Windows COM environment")
def test_wmi_boundary(tmp_path, monkeypatch):
    from unittest.mock import MagicMock

    import pythoncom
    import win32com.client

    from zhenzhen_imagegen.runtime.shared_launch import _start_windows_detached

    com = MagicMock()
    service = com.GetObject.return_value
    service.ExecMethod.side_effect = RuntimeError("SENTINEL")
    monkeypatch.setattr(win32com.client, "GetObject", com.GetObject)
    monkeypatch.setattr(pythoncom, "CoInitialize", com.init)
    monkeypatch.setattr(pythoncom, "CoUninitialize", com.close)
    monkeypatch.setenv("PRIVATE_SENTINEL", "SENTINEL")
    monkeypatch.setenv("NO_PROXY", "localhost,127.0.0.1,::1")
    monkeypatch.setenv("ZHENZHEN_IMAGE_API_KEY", "SENTINEL")
    with pytest.raises(RuntimeError) as error:
        _start_windows_detached(["python", "-m", "example"], tmp_path)
    assert "SENTINEL" not in str(error.value)
    startup = service.Get.return_value.SpawnInstance_.return_value
    env = startup.EnvironmentVariables
    assert "NO_PROXY=localhost,127.0.0.1,::1" in env
    assert "ZHENZHEN_IMAGE_API_KEY=SENTINEL" in env and not any(
        s.startswith("PRIVATE_SENTINEL=") for s in env
    )
    assert (
        "SENTINEL"
        not in service.Get.return_value.Methods_.return_value.InParameters.SpawnInstance_.return_value.CommandLine
    )
    com.init.assert_called_once()
    com.close.assert_called_once()
    assert not list(tmp_path.iterdir())


@pytest.mark.asyncio
async def test_no_key_offline(tmp_path, monkeypatch, capsys):
    from types import SimpleNamespace

    from zhenzhen_imagegen.bootstrap import composition, settings
    from zhenzhen_imagegen.maintenance.commands import execute
    from zhenzhen_imagegen.repository.desktop_queries import diagnostics
    from zhenzhen_imagegen.repository.migration import preflight

    def isolated(path, registered, *args, **kwargs):
        return settings.settings(path, registered, {}, lambda name: None)

    monkeypatch.setattr(composition, "settings", isolated)
    root = tmp_path / "absent"
    config = load_config(tmp_path, root)
    assert not any(config.providers.values())
    args = SimpleNamespace(
        action="doctor", output=None, report=False, deep=False, json=True
    )
    await execute(args, config, preflight, diagnostics)
    assert (
        json.loads(capsys.readouterr().out)["checks"]["credentials"]["status"]
        == "WARNING"
    )
    assert not root.exists()
    async with owned(config, transport=lambda _: pytest.fail("network")) as backend:
        assert (await backend.call("get_runtime_status", {}))["ok"]
        assert not (await backend.call("generate_image", EXAMPLES["generate_image"]))[
            "ok"
        ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "model,quality,missing",
    [
        ("zhenzhen-image-g-v2.5-flare", "low", False),
        ("zhenzhen-image-g-v2.6-sunburst", "medium", False),
        ("zhenzhen-image-g-v2.5-flare", "low", True),
        ("zhenzhen-image-g-v2.5-sunburst", "low", False),
        ("zhenzhen-image-g-v2.6-flare", "medium", False),
        ("zhenzhen-image-nb-2-lite", None, False),
    ],
)
async def test_double_delivery(tmp_path, model, quality, missing):
    root = tmp_path / "db"
    (tmp_path / ".env").write_text("ZHENZHEN_IMAGE_API_KEY=offline")
    lab = Lab(root)
    urls = ["https://example.org/0.png", "https://example.org/1.png"]
    bodies = []

    async def hook(op, idx, req):
        if op == "query":
            links = [None, urls[1]] if missing else urls
            return httpx.Response(
                200,
                json={
                    "data": {
                        "task_id": "id1",
                        "id": 123,
                        "status": "SUCCESS",
                        "result_url": urls[0],
                        "data": {
                            "content": {"image_url": urls[0], "image_urls": links}
                        },
                    }
                },
            )
        bodies.append(json.loads(req.content))

    lab.hook = hook

    async def allow(msg):
        return True

    async with owned(
        load_config(tmp_path, root),
        transport=lambda _: httpx.MockTransport(lab.handler),
        download=httpx.MockTransport(lambda req: httpx.Response(200, content=lab.data)),
    ) as backend:
        token = interaction.set(allow)
        try:
            info = (await backend.call("get_model_info", {"model": model}))["data"]
            assert info["max_enabled_n"] == 2
            req = info["double_example"]["request"]
            assert req.get("quality") == quality
            result = await backend.call(
                "generate_image", {"request": req, "wait": True}
            )
            assert result["ok"], result
            data = result["data"]
            assert data["status"] == ("recovery_pending" if missing else "succeeded"), (
                data
            )
            assert lab.count["estimate"] == lab.count["submit"] == 1
            assert bodies[0] == bodies[1] and bodies[0]["n"] == 2
            assert [x["image_index"] for x in data["images"]] == (
                [1] if missing else [0, 1]
            )
            folder = tmp_path / "export"
            folder.mkdir()
            exp = await backend.call(
                "export_images",
                {"task_id": data["task_id"], "destination_dir": str(folder)},
            )
            assert exp["ok"] and len(list(folder.iterdir())) == (1 if missing else 2), (
                exp
            )
            assert exp["data"]["missing_indices"] == ([0] if missing else []), exp
        finally:
            interaction.reset(token)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "case,category",
    [
        ("timeout", "REMOTE_GENERATION_TIMEOUT"),
        ("chat", "CHAT_MODEL_UNSUPPORTED"),
        ("estimate", "ESTIMATE_UNAVAILABLE"),
        ("proxy", "ARTIFACT_UNAVAILABLE"),
    ],
)
async def test_round_one_failures(tmp_path, case, category):
    from zhenzhen_imagegen.providers.network import NetworkError

    root = tmp_path / "db"
    (tmp_path / ".env").write_text(
        "ZHENZHEN_IMAGE_API_KEY=offline\nZHENZHEN_GPTIMAGEGEN_API_KEY=offline"
    )
    lab = Lab(root)

    async def hook(op, idx, req):
        if case == "timeout" and op == "query":
            return httpx.Response(
                200,
                json={
                    "data": {
                        "task_id": "id1",
                        "status": "FAILURE",
                        "fail_reason": "The generation service timed out. hidden-marker",
                        "usage": {"amount": 0, "currency": "¥"},
                    }
                },
            )
        if case == "estimate" and op == "estimate":
            return httpx.Response(200, json={"estimate_available": False})
        if case == "chat" and op == "submit":
            return httpx.Response(
                400,
                json={
                    "error": {
                        "message": "This model is not supported on the Chat Completions endpoint"
                    }
                },
            )

    lab.hook = hook
    blocked = True

    async def download(req):
        if blocked:
            raise NetworkError("download", "DOWNLOAD_PROXY_INTERRUPTED")
        return httpx.Response(200, content=lab.data)

    async def allow(msg):
        return True

    async with owned(
        load_config(tmp_path, root),
        transport=lambda _: httpx.MockTransport(lab.handler),
        download=httpx.MockTransport(download),
    ) as backend:
        token = interaction.set(allow)
        try:
            req: dict = {
                "idempotency_key": "round-one",
                "prompt": "cup",
                "model": "zhenzhen-image-g-v2.6-flare",
            }
            if case == "chat":
                req.pop("model")
                req.update(provider="aiT8starOrg", family="sunburst", channel="chat")
            if case == "estimate":
                req.update(
                    output_format="svg",
                    svg={"model": "gpt-5.4-mini"},
                    size="1536x1024",
                    max_cost={"currency": "CNY", "amount": "1"},
                )
            res = await backend.call("generate_image", {"request": req, "wait": True})
            assert res["ok"], res
            t = res["data"]
            assert (
                t["error_category"] == category
                and t["guidance"]
                and not t["resubmit_allowed"]
            ), t
            assert "hidden-marker" not in json.dumps(t)
            if case == "proxy":
                assert "NO_PROXY" in t["guidance"]
                blocked = False
                restored = await backend.call("recover_task", {"task_id": t["task_id"]})
                assert restored["ok"], restored
                done = await backend.call(
                    "wait_image_tasks",
                    {"task_ids": [t["task_id"]], "timeout_seconds": 10},
                )
                assert done["data"]["tasks"][0]["status"] == "succeeded", done
            assert lab.count["submit"] == (0 if case == "estimate" else 1)
        finally:
            interaction.reset(token)


@pytest.mark.asyncio
async def test_lowprice_gif_references_blocked_before_upload(tmp_path):
    root = tmp_path / "db"
    (tmp_path / ".env").write_text("ZHENZHEN_IMAGE_API_KEY=offline")
    lab = Lab(root)
    model = "zhenzhen-image-g-v2.6-lowprice"
    ref = tmp_path / "poster.png"
    ref.write_bytes(lab.data)
    async with owned(
        load_config(tmp_path, root),
        transport=lambda _: httpx.MockTransport(lab.handler),
    ) as backend:
        info = (await backend.call("get_model_info", {"model": model}))["data"]
        assert any("GIF is text only" in line for line in info["conditions"])
        for source in ({"local_path": str(ref)}, {"url": "https://example.org/a.png"}):
            req = {
                "model": model,
                "prompt": "cup",
                "idempotency_key": "a6",
                "output_format": "gif",
                "size": "auto",
                "resolution": "1k",
                "references": [source],
            }
            for tool, payload in (
                ("estimate_image_cost", {"request": req}),
                ("generate_image", {"request": req}),
                ("generate_batch", {"requests": [req]}),
            ):
                result = await backend.call(tool, payload)
                assert not result["ok"] and "references" in str(result["error"]), result
                assert not lab.count
