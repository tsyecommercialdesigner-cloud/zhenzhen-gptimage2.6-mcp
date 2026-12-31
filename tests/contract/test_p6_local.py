"""P6 isolated load checks. Extra samples opt in via P6_SAMPLES/P6_SECONDS."""

import asyncio
import json
import logging
import os
import sys
from contextlib import AsyncExitStack, asynccontextmanager
from math import ceil
from time import perf_counter
from types import SimpleNamespace

import httpx
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from test_artifact_pipeline import delivered
from test_scheduling import Lab

from zhenzhen_imagegen.bootstrap.composition import load_config, owned
from zhenzhen_imagegen.mcp_api.schemas.examples import EXAMPLES
from zhenzhen_imagegen.runtime.events import Stream
from zhenzhen_imagegen.runtime.local_ipc import IPCServer, RemoteBackend

pytestmark = pytest.mark.asyncio
SAMPLES = 100 if os.getenv("P6_SAMPLES") == "100" else 2


def stats(name, samples):
    values = sorted(samples)
    print(
        name,
        len(values),
        *[round(values[ceil(p * len(values)) - 1] * 1000, 2) for p in (0.5, 0.95, 1)],
    )


# The subprocess has no provider or credential reader. Its only client is
# the isolated IPC server in this test. Consent is simulated at this boundary.
BRIDGE = """
import asyncio,sys
from types import SimpleNamespace
from zhenzhen_imagegen.mcp_api import server
from zhenzhen_imagegen.runtime.local_ipc import RemoteBackend
async def allow(message):return True
server.ask=allow
ep=SimpleNamespace(port=int(sys.argv[1]),token='fixture')
asyncio.run(server.create(RemoteBackend(ep,'test')).run_async(transport='stdio',show_banner=False))
"""


@asynccontextmanager
async def bridge(ep):
    params = StdioServerParameters(
        command=sys.executable, args=["-c", BRIDGE, str(ep.port)]
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        yield client


async def call(client, name, args):
    result = (await client.call_tool(name, args)).structuredContent
    assert result and result["ok"], result
    return result["data"]


@asynccontextmanager
async def local(root, lab):
    (root / ".env").write_text(
        "ZHENZHEN_IMAGE_API_KEY=offline\nZHENZHEN_GPTIMAGEGEN_API_KEY=offline\n"
    )
    async with owned(
        load_config(root, root),
        transport=lambda _: httpx.MockTransport(lab.handler),
        download=httpx.MockTransport(lambda req: httpx.Response(200, content=lab.data)),
    ) as backend:
        server = IPCServer(backend, "fixture", "test")
        ep = SimpleNamespace(port=await server.start(), token="fixture")
        try:
            yield backend, ep
        finally:
            await server.close()


async def test_three_stdio(tmp_path):
    root = tmp_path / "db"
    async with delivered(root) as (_, _, original):
        pass
    (root / "config.toml").write_text('[logging]\nlevel="DEBUG"\n')
    lab = Lab(root)
    release = asyncio.Event()

    async def hook(op, n, req):
        if op == "query" and not release.is_set():
            return httpx.Response(
                200,
                json={
                    "data": {
                        "task_id": req.url.path.split("/")[-1],
                        "status": "IN_PROGRESS",
                    }
                },
            )

    lab.hook = hook
    async with local(root, lab) as (backend, ep), AsyncExitStack() as stack:
        clients = []
        for _ in range(3):
            start = perf_counter()
            client = await stack.enter_async_context(bridge(ep))
            print("bridge", perf_counter() - start)
            start = perf_counter()
            assert len((await client.list_tools()).tools) == 30
            print("discovery", perf_counter() - start)
            clients.append(client)
        a, b, c = clients
        request = EXAMPLES["generate_image"]["request"]
        queries = [
            ("list_providers", {}),
            ("get_capabilities", {}),
            ("get_model_info", {"model": request["model"]}),
            ("get_runtime_status", {}),
            ("get_task", {"task_id": original}),
            ("list_tasks", {}),
        ]
        await call(a, "save_prompt_template", EXAMPLES["save_prompt_template"])
        queries.extend(
            (k, EXAMPLES[k]) for k in ("get_prompt_template", "render_prompt_template")
        )

        async def measure(label):
            for tool, args in queries:
                await call(a, tool, args)
                series = []
                for j in range(SAMPLES):
                    start = perf_counter()
                    await call(clients[j % 3], tool, args)
                    series.append(perf_counter() - start)
                stats(label + " " + tool, series)

        await measure("idle")

        def payload(i):
            return {**request, "idempotency_key": f"p6-{i}"}

        async def batch(client, start, n):
            response = await call(
                client,
                "generate_batch",
                {
                    "requests": [payload(i) for i in range(start, start + n)],
                    "wait": False,
                },
            )
            return [x["task"]["task_id"] for x in response["items"]]

        groups = await asyncio.gather(batch(a, 0, 8), batch(b, 8, 6), batch(c, 14, 6))
        ids = [tid for group in groups for tid in group]
        assert len(set(ids)) == 20
        for _ in range(100):
            if lab.count["submit"] == 6:
                break
            await asyncio.sleep(0.05)

        async def full():
            status = await call(b, "get_runtime_status", {})
            assert (
                status["queue"]["unfinished"] == 20
                and status["queue"]["generation_slots_held"] == 6
            ), status
            assert lab.count["submit"] == 6

        await full()
        await measure("full")
        samples = []
        for i in range(SAMPLES):
            start = perf_counter()
            response = (
                await clients[i % 3].call_tool(
                    "generate_image", {"request": payload(20 + i), "wait": False}
                )
            ).structuredContent
            assert response and response["error"]["code"] == "QUEUE_FULL", response
            samples.append(perf_counter() - start)
        stats("rejection", samples)
        assert (
            await call(c, "generate_image", {"request": payload(0), "wait": False})
        )["task_id"] == ids[0]
        await call(b, "recover_task", {"task_id": original})
        dest = tmp_path / "export.png"
        assert (
            await call(
                a, "export_image", {"task_id": original, "destination": str(dest)}
            )
        )["file_verified"]
        await full()
        (sink,) = [
            h
            for h in logging.getLogger("zhenzhen_imagegen").handlers
            if isinstance(h, Stream)
        ]
        sink.doRollover()
        release.set()

        async def finish(tids):
            return await call(
                c, "wait_image_tasks", {"task_ids": tids, "timeout_seconds": 75}
            )

        result = await finish(ids)
        assert result["wait_completed"] and all(
            t["status"] == "succeeded" for t in result["tasks"]
        ), result
        assert lab.count["submit"] == 20
        assert (await call(b, "get_task", {"task_id": ids[0]}))["status"] == "succeeded"
        records = [
            json.loads(line)
            for log in (root / "logs").glob("imagegen.log*")
            for line in log.read_text(encoding="utf8").splitlines()
        ]
        assert all(
            isinstance(row["at"], int) and row["event"] and row["component"]
            for row in records
        )
        for phase in ("generation_submission", "remote_polling"):
            traced = {
                row["task_id"]: row["batch_id"]
                for row in records
                if row.get("phase") == phase and row.get("task_id") in ids
            }
            assert set(traced) == set(ids) and len(set(traced.values())) == 3
        assert any(
            row["component"] == "mcp_api" and row.get("task_id") == ids[0]
            for row in records
        )
        assert (await call(a, "get_runtime_status", {}))["queue"][
            "generation_slots_held"
        ] == 0
        print("calls", lab.count, "peak", backend.app.engine.peak)
        end = perf_counter() + (300 if os.getenv("P6_SECONDS") == "300" else 0)
        wave = 0
        while perf_counter() < end:
            wave += 1
            new = await batch(a, 10000 + wave * 20, 20)

            async def read_while_busy():
                for _ in range(5):
                    await call(b, "list_tasks", {})
                    await call(
                        a,
                        "export_image",
                        {"task_id": original, "destination": str(dest)},
                    )
                    await asyncio.sleep(0.5)

            done, _ = await asyncio.gather(finish(new), read_while_busy())
            assert done["wait_completed"] and all(
                t["status"] == "succeeded" for t in done["tasks"]
            )
            status = await call(c, "get_runtime_status", {})
            assert (
                status["queue"]["unfinished"]
                == status["queue"]["generation_slots_held"]
                == 0
            )
            assert lab.count["submit"] == 20 * (wave + 1)
            assert not any(backend.app.engine.active.values()) and not lab.pending
            print("wave", wave, lab.count, backend.app.engine.peak, flush=True)


def history(root, count):
    from contextlib import closing

    from zhenzhen_imagegen.repository import migration

    path = root / "state.sqlite3"
    migration.upgrade_locked(path)
    with closing(migration.connect(path)) as db:
        db.executescript(f"""
        BEGIN;
        CREATE TEMP TABLE n AS WITH RECURSIVE nums(i) AS (SELECT 0 UNION ALL SELECT i+1 FROM nums WHERE i+1<{count})
        SELECT i,'t'||i tid,'b'||(i/20) bid,CASE WHEN i%3=0 THEN 'failed' ELSE 'succeeded' END state FROM nums;
        INSERT INTO batches SELECT bid,i FROM n WHERE i%20=0;
        INSERT INTO tasks(task_id,batch_id,idempotency_key,provider,resolved_model,operation,provider_execution_mode,contract_version,snapshot_version,digest_version,expected_count,input_digest,resolved_digest,snapshot_json,status,created_at,updated_at,completed_at,deadline_at,attempt_count)
        SELECT tid,bid,'k'||i,CASE i%2 WHEN 0 THEN 'apiSeedanceNz' ELSE 'aiT8starOrg' END,
        CASE WHEN i%1000=2 THEN 'zhenzhen-image-nb-3-layer-decomposition' WHEN i%2=0 THEN 'zhenzhen-image-g-v2.6-flare' ELSE 'gpt-image-2.6-flare' END,
        CASE WHEN i%1000=2 THEN 'layer_decomposition' ELSE 'text_to_image' END,
        CASE i%2 WHEN 0 THEN 'async' ELSE 'sync' END,'v5',1,1,CASE WHEN i%1000=2 THEN 6 ELSE 1 END,
        printf('%064x',i),printf('%064x',i),'{{}}',state,i,i+2,i+2,i+600000,1 FROM n;
        INSERT INTO batch_items SELECT bid,i%20,tid,0 FROM n;
        INSERT INTO attempts(task_id,attempt_no,started_at,finished_at,submission_certainty)
        SELECT tid,1,i,i+1,'response_received' FROM n;
        INSERT INTO task_events(task_id,to_status,reason_code,created_at,event_type)
        SELECT tid,state,'fixture',i+2,'fixture' FROM n;
        INSERT INTO task_costs(task_id,estimate_status,estimated_amount,currency,settlement_status,actual_amount)
        SELECT tid,'available','1','CNY','settled','1' FROM n;
        INSERT INTO image_artifacts SELECT tid,j,'layer_group','images/'||tid||'.'||j||'.png','managed_relative',printf('%064x',i), 'image/png',10,4,4,NULL,i+2 FROM n CROSS JOIN
        (SELECT 0 j UNION ALL SELECT 1 UNION ALL SELECT 2 UNION ALL SELECT 3 UNION ALL SELECT 4 UNION ALL SELECT 5)
        WHERE i%1000=2 AND state='succeeded';
        INSERT INTO image_format_metadata SELECT task_id,image_index,json_object('z_index',image_index,'is_background',image_index=0) FROM image_artifacts;
        INSERT INTO artifact_cleanup_events SELECT local_path,task_id,image_index,local_path,sha256,bytes,'automatic',NULL,'deleted',NULL,100002,100003 FROM image_artifacts;
        INSERT INTO artifact_cleanup_status SELECT task_id,image_index,100003,local_path FROM image_artifacts;
        COMMIT;
        """)
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


@pytest.mark.parametrize("scale", [1000, 10000, 100000] if SAMPLES >= 100 else [1000])
async def test_history(tmp_path, scale):
    from zhenzhen_imagegen.repository import desktop_queries as dq
    from zhenzhen_imagegen.repository import queue

    history(tmp_path, scale)
    lab = Lab(tmp_path)
    async with local(tmp_path, lab) as (backend, ep):
        client = RemoteBackend(ep, "test")
        queries = {
            "id": {"task_id": "t2"},
            "key": {"idempotency_key": "k2"},
            "recent": {},
            "page": {"cursor": "20"},
            "pair": {"provider": "apiSeedanceNz", "status": "succeeded"},
            "batch": {"batch_id": "b0"},
            "load": {},
        }
        for name, args in queries.items():
            samples = []
            plans = []

            def timed(db, name=name, args=args, plans=plans, samples=samples):
                sql = []
                db.set_trace_callback(sql.append)
                try:
                    if name == "load":
                        queue.load(db)
                    else:
                        dq.tasks(db, args, 0)
                finally:
                    db.set_trace_callback(None)
                plans.extend(r[3] for r in db.execute("EXPLAIN QUERY PLAN " + sql[0]))
                if name == "load":
                    assert "SCAN tasks" not in plans, plans
                for _ in range(SAMPLES):
                    start = perf_counter()
                    if name == "load":
                        assert queue.load(db)["unfinished"] == 0
                    else:
                        rows, _ = dq.tasks(db, args, 0)
                        assert len(rows) == (1 if name in ("id", "key") else 20)
                    samples.append(perf_counter() - start)

            await backend.app.db.run(timed)
            print("plan", name, plans)
            stats(f"{scale} db {name}", samples)
            samples = []
            tool = (
                "get_runtime_status"
                if name == "load"
                else "get_task"
                if name in ("id", "key")
                else "list_tasks"
            )
            for _ in range(SAMPLES):
                start = perf_counter()
                response = await client.call(tool, args)
                assert response["ok"], response
                samples.append(perf_counter() - start)
            stats(f"{scale} ipc {name}", samples)
        assert not lab.count


@pytest.mark.parametrize("count", [1, 20])
async def test_admission_timeline(tmp_path, count, monkeypatch):
    """Client-side envelope includes stdio. Capture first ready item per batch."""
    import sqlite3
    from contextlib import closing

    from zhenzhen_imagegen.repository import queue

    lab = Lab(tmp_path)
    t = {}
    handler = lab.handler

    async def observe(request):
        if request.method != "POST" or request.url.path.endswith(
            ("upload", "estimate")
        ):
            return await handler(request)
        t.setdefault(6, perf_counter())
        result = await handler(request)
        t.setdefault(7, perf_counter())
        return result

    monkeypatch.setattr(lab, "handler", observe)
    async with local(tmp_path, lab) as (backend, ep), bridge(ep) as client:
        db = backend.app.db
        run = db.run

        async def timed(op, *args):
            if op is queue.admit:
                t[1] = perf_counter()
            result = await run(op, *args)
            if op is queue.admit:
                t[2] = perf_counter()
            elif op is queue.begin:
                t.setdefault(5, perf_counter())
            return result

        monkeypatch.setattr(db, "run", timed)
        engine = backend.app.engine
        prepare = engine.prepare

        async def ready(*args, **kwargs):
            t.setdefault(4, perf_counter())
            return await prepare(*args, **kwargs)

        monkeypatch.setattr(engine, "prepare", ready)
        requests = [
            {**EXAMPLES["generate_image"]["request"], "idempotency_key": f"t-{i}"}
            for i in range(count)
        ]
        tool, args = (
            ("generate_image", {"request": requests[0]})
            if count == 1
            else ("generate_batch", {"requests": requests})
        )
        t[0] = perf_counter()
        data = await call(client, tool, {**args, "wait": False})
        t[3] = perf_counter()
        ids = (
            [data["task_id"]]
            if count == 1
            else [x["task"]["task_id"] for x in data["items"]]
        )
        with closing(
            sqlite3.connect(
                (tmp_path / "state.sqlite3").as_uri() + "?mode=ro", uri=True
            )
        ) as reader:
            assert len(ids) == count and set(ids) == {
                r[0] for r in reader.execute("SELECT task_id FROM tasks")
            }
        assert t[0] <= t[1] <= t[2] <= t[3]
        for _ in range(200):
            if 7 in t:
                break
            await asyncio.sleep(0.05)
        assert t[2] <= t[4] <= t[5] <= t[6] <= t[7]
        print(
            "timeline",
            count,
            *[
                round((t[b] - t[a]) * 1000, 3)
                for a, b in ((0, 1), (1, 2), (0, 3), (2, 4), (4, 5), (5, 6), (6, 7))
            ],
        )


async def test_all_slot_states(tmp_path):
    from contextlib import closing

    from zhenzhen_imagegen.domain.models import TaskStatus
    from zhenzhen_imagegen.repository import migration, queue

    history(tmp_path, 20)
    with closing(migration.connect(tmp_path / "state.sqlite3")) as db:
        for status in TaskStatus:
            db.execute(
                "UPDATE tasks SET status=?,next_attempt_at=7,generation_slot_held=1 WHERE task_id='t0'",
                (status.value,),
            )
            stats = queue.load(db)
            assert stats["held"] == 1
            assert stats["unresolved"] == int(status.value in ("unknown", "closed"))
            assert stats["unfinished"] == int(
                status.value
                not in ("succeeded", "failed", "closed", "expired", "cancelled")
            )


async def test_unavailable_log_and_disguised_reference(tmp_path):
    from zhenzhen_imagegen.artifacts import local as files
    from zhenzhen_imagegen.domain.models import Invalid

    disguised = tmp_path / "private.png"
    disguised.write_text("FAKE_SECRET=not-an-image")
    with pytest.raises(Invalid) as rejected:
        files.References(tmp_path / "managed").resolve({"local_path": str(disguised)})
    assert "FAKE_SECRET" not in str(rejected.value)
    (tmp_path / "logs").touch()
    lab = Lab(tmp_path)
    async with local(tmp_path, lab) as (_, ep), bridge(ep) as client:
        data = await call(
            client, "generate_image", {**EXAMPLES["generate_image"], "wait": False}
        )
        done = await call(
            client,
            "wait_image_tasks",
            {"task_ids": [data["task_id"]], "timeout_seconds": 60},
        )
        assert done["wait_completed"] and done["tasks"][0]["status"] == "succeeded"
        assert lab.count["submit"] == 1 and not lab.count["upload"]
    assert (tmp_path / "logs").read_bytes() == b""
    async with local(tmp_path, lab) as (_, ep):
        reply = await RemoteBackend(ep, "test").call(
            "get_task", {"task_id": data["task_id"]}
        )
        assert reply["ok"] and reply["data"]["status"] == "succeeded"
        assert lab.count["submit"] == 1


async def test_sql_failure_phase(tmp_path):
    import sqlite3

    from test_sql_state import X

    from zhenzhen_imagegen.repository.admission import accept_batch

    lab = Lab(tmp_path)
    async with local(tmp_path, lab) as (backend, _):
        db = backend.app.db
        await db.run(
            lambda conn: conn.executescript("""
        CREATE TEMP TRIGGER deny BEFORE INSERT ON tasks
        BEGIN SELECT RAISE(ABORT, 'SQL_PRIVATE_SENTINEL'); END;
        """)
        )
        with pytest.raises(sqlite3.IntegrityError):
            await db.run(accept_batch, [X], 1)
        assert (await db.fetchone("SELECT count(*) FROM tasks"))[0] == 0
        assert not lab.count
    raw = (tmp_path / "logs" / "imagegen.log").read_text(encoding="utf8")
    assert "SQL_PRIVATE_SENTINEL" not in raw
    rows = [json.loads(line) for line in raw.splitlines()]
    assert any(
        r["event"] == "storage.write_failed"
        and r["component"] == "repository"
        and r["phase"] == "admission"
        and r["level"] == "ERROR"
        for r in rows
    )
