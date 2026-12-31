"""Atomic admission. Resolve the original route before applying current defaults."""

import json
from dataclasses import dataclass, field
from decimal import Decimal, localcontext
from uuid import uuid4

from ..domain.models import SEED, T8, CostEstimate, Invalid, Money, Route
from .transactions import event, insert, require, write

# Explicit v5 states let SQLite seek status indexes even on a large archive.
ACTIVE = "status IN ('queued','uploading','submitting','running','retry_wait','materializing','recovery_pending','unknown')"


@dataclass(frozen=True)
class Intent:
    key: str
    digest: str
    resolved_digest: str
    snapshot: str
    credential: str
    default: Route
    contract: str
    provider: str | None = None
    model: str | None = None
    operation: str = "text_to_image"
    mode: str = "async"
    snapshot_version: int = 1
    digest_version: int = 2
    channel: str | None = None
    family: str | None = None
    output_format: str | None = None
    requested_size: str | None = None
    width: int | None = None
    height: int | None = None
    resolution: str | None = None
    expected_count: int = 1
    estimate: CostEstimate = field(
        default_factory=lambda: CostEstimate("not_requested")
    )
    maximum: Money | None = None
    public_links: tuple[tuple[int, str, bytes], ...] = field(default=(), repr=False)


def lookup(db, key):
    return db.execute("SELECT * FROM tasks WHERE idempotency_key=?", (key,)).fetchone()


def amount(m):
    return format(m.amount, "f") if m else None


def add_money(totals, m):
    with localcontext() as ctx:
        old = totals.get(m.currency, Decimal(0))
        ctx.prec = (
            max(old.adjusted(), m.amount.adjusted(), 0)
            + max(-old.as_tuple().exponent, -m.amount.as_tuple().exponent, 0)
            + 3
        )
        totals[m.currency] = old + m.amount


def accept_batch(
    db,
    items: list[Intent],
    now: int,
    maximum: Money | None = None,
    capacity=20,
    *,
    deferred=False,
    initialize=None,
):
    require(1 <= len(items) <= 20 and 1 <= capacity <= 20)
    bid = str(uuid4())
    totals = {}
    ids = []
    reused = missing = 0
    with write(db):
        db.execute("INSERT INTO batches VALUES(?,?)", (bid, now))
        active = db.execute("SELECT count(*) FROM tasks WHERE " + ACTIVE).fetchone()[0]
        for i, x in enumerate(items):
            previous = lookup(db, x.key)
            provider = T8 if x.provider == "t8-star" else x.provider
            if previous:
                if (
                    x.digest != previous["input_digest"]
                    or (
                        x.digest_version == 2
                        and x.resolved_digest != previous["resolved_digest"]
                    )
                    or x.digest_version != previous["digest_version"]
                    or provider is not None
                    and provider != previous["provider"]
                    or x.model is not None
                    and x.model != previous["resolved_model"]
                    or x.channel is not None
                    and x.channel != previous["channel"]
                ):
                    raise Invalid(
                        "idempotency_key",
                        (previous["task_id"],),
                        "IDEMPOTENCY_CONFLICT",
                    )
                tid = previous["task_id"]
                event(
                    db,
                    tid,
                    previous["revision"],
                    previous["status"],
                    previous["status"],
                    "reused",
                    now,
                )
                reused += 1
            else:
                active += 1
                if active > capacity:
                    raise Invalid("capacity", (), "QUEUE_FULL")
                tid = str(uuid4())
                provider = provider or x.default.provider
                require(
                    provider in (SEED, T8)
                    and x.credential
                    and (x.model or x.default.model)
                    and (
                        x.digest_version == 2
                        or (x.digest_version == 1 and provider == T8)
                    )
                )
                insert(
                    db,
                    "tasks",
                    {
                        "task_id": tid,
                        "batch_id": bid,
                        "idempotency_key": x.key,
                        "upstream_idempotency_key": str(uuid4())
                        if provider == SEED
                        else None,
                        "provider": provider,
                        "credential_identity": x.credential,
                        "resolved_model": x.model or x.default.model,
                        "operation": x.operation,
                        "provider_execution_mode": x.mode,
                        "contract_version": x.contract,
                        "snapshot_version": x.snapshot_version,
                        "digest_version": x.digest_version,
                        "snapshot_json": x.snapshot,
                        "channel": x.channel,
                        "model_family": x.family,
                        "output_format": x.output_format,
                        "requested_size": x.requested_size,
                        "width": x.width,
                        "height": x.height,
                        "resolution": x.resolution,
                        "expected_count": x.expected_count,
                        "input_digest": x.digest,
                        "resolved_digest": x.resolved_digest,
                        "status": "queued",
                        "created_at": now,
                        "updated_at": now,
                        "deadline_at": now + 600000,
                    },
                )
                for position, identity, cipher in x.public_links:
                    db.execute(
                        """INSERT INTO reference_assets(asset_id,task_id,asset_kind,input_index,created_at,source_kind,source_url_digest,source_url_encrypted)
                      VALUES(?,?,'reference',?,?,'public_url',?,?)""",
                        (str(uuid4()), tid, position, now, identity, cipher),
                    )
                price = x.estimate.price
                if price:
                    add_money(totals, price)
                else:
                    missing += 1
                if x.maximum and not deferred:
                    require(
                        price
                        and price.currency == x.maximum.currency
                        and price.amount <= x.maximum.amount
                    )
                insert(
                    db,
                    "task_costs",
                    {
                        "task_id": tid,
                        "estimate_status": x.estimate.estimate_status,
                        "estimated_amount": amount(price),
                        "currency": price.currency if price else None,
                        "max_cost": amount(x.maximum),
                        "budget_currency": x.maximum.currency if x.maximum else None,
                        "estimated_at": now if price else None,
                        "budget_status": "pending"
                        if deferred and x.maximum
                        else "within"
                        if x.maximum
                        else "not_requested",
                        "budget_checked_at": now
                        if x.maximum and not deferred
                        else None,
                    },
                )
                event(db, tid, 0, None, "queued", "admitted", now)
            ids.append(tid)
            db.execute(
                "INSERT INTO batch_items VALUES(?,?,?,?)",
                (bid, i, tid, int(previous is not None)),
            )
        if maximum and not deferred:
            require(
                not missing
                and set(totals) <= {maximum.currency}
                and totals.get(maximum.currency, 0) <= maximum.amount
            )
        db.execute(
            "INSERT INTO batch_budgets VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                bid,
                amount(maximum),
                maximum.currency if maximum else None,
                json.dumps({k: format(v, "f") for k, v in totals.items()}),
                len(items) - reused - missing,
                missing,
                reused,
                int(not missing),
                "pending" if deferred else "within" if maximum else "not_requested",
                None if deferred else now,
            ),
        )
        if initialize:
            initialize(db, bid)
    return bid, ids


def batch_state(db, bid):
    states = {
        r[0]
        for r in db.execute(
            "SELECT status FROM tasks JOIN batch_items USING(task_id) WHERE batch_items.batch_id=?",
            (bid,),
        )
    }
    require(states)
    if states & {"unknown", "recovery_pending"}:
        return "attention_required"
    if states == {"queued"}:
        return "pending"
    if states & {
        "queued",
        "uploading",
        "submitting",
        "running",
        "retry_wait",
        "materializing",
    }:
        return "running"
    if states == {"closed"}:
        return "closed"
    if states == {"succeeded"}:
        return "succeeded"
    return "partial_success" if "succeeded" in states else "failed"


def settle(
    db,
    tid,
    status,
    now,
    actual: Money | None,
    refund: Money | None = None,
    enhancement: Money | None = None,
):
    require(
        status in ("settled", "not_charged", "partially_refunded", "refunded")
        and actual is not None
    )
    assert actual is not None
    if status == "not_charged":
        require(not actual.amount)
    require((status in ("partially_refunded", "refunded")) == (refund is not None))
    if refund:
        require(
            refund.currency == actual.currency
            and 0 < refund.amount <= actual.amount
            and (refund.amount == actual.amount) == (status == "refunded")
        )
    with write(db):
        require(
            db.execute(
                """UPDATE task_costs SET settlement_status=?,settled_at=?,actual_amount=?,currency=?,refund_amount=?,enhancement_amount=?,enhancement_currency=?
            WHERE task_id=? AND (currency IS NULL OR currency=?) AND settlement_status IN ('unknown','pending')""",
                (
                    status,
                    now,
                    amount(actual),
                    actual.currency,
                    amount(refund),
                    amount(enhancement),
                    enhancement.currency if enhancement else None,
                    tid,
                    actual.currency,
                ),
            ).rowcount
            == 1
        )


def costs(db, bid):
    return [
        dict(r)
        for r in db.execute(
            "SELECT i.input_index,i.reused,c.* FROM batch_items i JOIN task_costs c USING(task_id) WHERE i.batch_id=? ORDER BY i.input_index",
            (bid,),
        )
    ]


def cost_summary(db, bid, *, new_only: bool):
    seen = set()
    unknown = 0
    totals = {"actual": {}, "refund": {}, "enhancement": {}}
    for c in costs(db, bid):
        if (new_only and c["reused"]) or c["task_id"] in seen:
            continue
        seen.add(c["task_id"])
        if c["actual_amount"] is None:
            unknown += 1
        for key, total in totals.items():
            raw = c[key + "_amount"]
            if raw is not None:
                add_money(
                    total,
                    Money(
                        Decimal(raw),
                        c[
                            "enhancement_currency"
                            if key == "enhancement"
                            else "currency"
                        ],
                    ),
                )
    return totals, unknown
