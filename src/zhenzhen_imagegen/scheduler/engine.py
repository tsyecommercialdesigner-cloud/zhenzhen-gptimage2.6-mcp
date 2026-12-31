"""Owner-scoped scheduling. No Host or application imports."""

import asyncio
import logging
import random
import time
from collections import Counter
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

from ..domain.models import Invalid
from ..domain.policy import PHASES
from ..providers.network import NetworkError
from ..repository import queue as q
from ..repository import receipts
from ..repository.worker import DatabaseWorker
from . import execution

LIMITS = {"upload": 3, "submit": 6, "query": 6, "download": 3, "late": 2, "estimate": 3}


def download_order(downloads):
    # Keep expiry priority. Round-robin batches within an expiry tier.
    from collections import deque
    from itertools import groupby

    for _, tier in groupby(
        sorted(downloads, key=lambda x: x[0]), key=lambda x: x[0][0]
    ):
        groups = {}
        for _, item in tier:
            groups.setdefault(item["batch_id"], deque()).append(item)
        while groups:
            for bid in list(groups):
                yield groups[bid].popleft()
                if not groups[bid]:
                    del groups[bid]


class Scheduler:
    def __init__(
        self,
        db: DatabaseWorker,
        root: Path,
        adapter: Callable,
        prepare: Callable[..., Awaitable],
        fetch: Callable[..., Awaitable],
        *,
        clock=time.time,
        mono=time.monotonic,
        sleep=asyncio.sleep,
        uniform=random.uniform,
        health=lambda: "normal",
    ):
        from ..artifacts.space import Space

        self.space_check = Space(root).admit
        self.db, self.root, self.adapter, self.prepare, self.fetch = (
            db,
            root,
            adapter,
            prepare,
            fetch,
        )
        self.clock, self.mono, self.sleep, self.uniform, self.health = (
            clock,
            mono,
            sleep,
            uniform,
            health,
        )
        self.instance = str(uuid4())
        self.capacity = 20
        self.generation_limit = 6
        self.slots = {k: asyncio.Semaphore(n) for k, n in LIMITS.items()}
        self.active = Counter()
        self.peak = Counter()
        self.errors = Counter()
        self.manual = {}
        self.manifests = {}
        self.links = {}
        self.mode = "starting"
        self.disk = "normal"
        self.changed = asyncio.Event()
        self.wakeup = asyncio.Event()
        self.jobs = {}
        self.runner = None
        self.scan = asyncio.Lock()
        self.anchor = (clock(), mono())
        self.recent = {}

    @property
    def open(self):
        return (
            self.mode == "ready"
            and self.disk in ("normal", "low")
            and abs(self.clock() - self.anchor[0] - (self.mono() - self.anchor[1])) < 5
        )

    def now(self):
        return int(self.clock() * 1000)

    def end(self, utc):
        return time.monotonic() + max(0, utc - self.now()) / 1000

    def notify(self):
        event, self.changed = self.changed, asyncio.Event()
        event.set()
        self.wakeup.set()

    def trace(self, t, phase, attempt=None):
        if phase not in PHASES:
            raise Invalid("phase")
        details = {
            "phase": phase,
            "provider": t.get("provider"),
            "model": t.get("resolved_model"),
            "status": t.get("status"),
            "operation_id": str(uuid4()),
            "trace_id": str(uuid4()),
            "attempt_id": attempt,
            "task_id": t["task_id"],
            "batch_id": t["batch_id"],
            "backend_instance_id": self.instance,
        }
        self.recent[phase] = details
        logging.getLogger(__name__).debug("scheduler operation", extra=details)

    def bound(self, t):
        adapter = self.adapter(t["provider"], t["resolved_model"])
        if (
            not t["credential_identity"]
            or adapter.api.account.identity != t["credential_identity"]
        ):
            raise Invalid("provider", (), "CREDENTIAL_IDENTITY_MISMATCH")
        return adapter

    @asynccontextmanager
    async def slot(self, kind):
        async with self.slots[kind]:
            self.active[kind] += 1
            self.peak[kind] = max(self.active[kind], self.peak[kind])
            try:
                yield
            finally:
                self.active[kind] -= 1

    async def retry(self, t, kind, index, end, call):
        n = 0
        while self.open and self.now() < end:
            try:
                async with self.slot(kind):
                    if not self.open or self.now() >= end:
                        break
                    self.trace(
                        t,
                        {
                            "upload": "reference_upload",
                            "estimate": "cost_estimation",
                            "download": "artifact_download",
                        }[kind],
                    )
                    n = await self.db.run(
                        q.operation, t, kind, index, self.now(), self.instance
                    )
                    if not self.open:
                        break
                    async with asyncio.timeout_at(self.end(end)):
                        return await call()
            except (NetworkError, TimeoutError) as exc:
                if kind == "download" and isinstance(exc, NetworkError):
                    diagnostic = exc.details.get("download_diagnostic")
                    if diagnostic:
                        diagnostic["download_attempts"] = n
                retry = getattr(exc, "retry_after", None)
                if isinstance(exc, NetworkError) and not (
                    exc.safe
                    or exc.status in (429, 500, 502, 503, 504)
                    or exc.cause
                    in (
                        "READ_TIMEOUT",
                        "CONNECTION_INTERRUPTED",
                        "WRITE_TIMEOUT",
                        "DOWNLOAD_PROXY_INTERRUPTED",
                    )
                ):
                    raise
                wait = max(2 ** (n - 1), retry or 0)
                if n >= 3 or self.now() + wait * 1000 >= end:
                    raise
                await self.sleep(wait)
        raise Invalid(kind, (), "DEADLINE_EXCEEDED")

    async def start(self, *, automatic=True):
        if self.runner or self.jobs:
            raise Invalid("runtime")
        if (await self.db.fetchone("PRAGMA quick_check"))[0] != "ok":
            raise Invalid("database")
        self.disk = self.health()
        latest = await self.db.fetchone("SELECT max(updated_at) FROM tasks")
        if latest[0] and latest[0] > self.now() + 5000:
            self.mode = "degraded"
            return
        if self.disk not in ("normal", "low"):
            self.mode = "degraded"
            return
        for path in (self.root / "responses").glob("*.receipt"):
            await self.db.run(receipts.restore, path)
        await self.db.run(q.sweep, self.now(), True)
        self.anchor = (self.clock(), self.mono())
        self.mode = "ready"
        if automatic:
            self.runner = asyncio.create_task(self.run())

    async def run(self):
        while self.mode == "ready":
            self.wakeup.clear()
            try:
                await self.tick()
                await asyncio.wait_for(self.wakeup.wait(), 0.5)
            except TimeoutError:
                continue
            except (q.DatabaseError, OSError):
                self.mode = "maintenance_required"

    def launch(self, key, fn, *args):
        if key in self.jobs or not self.open:
            return

        async def work():
            try:
                await fn(*args)
            except Invalid as exc:
                self.errors[exc.code] += 1
                if exc.code != "STATE_CONFLICT":
                    self.mode = "degraded"
            except (q.DatabaseError, OSError, RuntimeError):
                self.errors["PERSISTENCE_FAILED"] += 1
                self.mode = "maintenance_required"
            finally:
                self.jobs.pop(key, None)
                self.notify()

        self.jobs[key] = asyncio.create_task(work())

    async def batch(self, bid):
        todo = await self.db.run(q.gate, bid, self.now())
        if not todo:
            return
        try:
            jobs = await self.prepare(self, bid, todo)
        except (Invalid, NetworkError, OSError) as exc:
            code = getattr(exc, "code", getattr(exc, "cause", "PREPARATION_FAILED"))
            if code in ("STATE_CONFLICT", "AUTHORIZATION_REQUIRED"):
                self.errors[code] += 1
                if code == "STATE_CONFLICT":
                    self.mode = "degraded"
            else:
                await self.db.run(
                    q.fail_batch,
                    bid,
                    self.now(),
                    code,
                    "reference_upload"
                    if code.startswith(("UPLOAD", "REFERENCE"))
                    else "cost_estimation",
                )
            return

        # The database arbitrates remaining slots across concurrent batches.
        capacity = self.generation_limit - (await self.db.run(q.load))["held"]

        async def send(item):
            async with self.slot("submit"):
                try:
                    await execution.submit(self, *item)
                except Invalid as exc:
                    if exc.code != "STATE_CONFLICT":
                        raise

        outcomes = await asyncio.gather(
            *(send(item) for item in jobs[:capacity]), return_exceptions=True
        )
        for result in outcomes:
            if isinstance(result, BaseException):
                raise result

    async def poll(self, t, r, manual):
        async with (
            self.slot("late") if t["status"] == "unknown" else noop(),
            self.slot("query"),
        ):
            await execution.query(self, t, r, manual)

    async def tick(self):
        async with self.scan:
            self.disk = self.health()
            if not self.open:
                if self.mode == "ready":
                    self.mode = "degraded"
                return
            now = self.now()
            before = self.changed
            changed = await self.db.run(
                q.sweep,
                now,
                False,
                tuple(k for k, end in self.manual.items() if end > now),
            )
            if changed and before is self.changed:
                self.notify()
            load = await self.db.run(q.load)
            free = (
                self.generation_limit
                - load["held"]
                - sum(k.startswith("batch:") for k in self.jobs)
            )
            tasks = await self.db.run(
                q.rows,
                "SELECT * FROM tasks WHERE " + q.ACTIVE + " ORDER BY created_at,rowid",
            )
            downloads = []
            live = {t["task_id"] for t in tasks}
            for pool in (self.links, self.manifests, self.manual):
                for old in set(pool) - live:
                    pool.pop(old, None)
            for t in tasks:
                tid, bid = t["task_id"], t["batch_id"]
                if tid in self.jobs:
                    continue
                if (
                    t["status"] in q.READY
                    and free > 0
                    and (t["next_attempt_at"] or 0) <= now
                ):
                    key = "batch:" + bid
                    if key not in self.jobs and await self.db.run(q.gate, bid, now):
                        self.launch(key, self.batch, bid)
                        free -= 1
                elif t["status"] in ("running", "unknown"):
                    r = await self.db.run(q.remote, tid)
                    if (
                        r
                        and not r["terminal_at"]
                        and not r["polling_paused_reason"]
                        and r["next_poll_at"] is not None
                        and r["next_poll_at"] <= now
                    ):
                        self.launch(tid, self.poll, t, r, self.manual.get(tid, 0) > now)
                elif t["status"] == "materializing":
                    m = await self.db.fetchone(
                        "SELECT expires_at,received_at FROM result_manifests WHERE task_id=?",
                        (tid,),
                    )
                    downloads.append(
                        (
                            (
                                m[0] if m and m[0] else now,
                                m[1] if m else now,
                                t["created_at"],
                            ),
                            t,
                        )
                    )
            for t in download_order(downloads):
                self.launch(t["task_id"], execution.deliver, self, t)

    async def drain(self):
        if self.jobs:
            await asyncio.gather(*list(self.jobs.values()))

    async def stop(self, grace=30):
        until = time.monotonic() + max(0, min(30, grace))
        self.mode = "stopping"
        self.notify()
        if self.runner:
            await self.runner
            self.runner = None
        if self.jobs:
            _, pending = await asyncio.wait(
                list(self.jobs.values()), timeout=max(0, until - time.monotonic())
            )
            for job in pending:
                job.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
        self.mode = "stopped"


@asynccontextmanager
async def noop():
    yield
