"""Fault injection via a shared owner, real v5 database and in-process transports."""

import asyncio
import itertools
import time
from collections import Counter
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from hashlib import sha256
from uuid import uuid4

import httpx
import pytest
from test_network_policy import T, services
from test_planning import G, P, R
from test_provider_transport import image

from zhenzhen_imagegen.application.planning import Planner
from zhenzhen_imagegen.application.preparation import Preparation
from zhenzhen_imagegen.application.services import (
    GenerationService,
    RecoveryService,
    RuntimeStatusService,
    TaskQueryService,
    TaskWaitService,
)
from zhenzhen_imagegen.bootstrap.composition import Remote, database_owner
from zhenzhen_imagegen.domain.models import Invalid, VerifiedAsset
from zhenzhen_imagegen.mcp_api.requests import command
from zhenzhen_imagegen.repository import queue as q
from zhenzhen_imagegen.repository.results import VerifiedFile
from zhenzhen_imagegen.repository.worker import DatabaseWorker
from zhenzhen_imagegen.scheduler.engine import Scheduler

pytestmark = pytest.mark.asyncio
DATA = image("blue")
SHA = sha256(DATA).hexdigest()


def cmd(n=1, start=0, model=G, **kwargs):
    if model == T:
        kwargs.update(size="1024x1024")
    items = [
        dict(prompt="blue", model=model, idempotency_key=str(i), **kwargs)
        for i in range(start, start + n)
    ]
    return command(P, "generate_batch", {"requests": items})


async def yes(*_):
    return True


class Lab:
    db: DatabaseWorker
    app: Remote
    hook: Callable[..., Awaitable[httpx.Response | None]] | None
    fault: Exception | None

    def __init__(self, root):
        self.root = root
        self.time = time.time()
        self.count = Counter()
        self.hook = None
        self.data = DATA
        self.pending = set()
        self.peak = 0
        self.disk = "normal"
        self.fault = None
        self.writes = []
        self.max_upload = 0
        self.uploads = 0

    def clock(self):
        return self.time

    async def sleep(self, seconds):
        self.time += seconds

    async def handler(self, req):
        path = req.url.path
        op = (
            "upload"
            if path.endswith("upload")
            else "estimate"
            if path.endswith("estimate")
            else "query"
            if req.method == "GET"
            else "submit"
        )
        self.count[op] += 1
        idx = self.count[op]
        if self.hook:
            result = await self.hook(op, idx, req)
            if result is not None:
                return result
        if op == "estimate":
            return httpx.Response(
                200, json={"estimate_available": True, "amount": "1", "currency": "CNY"}
            )
        if op == "upload":
            self.uploads += 1
            self.max_upload = max(self.max_upload, self.uploads)
            await asyncio.sleep(0.01)
            self.uploads -= 1
            return httpx.Response(
                200,
                json={
                    "url": "https://example.org/ref",
                    "size": len(DATA),
                    "expires_in": 86400,
                    "file_type": "image",
                },
            )
        if op == "submit":
            if req.url.host == "ai.t8star.org":
                return httpx.Response(200, json={"data": [{"b64_json": "YQ=="}]})
            identity = f"id{idx}"
            self.pending.add(identity)
            self.peak = max(self.peak, len(self.pending))
            await asyncio.sleep(0.004)
            return httpx.Response(200, json={"id": identity})
        identity = path.split("/")[-1]
        self.pending.discard(identity)
        return httpx.Response(
            200,
            json={
                "data": {
                    "task_id": identity,
                    "status": "SUCCESS",
                    "result_url": "https://example.org/test",
                }
            },
        )

    async def fetch(self, t, a, deadline):
        self.count["fetch"] += 1
        if self.fault:
            raise self.fault
        await asyncio.sleep(0.002)
        path = f"staging/{t['task_id']}.{a.image_index}.{uuid4()}.partial"
        (self.root / path).parent.mkdir(exist_ok=True)
        (self.root / path).write_bytes(DATA)
        self.writes.append(t["task_id"])
        return VerifiedFile(a.image_index, path, SHA, len(DATA), "image/png", 4, 4)

    async def read(self, a):
        return self.data

    async def restart(self):
        if hasattr(self, "s"):
            await self.s.stop()
        for api in self.app.apis.values():
            api.budget_clock = self.clock
            api.wall_clock = self.clock
        self.s = Scheduler(
            self.db,
            self.root,
            self.app.adapter,
            Preparation(self.read),
            self.fetch,
            clock=self.clock,
            mono=self.clock,
            sleep=self.sleep,
            uniform=lambda a, b: b if a == 3000 else a,
            health=lambda: self.disk,
        )
        await self.s.start(automatic=False)
        self.query = TaskQueryService(self.db, self.s.now)
        self.wait = TaskWaitService(self.query, self.s)
        self.gen = GenerationService(
            self.s,
            self.wait,
            lambda p: self.app.apis[p].account.identity,
            yes,
            "fixture-v1",
        )
        self.recovery = RecoveryService(self.s, yes)
        self.runtime = RuntimeStatusService(self.s)

    async def accept(self, c, auth=True, **opts):
        data = await self.gen.submit_requests(c, batch=len(c.items) > 1, **opts)
        ids = [t["task_id"] for t in data["tasks"]]
        if auth:
            await self.recovery.authorize(ids)
        return ids

    async def step(self, seconds=0):
        self.time += seconds
        await self.s.tick()
        await self.s.drain()
        assert self.s.mode == "ready", self.s.errors


@asynccontextmanager
async def lab(path):
    h = Lab(path)
    async with database_owner(path) as h.db, services(path, h.handler) as h.app:
        await h.restart()
        try:
            yield h
        finally:
            await h.s.stop()


async def test_capacity(tmp_path):
    async with lab(tmp_path) as h:
        ids = await h.accept(cmd(20))
        with pytest.raises(Invalid, match="QUEUE_FULL"):
            await h.accept(cmd(start=21))
        assert await h.accept(cmd(20)) == ids
        await h.step()
        assert h.count == {"submit": 6, "estimate": 20}
        assert (await h.runtime.status())["held"] == 6
        for _ in range(4):
            await h.step(5)
            await h.step()
        assert h.count["submit"] == h.count["query"] == len(h.writes) == 20
        assert h.peak == 6
        assert h.s.peak["download"] == 3
        assert all(t["status"] == "succeeded" for t in await h.query.read(ids))


async def test_single(tmp_path):
    async with lab(tmp_path) as h:
        ids = await h.accept(cmd(), auth=False)
        await h.step()
        assert not h.count
        assert await h.recovery.recover_task(ids[0])
        await h.step()
        assert h.count == {"submit": 1}
        await h.restart()
        await h.step(4)
        assert h.count == {"submit": 1}
        await h.step(1)
        await h.step()
        assert (await h.query.read(ids))[0]["status"] == "succeeded"
        assert h.count == {"submit": 1, "query": 1, "fetch": 1}


@pytest.mark.parametrize("model", [T, G])
@pytest.mark.parametrize("wait", [False, True])
async def test_wait(tmp_path, model, wait):
    from dataclasses import replace

    async with lab(tmp_path) as h:
        ids = await h.accept(cmd(model=model))
        ws = [asyncio.create_task(h.wait.wait(task_ids=ids)) for _ in range(3)]
        call = asyncio.create_task(
            h.gen.submit_requests(replace(cmd(model=model), wait=wait))
        )
        if not wait:
            await asyncio.wait_for(call, 5)
        else:
            await asyncio.sleep(0)
        assert call.done() != wait
        ws[0].cancel()
        await h.step()
        await h.step(5)
        await h.step()
        assert (await call)["wait_completed"] == (True if wait else None)
        assert all([(await w)[0] for w in ws[1:]])
        assert h.count["submit"] == 1 and h.count["query"] == int(model == G)


async def test_timeout_and_any(tmp_path):
    async with lab(tmp_path) as h:

        async def hook(op, n, req):
            if op == "submit" and n == 1:
                return httpx.Response(400, json={})

        h.hook = hook
        ids = await h.accept(cmd(2))
        await h.step()
        assert (await h.wait.wait(task_ids=ids, return_when="any"))[0]
        w = asyncio.create_task(h.wait.wait(task_ids=ids))
        await asyncio.sleep(0.01)
        h.time += 60
        h.s.notify()
        done, rows = await w
        assert (
            not done
            and rows[0]["status"] == "failed"
            and rows[1]["status"] == "running"
        )
        await h.step()
        await h.step()
        ok, updated = await h.wait.wait(task_ids=ids)
        assert (
            ok
            and updated[1]["deadline_at"] == rows[1]["deadline_at"]
            and h.count["submit"] == 2
        )


@pytest.mark.parametrize(
    "case", ["over", "missing", "currency", "hard", "within", "mixed"]
)
async def test_budget(tmp_path, case):
    from dataclasses import replace
    from decimal import Decimal

    from zhenzhen_imagegen.domain.models import Money

    async with lab(tmp_path) as h:

        async def hook(op, n, req):
            if case == "missing" and op == "estimate":
                return httpx.Response(200, json={"estimate_available": False})

        h.hook = hook
        c = cmd(2)
        if case == "mixed":
            c = replace(c, items=(c.items[0], cmd(start=2, model=T).items[0]))
        else:
            c = replace(
                c,
                max_total_cost=Money(
                    Decimal("1" if case == "over" else "2"),
                    "USD" if case == "currency" else "CNY",
                ),
            )
        ids = await h.accept(c, hard_limit=case == "hard")
        await h.step()
        assert h.count["submit"] == (2 if case in ("within", "mixed") else 0)
        if case == "mixed":
            assert (await h.query.read(ids))[1]["warnings"] == ["ESTIMATE_UNAVAILABLE"]
        elif case != "within":
            assert all(t["status"] == "failed" for t in await h.query.read(ids))


async def test_safe_retry_restart(tmp_path):
    async with lab(tmp_path) as h:
        keys = []

        async def hook(op, n, req):
            if op == "submit":
                keys.append(req.headers["idempotency-key"])
                raise httpx.PoolTimeout("blocked")

        h.hook = hook
        ids = await h.accept(cmd())
        for pause in (1, 2):
            await h.step()
            t = await h.db.run(q.read, ids[0])
            assert (
                t["next_attempt_at"] == h.s.now() + pause * 1000
                and not t["generation_slot_held"]
            )
            await h.restart()
            h.time += pause
        await h.step()
        await h.step(600)
        assert (
            len(keys) == 3
            and len(set(keys)) == 1
            and (await h.query.read(ids))[0]["status"] == "failed"
        )


async def test_unknown_release(tmp_path):
    async with lab(tmp_path) as h:

        async def hook(op, n, req):
            if op == "submit":
                raise httpx.ReadTimeout("secret-marker")

        h.hook = hook
        ids = await h.accept(cmd(6))
        await h.step()
        await h.recovery.close(ids[0], "unknown")
        await h.restart()
        await h.step(2500)
        assert (await h.runtime.status())["unresolved"] == 6
        await h.accept(cmd(start=9))
        await h.step()
        assert h.count["submit"] == 6 and not h.count["query"]
        results = await asyncio.gather(
            *(h.recovery.close(ids[0], "closed", True) for _ in range(3)),
            return_exceptions=True,
        )
        assert results.count(True) == 1
        await h.step()
        assert h.count["submit"] == 7 and (await h.runtime.status())["held"] == 6
        assert (await h.db.fetchone("SELECT count(*) FROM slot_release_records"))[
            0
        ] == 1
        assert (await h.query.get_task(ids[0]))["status"] == "closed"


async def test_late(tmp_path):
    async with lab(tmp_path) as h:
        ids = await h.accept(cmd(6))
        await h.step()
        await h.step(600)
        assert not h.count["query"]
        await h.restart()
        await h.step(59)
        assert not h.count["query"]
        await h.step(1)
        assert (
            h.s.peak["late"] == 2 and h.s.peak["query"] <= 2 and h.count["query"] == 6
        )
        assert not (await h.runtime.status())["held"]
        await h.step()
        assert all(t["status"] == "succeeded" for t in await h.query.read(ids))


@pytest.mark.parametrize("status", [401, 403, 404, 429, 503, 200])
async def test_poll(tmp_path, status):
    async with lab(tmp_path) as h:

        async def hook(op, n, req):
            if op == "query":
                return httpx.Response(
                    status,
                    headers={"Retry-After": "45"} if status == 429 else {},
                    content=b"oops",
                )

        h.hook = hook
        tid = (await h.accept(cmd()))[0]
        await h.step()
        pause = 5
        for i in range(5):
            await h.step(pause)
            r = await h.db.run(q.remote, tid)
            assert r
            if status in (401, 403) or status == 404 and i == 2:
                assert r["polling_paused_reason"]
                break
            pause = 45 if status == 429 else [5, 10, 20, 30, 30][i]
            assert r["next_poll_at"] == h.s.now() + pause * 1000
        n = h.count["query"]
        await h.step(2500)
        assert h.count["query"] == n and h.count["submit"] == 1
        assert (await h.runtime.status())["held"] == 1


def local(key="ref"):
    planner = Planner(R, resolve_asset=lambda _: VerifiedAsset(SHA, "image/png", 4, 4))
    return command(
        planner,
        "generate_image",
        {
            "request": {
                "model": G,
                "prompt": "blue",
                "references": [{"local_path": "D:/input.png"}],
                "idempotency_key": key,
            }
        },
    )


async def test_reference_dedup(tmp_path):
    async with lab(tmp_path) as h:
        await asyncio.gather(*(h.accept(local(str(i))) for i in range(3)))
        await h.step()
        assert h.count == {"upload": 1, "submit": 3}
        h.data = b"changed"
        tid = (await h.accept(local("changed")))[0]
        await h.step()
        assert h.count["submit"] == 3
        assert (await h.query.get_task(tid))[
            "error_category"
        ] == "REFERENCE_FILE_CHANGED"
        await h.restart()
        await h.step(5)
        assert h.count["query"] == 3


@pytest.mark.parametrize("body", [b"", b"rate limited"])
async def test_upload_and_expiry(tmp_path, body):
    async with lab(tmp_path) as h:
        attempts = []

        async def fail(op, n, req):
            if op == "upload":
                attempts.append(h.clock())
                return httpx.Response(429, headers={"Retry-After": "5"}, content=body)

        h.hook = fail
        ids = await h.accept(local(), auth=False)
        await h.step()
        assert not h.count
        await h.recovery.authorize(ids)
        await h.step()
        assert h.count == {"upload": 3}
        assert all(b - a >= 5 for a, b in itertools.pairwise(attempts))
        assert (await h.query.read(ids))[0]["attempt_count"] == 0
        await h.accept(
            cmd(
                references=[
                    {"url": f"https://example.org/a?expires={int(h.time) + 1700}"}
                ]
            )
        )
        await h.step()
        assert not h.count["submit"]


async def test_delivery_restart(tmp_path):
    async with lab(tmp_path) as h:
        tid = (await h.accept(cmd()))[0]
        await h.step()
        await h.step(5)
        h.fault = TimeoutError()
        await h.step()
        assert (await h.query.get_task(tid))[
            "status"
        ] == "recovery_pending" and h.count["fetch"] == 3
        await h.restart()
        await h.step(600)
        assert await h.recovery.recover_task(tid)
        h.fault = None
        await h.step()
        assert (await h.query.get_task(tid))["status"] == "succeeded"
        assert h.count["submit"] == 1 and len(h.writes) == 1


@pytest.mark.parametrize("saved", [False, True])
async def test_crash(tmp_path, saved):
    async with lab(tmp_path) as h:
        entered = asyncio.Event()

        class Stream(httpx.AsyncByteStream):
            async def __aiter__(self):
                entered.set()
                await asyncio.Event().wait()
                yield b""

        async def hook(op, n, req):
            if op == "submit":
                if saved:
                    return httpx.Response(
                        200, headers={"X-Task-Id": "known"}, stream=Stream()
                    )
                entered.set()
                await asyncio.Event().wait()

        h.hook = hook
        tid = (await h.accept(cmd()))[0]
        await h.s.tick()
        await asyncio.wait_for(entered.wait(), 3)
        await h.s.stop(0)
        await h.restart()
        await h.step(5)
        await h.step()
        assert h.count["submit"] == 1 and h.count["query"] == int(saved)
        assert (await h.query.get_task(tid))["status"] == (
            "succeeded" if saved else "unknown"
        )
        assert (await h.runtime.status())["held"] == int(not saved)
        assert (
            await h.db.fetchone(
                "SELECT count(*) FROM authorization_plans WHERE consumed_at IS NOT NULL"
            )
        )[0] == 1
        assert len(h.writes) == int(saved)
        assert not h.count["upload"] and not h.count["delete"]


async def test_race_and_confirmation(tmp_path):
    async with lab(tmp_path) as h:
        a, b, c = await asyncio.gather(*(h.accept(cmd(), auth=False) for _ in range(3)))
        assert a == b == c
        entered = asyncio.Event()

        async def ask(records):
            entered.set()
            await asyncio.Event().wait()
            return False

        call = asyncio.create_task(RecoveryService(h.s, ask).authorize(a))
        await entered.wait()
        assert (await h.query.get_task(a[0]))["pending_actions"] == ["submit"]
        call.cancel()
        with pytest.raises(asyncio.CancelledError):
            await call
        await h.restart()
        assert (await h.query.get_task(a[0]))["pending_actions"] == ["submit"]
        outcomes = await asyncio.gather(
            *(h.recovery.recover_task(a[0]) for _ in range(3)), return_exceptions=True
        )
        assert outcomes.count(True) == 1
        await asyncio.gather(*(h.s.tick() for _ in range(3)))
        await h.s.drain()
        assert h.count == {"submit": 1}


async def test_expired_and_disk(tmp_path):
    async with lab(tmp_path) as h:
        ids = await h.accept(cmd(), auth=False)
        records = await h.db.run(q.plans, ids, h.s.now())
        h.disk = "critical"
        await h.s.tick()
        assert h.s.mode == "degraded"
        with pytest.raises(Invalid):
            await h.accept(cmd(start=1))
        h.disk = "normal"
        h.time += 601
        await h.restart()
        with pytest.raises(Invalid):
            await h.db.run(q.approve, records, h.s.now())
        assert (await h.query.read(ids))[0]["status"] == "expired"
        h.s.mono = lambda: h.time + 90
        await h.s.tick()
        assert not h.s.open and not h.count


async def test_publication_cut(tmp_path, monkeypatch):
    from zhenzhen_imagegen.repository import results

    async with lab(tmp_path) as h:
        ids = await h.accept(cmd())
        await h.step()
        await h.step(5)

        def fault(*args):
            raise q.DatabaseError("disk error")

        with monkeypatch.context() as patch:
            patch.setattr(results, "publish_artifacts", fault)
            await h.s.tick()
            await h.s.drain()
            assert h.s.mode == "maintenance_required"
        assert len(list((tmp_path / "images").glob("*.png"))) == 1
        await h.restart()
        await h.step()
        assert (await h.query.read(ids))[0]["status"] == "succeeded"
        assert await h.accept(cmd()) == ids
        assert h.count == {"submit": 1, "query": 1, "fetch": 1}


async def test_three_clients_and_pressure(tmp_path):
    import json
    import sys

    async with lab(tmp_path) as h:

        async def client(index):
            # Three separate ingress processes. One owner receives all three commands.
            proc = await asyncio.create_subprocess_exec(
                sys.executable,
                "-I",
                "-c",
                """import json,sys
host=int(sys.argv[1])
items=[dict(model=sys.argv[2],prompt="blue",idempotency_key=f"{host}-{n}",size="1024x1024") for n in range(6 if host==0 else 7)]
print(json.dumps({"requests":items}),flush=True)
receipt=json.loads(sys.stdin.readline())
assert len(receipt)==len(items) and all(receipt)
""",
                str(index),
                T if index == 1 else G,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
            )
            assert proc.stdout and proc.stdin
            try:
                payload = json.loads(await asyncio.wait_for(proc.stdout.readline(), 5))
                accepted = await h.accept(command(P, "generate_batch", payload))
                proc.stdin.write(json.dumps(accepted).encode() + b"\n")
                await proc.stdin.drain()
                assert await asyncio.wait_for(proc.wait(), 5) == 0
                return accepted
            finally:
                proc.stdin.close()
                if proc.returncode is None:
                    proc.kill()
                    await proc.wait()

        ids = await asyncio.gather(*(client(i) for i in range(3)))
        assert len({tid for batch in ids for tid in batch}) == 20
        with pytest.raises(Invalid, match="QUEUE_FULL"):
            await h.accept(cmd(start=99))
        for _ in range(14):
            await h.step(5)
        assert h.count["submit"] == 20 and h.peak <= 6 and h.s.peak["submit"] <= 6
        assert h.s.peak["query"] <= 6 and h.s.peak["download"] <= 3
        assert not (await h.runtime.status())["unfinished"]
        assert not any(h.s.active.values())


async def test_operator_quote_and_partial(tmp_path):
    from zhenzhen_imagegen.application.services import EstimationService
    from zhenzhen_imagegen.domain.models import CostEstimate

    async with lab(tmp_path) as h:

        async def price(item):
            return CostEstimate("unavailable")

        report = await EstimationService(price).estimate(cmd(2).items)
        assert (
            not report["estimate_complete"]
            and not h.count
            and not (await h.runtime.status())["unfinished"]
        )
        ids = await h.accept(cmd(2), auth=False)
        await h.recovery.authorize(ids[:1])
        await h.step()
        assert not h.count
        await h.recovery.authorize(ids[1:])

        async def partial(op, n, req):
            if op == "submit" and n == 2:
                return httpx.Response(503, json={})

        h.hook = partial
        await h.step()
        await h.step(5)
        await h.step()
        assert {t["status"] for t in await h.query.read(ids)} == {
            "unknown",
            "succeeded",
        }
        assert h.count["submit"] == 2
        status = await h.runtime.status()
        assert (
            status["held"] == status["unresolved"] == 1
            and status["last_delivery"]
            and status["last_submit"]
        )
        assert (
            h.s.recent["remote_polling"]["attempt_id"]
            and h.s.recent["generation_submission"]["backend_instance_id"]
            == h.s.instance
        )


async def test_late_manual(tmp_path):
    async with lab(tmp_path) as h:
        tid = (await h.accept(cmd()))[0]
        h.s.uniform = lambda a, b: a
        await h.step()
        r = await h.db.run(q.remote, tid)
        assert r and r["next_poll_at"] == h.s.now() + 3000
        await h.step(2401)
        assert (await h.query.get_task(tid))["status"] == "unknown"
        assert not h.count["query"]
        await h.recovery.recover_task(tid)
        await h.step()
        await h.step()
        assert (await h.query.get_task(tid))["status"] == "succeeded"
        assert h.count == {"query": 1, "submit": 1, "fetch": 1}


async def test_usage_and_group_order():
    from zhenzhen_imagegen.providers.network import Budget, NetworkError
    from zhenzhen_imagegen.scheduler.engine import download_order
    from zhenzhen_imagegen.scheduler.execution import lifetime

    budget = Budget()
    for i in range(10000):
        budget.take("upload", i * 3)
    with pytest.raises(NetworkError):
        budget.take("upload", 50000)
    budget.take("upload", 86400)
    low = lifetime("zhenzhen-image-nb-2.1-lowprice")
    normal = lifetime(G)
    assert low == 7200000 and normal == 86400000
    order = list(
        download_order(
            [
                ((normal, 1), {"batch_id": "a", "i": 1}),
                ((normal, 2), {"batch_id": "a", "i": 2}),
                ((normal, 3), {"batch_id": "b", "i": 3}),
                ((low, 4), {"batch_id": "c", "i": 4}),
            ]
        )
    )
    assert [t["i"] for t in order] == [4, 1, 3, 2]


async def test_stop_during_query(tmp_path):
    async with lab(tmp_path) as h:
        tid = (await h.accept(cmd()))[0]
        await h.step()
        gate = asyncio.Event()

        async def stall(op, n, req):
            if op == "query":
                gate.set()
                await asyncio.Event().wait()

        h.hook = stall
        h.time += 5
        await h.s.tick()
        await asyncio.wait_for(gate.wait(), 3)
        await asyncio.gather(*(h.s.tick() for _ in range(3)))
        assert not await h.recovery.recover_task(tid)
        assert h.count["query"] == 1
        await h.s.stop(0)
        h.hook = None
        await h.restart()
        await h.step(5)
        await h.step()
        assert h.count == {"submit": 1, "query": 2, "fetch": 1}


async def test_approval_content_and_version(tmp_path):
    from dataclasses import replace

    async with lab(tmp_path) as h:
        ids = await h.accept(cmd(enhance_prompt=True), auth=False)
        grants = await h.db.run(q.plans, ids, h.s.now())
        assert len(grants) == 2
        for override in (
            {"version": 1},
            {"request_digest": "b" * 64},
            {"credential_identity": "other"},
        ):
            bad = replace(grants[1], scope=replace(grants[1].scope, **override))
            with pytest.raises(Invalid):
                await h.db.run(q.approve, [grants[0], bad], h.s.now())
            assert not h.count
            assert len(await h.db.run(q.plans, ids, h.s.now())) == 2
        await h.db.run(q.approve, grants, h.s.now())
        with pytest.raises(Invalid):
            await h.db.run(q.approve, grants, h.s.now())
        await h.step()
        assert h.count == {"submit": 1}


async def test_automatic_owner(tmp_path):
    from zhenzhen_imagegen.application.services import (
        ExportService,
        RetentionService,
        TemplateService,
    )
    from zhenzhen_imagegen.bootstrap.composition import scheduled_services

    h = Lab(tmp_path)
    async with (
        database_owner(tmp_path) as db,
        services(tmp_path, h.handler) as remote,
        scheduled_services(
            db,
            tmp_path,
            remote,
            contract="fixture",
            read=h.read,
            fetch=h.fetch,
            reserve=yes,
            health=lambda: "normal",
            confirm=yes,
            quote=yes,
            exports=ExportService(yes, yes, yes),
            retention=RetentionService(yes, yes, yes),
            templates=TemplateService(yes, yes, yes, yes),
        ) as use,
    ):
        data = await use.generation.submit_requests(cmd(model=T))
        tid = data["tasks"][0]["task_id"]
        assert not h.count
        assert await use.recovery.recover_task(tid)
        done, rows = await use.waiting.wait(task_ids=[tid], timeout_seconds=5)
        assert done and rows[0]["status"] == "succeeded"
        assert h.count == {"submit": 1, "fetch": 1}
    assert not use.generation.scheduler.jobs and not use.generation.scheduler.open


async def test_upload_crash_and_cache_refresh(tmp_path):
    async with lab(tmp_path) as h:
        gate = asyncio.Event()

        async def stop_after_upload(op, n, req):
            if op == "estimate":
                gate.set()
                await asyncio.Event().wait()

        h.hook = stop_after_upload
        await h.accept(local_with_cap())
        await h.s.tick()
        await asyncio.wait_for(gate.wait(), 5)
        await h.s.stop(0)
        assert h.count == {"upload": 1, "estimate": 1}
        await h.restart()
        h.hook = None
        await h.step()
        assert h.count == {"upload": 1, "estimate": 2, "submit": 1}
        h.time += 84601
        await h.accept(local("fresh"))
        await h.step()
        assert h.count["upload"] == 2 and h.count["submit"] == 2


def local_with_cap():
    from dataclasses import replace
    from decimal import Decimal

    from zhenzhen_imagegen.domain.models import Money

    return replace(local(), max_total_cost=Money(Decimal(2), "CNY"))


async def test_deadline_while_uploading(tmp_path):
    async with lab(tmp_path) as h:

        async def slow(op, n, req):
            if op == "upload":
                h.time += 601

        h.hook = slow
        ids = await h.accept(local())
        await h.step()
        await h.step()
        assert h.count == {"upload": 1}
        assert (await h.query.read(ids))[0]["status"] == "expired"


async def test_failed_item_before_batch(tmp_path):
    from dataclasses import replace

    async with lab(tmp_path) as h:
        c = cmd(2)
        with pytest.raises(Invalid):
            await h.accept(
                replace(c, items=(c.items[0], replace(c.items[1], key=None)))
            )
        assert (await h.runtime.status())["unfinished"] == 0
        assert not h.count
        ids = await h.accept(cmd(2))
        await h.step()
        h.fault = TimeoutError()
        await h.step(5)
        await h.step()
        assert len(ids) == 2 and h.count["fetch"] == 6
        assert (await h.runtime.status())["held"] == 0


async def test_drop_backend(tmp_path):
    import sys
    from pathlib import Path

    script = """
import asyncio,os,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
# test_planning imports the historical request type from the source tree.
sys.path.insert(0,str(Path(sys.argv[1]).resolve().parents[1]/"src"))
from test_scheduling import lab,cmd
async def cut():
    async with lab(Path(sys.argv[2])) as h:
        async def hook(op,n,req):
            if op=="submit":os._exit(73)
        h.hook=hook
        await h.accept(cmd())
        await h.step()
asyncio.run(cut())
"""
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-B", "-c", script, str(Path(__file__).parent), str(tmp_path)
    )
    try:
        assert await asyncio.wait_for(proc.wait(), 30) == 73
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    async with lab(tmp_path) as h:
        await h.step()
        ids = await h.accept(cmd())
        assert (await h.query.read(ids))[0]["status"] == "unknown"
        assert not h.count and (await h.runtime.status())["held"] == 1


async def test_stream_pool_isolation():
    """One TCP connection, held by a slow response. A timed out lease sends no POST."""
    from zhenzhen_imagegen.providers.network import classify

    entered, release, closed = asyncio.Event(), asyncio.Event(), asyncio.Event()
    peers = []
    methods = []

    async def serve(reader, writer):
        try:
            while True:
                header = await reader.readuntil(b"\r\n\r\n")
                methods.append(header.split(b" ")[0])
                peers.append(writer.get_extra_info("peername"))
                writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\na")
                await writer.drain()
                entered.set()
                await release.wait()
                writer.write(b"b")
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()
            closed.set()

    listener = await asyncio.start_server(serve, "127.0.0.1", 0)
    base = f"http://127.0.0.1:{listener.sockets[0].getsockname()[1]}"
    async with (
        listener,
        httpx.AsyncClient(
            trust_env=False,
            limits=httpx.Limits(max_connections=1),
            timeout=httpx.Timeout(4, pool=0.05),
        ) as client,
    ):
        slow = asyncio.create_task(client.get(base))
        try:
            await asyncio.wait_for(entered.wait(), 3)
            with pytest.raises(httpx.PoolTimeout) as exc:
                await client.post(base)
            assert classify("submit", exc.value).safe
        finally:
            release.set()
            assert (await slow).content == b"ab"
        assert (await client.post(base)).content == b"ab"
        assert (await client.get(base)).content == b"ab"
    await asyncio.wait_for(closed.wait(), 3)
    assert methods == [b"GET", b"POST", b"GET"] and len(set(peers)) == 1


async def test_restart_during_download(tmp_path):
    async with lab(tmp_path) as h:
        tid = (await h.accept(cmd()))[0]
        await h.step()
        await h.step(5)
        gate = asyncio.Event()

        async def stall(*args):
            gate.set()
            await asyncio.Event().wait()

        h.s.fetch = stall
        await h.s.tick()
        await asyncio.wait_for(gate.wait(), 3)
        await h.s.stop(0)
        await h.restart()
        await h.step()
        assert h.count["submit"] == 1 and h.writes == [tid]
        assert (await h.query.get_task(tid))["status"] == "succeeded"
        assert (
            await h.db.fetchone(
                "SELECT count(*) FROM task_events WHERE event_type='download'"
            )
        )[0] == 2


async def test_stop_grace(tmp_path, monkeypatch):
    async with lab(tmp_path) as h:
        entered, release = asyncio.Event(), asyncio.Event()

        async def hold(op, n, req):
            if op == "submit":
                entered.set()
                await release.wait()

        h.hook = hold
        await h.accept(cmd(7))
        await h.s.tick()
        await asyncio.wait_for(entered.wait(), 3)
        seen = []
        wait = asyncio.wait

        async def inspect_wait(jobs, timeout):
            seen.append(timeout)
            release.set()
            return await wait(jobs, timeout=timeout)

        monkeypatch.setattr(asyncio, "wait", inspect_wait)
        await h.s.stop()
        assert len(seen) == 1 and 29 <= seen[0] <= 30 and h.count["submit"] <= 6
        with pytest.raises(Invalid):
            await h.accept(cmd(start=33))
        assert not h.s.jobs


async def test_upload_three_hosts(tmp_path):
    async with lab(tmp_path) as h:
        payloads = [image(color) for color in ("red", "green", "blue", "yellow")]
        assets = {sha256(data).hexdigest(): data for data in payloads}

        async def read(a):
            return assets[a.identity]

        h.s.prepare = Preparation(read)

        async def upload(op, n, req):
            if op != "upload":
                return None
            data = next(x for x in payloads if x in req.content)
            h.uploads += 1
            h.max_upload = max(h.max_upload, h.uploads)
            await asyncio.sleep(0.04)
            h.uploads -= 1
            return httpx.Response(
                200,
                json={
                    "url": f"https://example.org/{n}",
                    "size": len(data),
                    "file_type": "image",
                    "expires_in": 86400,
                },
            )

        h.hook = upload
        planner = Planner(
            R,
            resolve_asset=lambda r: VerifiedAsset(
                sha256(payloads[int(r["local_path"][-5])]).hexdigest(),
                "image/png",
                4,
                4,
            ),
        )
        refs = [{"local_path": f"D:/{n}.png"} for n in range(4)]
        for i in range(3):
            c = command(
                planner,
                "generate_image",
                {
                    "request": {
                        "model": G,
                        "prompt": "blue",
                        "references": refs,
                        "idempotency_key": str(i),
                    }
                },
            )
            await h.accept(c)
        await h.step()
        assert h.max_upload == h.s.peak["upload"] == 3
        assert h.count == {"upload": 4, "submit": 3}


@pytest.mark.parametrize("cut", ["intent", "evidence", "checkpoint"])
async def test_additional_cuts(tmp_path, cut, monkeypatch):
    from zhenzhen_imagegen.scheduler import execution

    async with lab(tmp_path) as h:
        tid = (await h.accept(cmd()))[0]
        with monkeypatch.context() as patch:
            if cut == "intent":
                original = q.begin

                def interrupt(db, *args):
                    original(db, *args)
                    raise q.DatabaseError("after commit")

                patch.setattr(q, "begin", interrupt)
            elif cut == "evidence":

                def unavailable(*args):
                    raise q.DatabaseError("write unavailable")

                patch.setattr(q, "evidence", unavailable)
            else:
                await h.step()
                await h.step(5)

                def abort(*args):
                    raise RuntimeError("after checkpoint")

                patch.setattr(execution, "promote", abort)
            await h.s.tick()
            await h.s.drain()
            assert h.s.mode == "maintenance_required"
        await h.restart()
        await h.step(5)
        await h.step()
        row = await h.query.get_task(tid)
        assert row["attempt_count"] == 1
        if cut == "intent":
            assert row["status"] == "unknown" and not h.count
        else:
            assert row["status"] == "succeeded" and h.count == {
                "submit": 1,
                "query": 1,
                "fetch": 1,
            }


async def test_late_poll_after_close(tmp_path):
    async with lab(tmp_path) as h:
        tid = (await h.accept(cmd()))[0]
        await h.step()
        await h.step(600)
        entered, release = asyncio.Event(), asyncio.Event()

        async def hold(op, n, req):
            if op == "query":
                entered.set()
                await release.wait()

        h.hook = hold
        h.time += 60
        await h.s.tick()
        await asyncio.wait_for(entered.wait(), 3)
        await h.recovery.close(tid, "unknown", True)
        release.set()
        await h.s.drain()
        assert (await h.query.get_task(tid))["status"] == "closed"
        assert (await h.runtime.status())["held"] == 0 and not h.writes
        assert (await h.db.fetchone("SELECT count(*) FROM slot_release_records"))[
            0
        ] == 1


async def test_budget_swap(tmp_path):
    async with lab(tmp_path) as h:
        ids = await h.accept(local_with_cap(), auth=False)
        grants = await h.db.run(q.plans, ids, h.s.now())

        def swap(db):
            with q.write(db):
                db.execute("UPDATE batch_budgets SET max_total_cost='999'")

        await h.db.run(swap)
        with pytest.raises(Invalid):
            await h.db.run(q.approve, grants, h.s.now())
        await h.step()
        assert not h.count


async def test_expiring_during_quote(tmp_path):
    import json

    async with lab(tmp_path) as h:

        async def boundary(op, n, req):
            if op == "upload":
                return httpx.Response(
                    200,
                    json={
                        "url": f"https://example.org/u{n}",
                        "file_type": "image",
                        "expires_in": 1810 if n == 1 else 86400,
                        "size": len(DATA),
                    },
                )
            if op == "estimate" or op == "submit":
                body = json.loads(req.content)
                assert body["images"] == [
                    "https://example.org/u1"
                    if op == "estimate"
                    else "https://example.org/u2"
                ]
                if op == "estimate":
                    h.time += 11

        h.hook = boundary
        await h.accept(local_with_cap())
        await h.step()
        assert h.count == {"upload": 2, "estimate": 1, "submit": 1}
