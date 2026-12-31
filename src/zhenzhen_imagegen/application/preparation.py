"""Resolve frozen identities, supply authorized inputs and commit the batch budget."""

import json
from collections.abc import Callable
from decimal import Decimal
from hashlib import sha256
from urllib.parse import parse_qs, urlsplit

from ..domain.models import CostEstimate, Invalid, Money
from ..providers.contracts import (
    EstimateContext,
    PricingProvider,
    UploadContext,
    UploadProvider,
)
from ..providers.network import NetworkError
from ..repository import protected
from ..repository import queue as q
from . import costs, persistence
from .planning import Intent
from .transfers import prepare_links


def check_expiry(link, now):
    query = parse_qs(urlsplit(link).query)
    for name in ("expires", "Expires", "q-sign-time", "q-key-time"):
        for raw in query.get(name, []):
            stamp = raw.split(";")[-1]
            if stamp.isdecimal() and len(stamp) <= 11 and int(stamp) <= now + 1800:
                raise Invalid("references", (), "REFERENCE_URL_EXPIRED")


class Preparation:
    def __init__(self, read: Callable):
        self.read = read
        self.locks = protected.UploadLocks()

    async def inputs(self, engine, t, item, adapter, validity):
        end = t["deadline_at"]
        db = engine.db

        import asyncio

        from ..artifacts import snapshots
        from ..domain.resources import reference_size

        total = 0

        async def read(asset, check=True):
            nonlocal total
            frozen = asset.byte_size is not None
            data = (
                await asyncio.to_thread(
                    snapshots.read, engine.root, t["task_id"], asset.identity
                )
                if frozen
                else None
            )
            cached = data is not None
            if data is None:
                data = await self.read(asset)
            if sha256(data).hexdigest() != asset.identity:
                raise Invalid("references", (), "REFERENCE_FILE_CHANGED")
            if check:
                total = reference_size(
                    t["provider"],
                    t["resolved_model"],
                    len(data),
                    total,
                    asset.width or 0,
                    asset.height or 0,
                )
            if frozen and not cached:
                await asyncio.to_thread(
                    snapshots.store, engine.root, t["task_id"], asset.identity, data
                )
            return data

        if item.request.references or item.request.overlay:
            await db.run(q.transfer_grant, t, engine.now())
        if not isinstance(adapter, UploadProvider):
            return item.prepared({}), tuple(
                [await read(a) for a in item.request.references]
            )

        async def allow(*unused):
            return engine.open and await db.run(q.ready, t, engine.now())

        async def upload(index, send):
            return await engine.retry(t, "upload", index, end, send)

        for _, url in item.direct_links:
            check_expiry(url, engine.now() / 1000)
        ctx = UploadContext(engine.end(end), t["credential_identity"])
        for a in (
            *item.request.references,
            *((item.request.overlay[1],) if item.request.overlay else ()),
        ):
            if a.identity not in dict(item.direct_links):
                await read(a)
        prepared = await prepare_links(
            item,
            adapter,
            db,
            self.locks,
            ctx,
            allow,
            lambda asset: read(asset, False),
            now=lambda: engine.now() / 1000,
            upload=upload,
            validity=validity,
        )
        return prepared, ()

    async def __call__(self, engine, bid, tasks):
        db = engine.db
        b = await db.fetchone("SELECT * FROM batch_budgets WHERE batch_id=?", (bid,))
        cap = (
            Money(Decimal(b["max_total_cost"]), b["budget_currency"])
            if b["max_total_cost"]
            else None
        )
        policy = await db.run(q.policy, tasks[0]["task_id"])
        if policy.get("hard_limit"):
            raise Invalid("max_total_cost", (), "BUDGET_HARD_LIMIT_UNSUPPORTED")
        whole = await db.run(q.batch, bid)
        items = []
        jobs = []
        quotes = []
        validity = {}
        indexed = {}
        for t in tasks:
            tid = t["task_id"]
            if t["status"] not in q.READY:
                continue
            prev = await db.run(persistence.previous, t["idempotency_key"])
            if not prev or not prev.snapshot:
                raise Invalid("snapshot")
            try:
                direct = engine.links.get(tid) or await db.run(q.restore_links, t)
            except protected.Unavailable:
                raise Invalid("references", (), "REFERENCE_URL_INVALID") from None
            item = Intent(
                t["idempotency_key"], prev.snapshot, None, prev.input_digest, direct
            )
            items.append(item)
            adapter = engine.bound(t)
            indexed[tid] = item
            validity[tid] = []
            prepared, content = await self.inputs(
                engine, t, item, adapter, validity[tid]
            )
            quote = CostEstimate("not_requested")
            if b["checked_at"] is not None:
                c = await db.fetchone(
                    "SELECT * FROM task_costs WHERE task_id=?", (tid,)
                )
                quote = CostEstimate(
                    c["estimate_status"],
                    Money(Decimal(c["estimated_amount"]), c["currency"])
                    if c["estimated_amount"]
                    else None,
                )
            elif (
                policy.get("batch")
                or cap
                or item.request.max_cost
                or json.loads(item.request.options_json).get("n", 1) > 1
            ):
                if isinstance(adapter, PricingProvider):
                    ctx = EstimateContext(
                        engine.end(t["deadline_at"]), t["credential_identity"]
                    )
                    try:
                        quote = await engine.retry(
                            t,
                            "estimate",
                            0,
                            t["deadline_at"],
                            lambda a=adapter, p=prepared, c=ctx: a.estimate(p, c),
                        )
                    except (NetworkError, TimeoutError):
                        quote = CostEstimate("failed")
                else:
                    quote = CostEstimate("unsupported")
            quotes.append(quote)
            if (t["next_attempt_at"] or 0) <= engine.now():
                jobs.append((t, prepared, quote.price, content))
        if b["checked_at"] is None:
            if len(whole) != len(tasks):
                raise Invalid("batch_id")
            by_id = {id(i): v for i, v in zip(items, quotes, strict=True)}
            report = costs.estimate(tuple(items), lambda item: by_id[id(item)])
            code = None
            try:
                costs.enforce(tuple(items), report, cap)
            except Invalid as exc:
                code = exc.code
            await db.run(q.budget, bid, tasks, quotes, report, engine.now(), code)
            if code:
                raise Invalid("budget", (), code)
        elif b["budget_status"] != "within":
            raise Invalid("budget", (), "BUDGET_EXCEEDED")
        for index, (t, request, price, _) in enumerate(jobs):
            tid = t["task_id"]
            if validity[tid] and min(validity[tid]) <= engine.now():
                validity[tid] = []
                request, content = await self.inputs(
                    engine, t, indexed[tid], engine.bound(t), validity[tid]
                )
                jobs[index] = (t, request, price, content)
        for t, request, _, _ in jobs:
            adapter = engine.bound(t)
            if hasattr(adapter, "check_wire_size"):
                adapter.check_wire_size(request)
            times = validity[t["task_id"]]
            if times and min(times) <= engine.now():
                raise Invalid("references", (), "REFERENCE_URL_EXPIRED")
            for link in (*request.links, request.overlay_url):
                if link:
                    check_expiry(link, engine.now() / 1000)
        return jobs
