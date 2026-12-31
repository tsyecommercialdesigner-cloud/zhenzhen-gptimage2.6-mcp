"""Desktop use cases; callbacks run on the shared worker or the calling session."""

import shutil
import time
from dataclasses import replace

from ..artifacts.local import References
from ..artifacts.space import Space
from ..domain.models import CostEstimate
from ..providers.contracts import EstimateContext, UploadContext
from ..providers.network import NetworkError
from ..repository import desktop_queries, protected
from . import persistence
from .discovery import providers
from .planning import Planner
from .preparation import check_expiry
from .transfers import prepare_links


class Desktop:
    def __init__(self, cases, remote, config, version, ask, refs: References):
        self.cases, self.remote, self.config, self.version, self.ask = (
            cases,
            remote,
            config,
            version,
            ask,
        )
        self.started = time.monotonic()
        self.log: object | None = None
        self.engine = cases.runtime.scheduler
        self.db = self.engine.db
        self.router = remote.router
        self.refs = refs
        self.locks = protected.UploadLocks()

    async def busy(self):
        return bool((await self.cases.runtime.status())["unfinished"])

    async def plan(self, build, tool, args):
        def make(db):
            planner = Planner(
                self.router,
                lambda key: persistence.previous(db, key),
                lambda code, values: desktop_queries.render(db, code, values),
                self.refs.resolve,
            )
            return build(planner, tool, args)

        return await self.db.run(make)

    async def estimate(self, cmd):
        async def quote(item):
            route = item.request.route
            adapter = self.remote.adapter(route.provider, route.model)
            identity = self.remote.apis[route.provider].account.identity
            needs_consent = bool(item.request.references or item.request.overlay)
            decision = (
                not needs_consent
                or await self.ask(
                    "估价需要将本次参考素材上传到 "
                    + route.provider
                    + "，可能产生临时公网链接。是否允许？"
                )
                is True
            )

            async def authorize(*args):
                return decision

            # The local confirmation window is independent of the network budget.
            end = time.monotonic() + 60
            for _, url in item.direct_links:
                check_expiry(url, time.time())
            try:
                prepared = await prepare_links(
                    item,
                    adapter,
                    self.db,
                    self.locks,
                    UploadContext(end, identity),
                    authorize,
                    self.refs.read,
                )
                async with self.engine.slot("estimate"):
                    return await adapter.estimate(
                        prepared, EstimateContext(end, identity)
                    )
            except (NetworkError, TimeoutError):
                return CostEstimate("failed")

        return await replace(self.cases.estimation, quote=quote).estimate(cmd.items)

    async def submit(self, cmd, batch):
        response = await self.cases.generation.submit_requests(
            replace(cmd, wait=False), batch=batch
        )
        ids = [r["task_id"] for r in response["tasks"]]
        pending = [r["task_id"] for r in response["tasks"] if r.get("pending_actions")]
        approved = not pending or await self.cases.recovery.authorize(pending)
        done = None
        if cmd.wait and approved:
            done, rows = await self.cases.waiting.wait(
                task_ids=ids, timeout_seconds=cmd.timeout_seconds
            )
        else:
            rows = await self.cases.queries.read(ids)
        return response["batch_id"], rows, done, response["items"]

    async def search(self, args):
        return await self.db.run(desktop_queries.tasks, args, self.engine.now())

    async def template(self, tool, args):
        return await self.db.run(
            desktop_queries.templates, tool, args, self.engine.now()
        )

    async def status(self):
        r = await self.cases.runtime.status()
        s = self.engine
        unknown = await self.db.fetchone(
            "SELECT count(*) FROM tasks WHERE status='unknown'"
        )
        reserved = await self.db.run(
            desktop_queries.reservations, Space(self.config.data_dir)
        )
        disk = storage(self.config.data_dir, reserved)
        info = providers(self.router)["providers"]
        for p in info:
            api = self.remote.apis.get(p["provider"])
            p.update(
                configuration_status="configured"
                if p["configured"]
                else "invalid_configuration"
                if p["provider"] in self.config.invalid
                else "unconfigured",
                remote_status=api.remote_status if api else "unverified",
                last_checked_at=api.last_checked_at if api else None,
            )
        return {
            "service": {
                "name": "zhenzhen-imagegen-mcp",
                "status": s.mode,
                "uptime_seconds": int(time.monotonic() - self.started),
                "version": self.version,
                "logging_available": bool(
                    self.log
                    and hasattr(self.log, "unavailable")
                    and not getattr(self.log, "unavailable", True)
                ),
            },
            "queue": {
                "capacity": s.capacity,
                "unfinished": r["unfinished"],
                "available": max(0, s.capacity - r["unfinished"]),
                "queued": r["queued"],
                "oldest_wait_seconds": max(0, (s.now() - r["oldest"]) // 1000)
                if r["oldest"] is not None
                else None,
                "generation_slots_held": r["held"],
                "generation_limit": s.generation_limit,
            },
            "workers": {
                "active_uploads": r["active_uploads"],
                "active_downloads": r["active_downloads"],
                "download_limit": self.config.options.concurrency.max_downloads,
                "active_decoders": self.cases.library.originals.active_decoders,
                "decode_limit": 1,
            },
            "attention": {
                "reconciling": r["reconciling"],
                "unknown_tasks": unknown[0],
                "recovery_pending_tasks": r["recovery_pending"],
                "unresolved_slots": r["unresolved"],
                "pending_authorization": r["pending_authorization"],
            },
            "activity": {
                "last_submit": r["last_submit"],
                "last_delivery": r["last_delivery"],
                "errors": r["errors"],
            },
            "storage": disk,
            "providers": info,
            "retention": {
                "enabled": await self.cases.cleanup.enabled(),
                "retention_days": 90,
            },
        }


def storage(root, reserved):
    try:
        free = shutil.disk_usage(root).free
    except OSError:
        free = None
    protected_bytes = 2048 * 1024**2
    available = max(0, (free or 0) - reserved - protected_bytes)
    return {
        "status": "exhausted"
        if free is None
        else "critical"
        if not available
        else "low"
        if available < 5 * 1024**3
        else "normal",
        "free_bytes": free,
        "reserved_bytes": reserved,
        "protected_bytes": protected_bytes,
        "allocatable_bytes": available,
    }
