"""Application ports shared by every attached Host. No provider or MCP construction."""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from uuid import uuid4

from ..domain.models import Invalid
from ..repository import lifecycle
from ..repository import queue as q
from ..repository.worker import DatabaseWorker
from ..scheduler.engine import Scheduler
from . import costs, discovery, persistence


@dataclass
class TaskQueryService:
    db: DatabaseWorker
    now: Callable[[], int]

    async def read(self, task_ids=(), batch_id=None):
        return await self.db.run(q.view, task_ids, batch_id, self.now())

    async def get_task(self, task_id):
        return (await self.read([task_id]))[0]


@dataclass
class TaskWaitService:
    queries: TaskQueryService
    scheduler: Scheduler

    async def wait(
        self, *, task_ids=(), batch_id=None, timeout_seconds=60, return_when="all"
    ):
        if (
            bool(task_ids) == bool(batch_id)
            or len(task_ids) > 20
            or return_when not in ("all", "any")
            or type(timeout_seconds) is not int
            or not 1 <= timeout_seconds <= 120
        ):
            raise Invalid("wait")
        test = all if return_when == "all" else any
        end = self.scheduler.mono() + timeout_seconds
        while True:
            signal = self.scheduler.changed
            rows = await self.queries.read(task_ids, batch_id)
            if test(
                t["status"]
                in (
                    "succeeded",
                    "failed",
                    "expired",
                    "unknown",
                    "recovery_pending",
                    "closed",
                    "cancelled",
                )
                for t in rows
            ):
                return True, rows
            remaining = end - self.scheduler.mono()
            if remaining <= 0:
                return False, rows
            try:
                await asyncio.wait_for(signal.wait(), remaining)
            except TimeoutError:
                rows = await self.queries.read(task_ids, batch_id)
                return test(
                    t["status"]
                    not in (*q.READY, "submitting", "materializing", "running")
                    for t in rows
                ), rows


@dataclass
class GenerationService:
    scheduler: Scheduler
    waiting: TaskWaitService
    identity: Callable
    reserve: Callable
    contract: str

    async def submit_requests(self, command, *, batch=False, hard_limit=False):
        s = self.scheduler
        if not s.open:
            raise Invalid("runtime", (), "SERVICE_UNAVAILABLE")
        items = [
            persistence.freeze(
                i,
                self.identity(i.request.route.provider) if not i.reused_id else "",
                self.contract,
            )
            for i in command.items
        ]
        if not 1 <= len(items) <= 20 or len({i.key for i in items}) != len(items):
            raise Invalid("requests")
        if not await self.reserve(
            [
                i
                for i, item in zip(items, command.items, strict=True)
                if not item.reused_id
            ]
        ):
            raise Invalid("storage", (), "INSUFFICIENT_DISK_SPACE")
        if not s.open:
            raise Invalid("runtime")
        bid, ids = await s.db.run(
            q.admit,
            items,
            s.now(),
            command.max_total_cost,
            str(uuid4()),
            s.instance,
            {
                "capacity": s.capacity,
                "batch": batch or len(items) > 1,
                "hard_limit": hard_limit,
            },
            getattr(s, "space_check", None),
        )
        for tid, item in zip(ids, command.items, strict=True):
            if item.direct_links:
                s.links.setdefault(tid, item.direct_links)
        s.notify()
        target: dict = {"batch_id": bid} if batch else {"task_ids": ids}
        done, rows = (
            await self.waiting.wait(**target, timeout_seconds=command.timeout_seconds)
            if command.wait
            else (None, await self.waiting.queries.read(ids))
        )
        return {
            "batch_id": bid if batch else None,
            "tasks": rows,
            "items": [
                {"input_index": i, "task": row, "reused": row["batch_id"] != bid}
                for i, row in enumerate(rows)
            ],
            "wait_completed": done,
            "wait_timeout": done is False,
        }


@dataclass
class RecoveryService:
    scheduler: Scheduler
    confirm: Callable[..., Awaitable[bool]]

    async def authorize(self, tids, action=None):
        s = self.scheduler
        records = await s.db.run(q.plans, tids, s.now(), action)
        if not records:
            return False
        if not await self.confirm(tuple(records)):
            return False
        await s.db.run(q.approve, records, s.now())
        s.notify()
        return True

    async def recover_task(self, tid):
        s = self.scheduler
        t = await s.db.run(q.read, tid)
        if t["status"] in q.READY:
            return await self.authorize([tid])
        if tid in s.jobs or t["status"] in ("materializing", "succeeded"):
            return False
        r = await s.db.run(q.remote, tid)
        if t["status"] == "running" and r and not r["polling_paused_reason"]:
            return False
        if (
            t["status"] == "unknown"
            and r
            and not r["polling_paused_reason"]
            and r["next_poll_at"]
        ):
            return False
        if not s.open:
            raise Invalid("runtime")
        await s.db.run(q.resume, tid, s.now())
        s.manual[tid] = s.now() + 60000
        s.notify()
        return True

    async def close(self, tid, expected_status, release=False):
        s = self.scheduler
        t = await s.db.run(q.read, tid)
        if t["status"] != expected_status or expected_status not in (
            "unknown",
            "recovery_pending",
            "closed",
        ):
            raise Invalid("expected_status")
        if expected_status == "closed" and (
            not release or not t["generation_slot_held"]
        ):
            return False

        async def approval(name):
            await self.authorize([tid], name)
            rec = await s.db.run(q.plan_for, t, name, s.now())
            if not rec or rec.approved_at is None:
                raise Invalid("authorization", (), "AUTHORIZATION_REQUIRED")
            return rec.plan_id

        args = (tid, t["revision"])
        if expected_status == "closed":
            plan = await approval("release_unresolved_slot")
            await s.db.run(lifecycle.release_unresolved_slot, *args, s.now(), plan)
        else:
            plan = await approval("close_task")
            risk = await approval("release_unresolved_slot") if release else None
            await s.db.run(lifecycle.close_task, *args, s.now(), plan, risk)
        s.notify()
        return True


@dataclass
class EstimationService:
    quote: Callable

    async def estimate(self, items):
        quotes = {
            id(i): await self.quote(i)
            for i in items
            if not i.reused_id and i.request.route.provider != costs.T8
        }
        return costs.estimate(items, lambda i: quotes[id(i)])


@dataclass
class RuntimeStatusService:
    scheduler: Scheduler

    async def status(self):
        s = self.scheduler
        counts = await s.db.run(q.load)
        last = await s.db.fetchone(
            "SELECT max(CASE WHEN event_type IN ('accepted','remote_terminal') THEN created_at END),max(CASE WHEN event_type='published' THEN created_at END) FROM task_events"
        )
        flags = await s.db.fetchone(
            """SELECT count(DISTINCT p.task_id) FROM authorization_plans p JOIN tasks t ON t.task_id=p.task_id AND t.revision=p.task_version WHERE approved_at IS NULL AND rejected_at IS NULL AND expires_at>?""",
            (s.now(),),
        )
        recon = await s.db.fetchone(
            "SELECT count(*) FROM remote_tasks r JOIN tasks t USING(task_id) WHERE t.status='unknown' AND r.next_poll_at IS NOT NULL AND r.reconciliation_deadline_at>?",
            (s.now(),),
        )
        return {
            "pending_authorization": flags[0],
            "reconciling": recon[0],
            **counts,
            "capacity": s.capacity,
            "available": s.capacity - counts["unfinished"],
            "remaining": s.capacity - counts["unfinished"],
            "active_generations": counts["held"],
            "generation_limit": s.generation_limit,
            "active_uploads": s.active["upload"],
            "active_downloads": s.active["download"],
            "disk_pressure": s.disk,
            "slot_limit": s.generation_limit,
            "mode": s.mode,
            "disk": s.disk,
            "instance": s.instance,
            "active": dict(s.active),
            "peak": dict(s.peak),
            "errors": dict(s.errors),
            "last_submit": last[0],
            "last_delivery": last[1],
        }


@dataclass
class CapabilityService:
    router: discovery.Router

    def providers(self):
        return discovery.providers(self.router)

    def capabilities(self, provider=None):
        return discovery.capabilities(self.router, provider)

    def model_info(self, model):
        return discovery.model_info(self.router, model)


@dataclass
class ExportService:
    export_image: Callable
    export_images: Callable
    export_artifacts: Callable


@dataclass
class RetentionService:
    preview: Callable
    authorize: Callable
    execute: Callable


@dataclass
class TemplateService:
    save: Callable
    lookup: Callable
    render: Callable
    listing: Callable
