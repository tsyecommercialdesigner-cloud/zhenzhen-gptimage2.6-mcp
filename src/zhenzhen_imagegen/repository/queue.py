"""Durable batch barrier, operation evidence and task projections."""

import json
import sqlite3
from dataclasses import asdict, replace
from uuid import uuid4

from ..domain.models import Invalid
from . import admission
from . import lifecycle as life
from .authorization import AuthorizationRecord
from .transactions import consume, insert, require, task, transition, write

DatabaseError = sqlite3.DatabaseError
READY = ("queued", "uploading", "retry_wait")
ACTIVE = admission.ACTIVE


def rows(db, sql, *args):
    return [dict(r) for r in db.execute(sql, args)]


def read(db, tid):
    t = db.execute("SELECT * FROM tasks WHERE task_id=?", (tid,)).fetchone()
    if not t:
        raise Invalid("task_id", (), "NOT_FOUND")
    return dict(t)


def batch(db, bid):
    return rows(
        db,
        "SELECT t.* FROM tasks t JOIN batch_items b USING(task_id) WHERE b.batch_id=? AND b.reused=0 ORDER BY b.input_index",
        bid,
    )


def remote(db, tid):
    r = life.remote_row(db, tid)
    return dict(r) if r else None


def action_scope(db, t, action):
    if action in ("submit", "enhance", "upload"):
        return replace(life.submission_scope(db, t, bind_batch=True), action=action)
    return life.scope_for(t, action)


def plan_for(db, t, action, now, *, create=False):
    scope = action_scope(db, t, action)
    for row in rows(
        db,
        "SELECT * FROM authorization_plans WHERE task_id=? AND task_version=? AND action=? AND expires_at>? AND rejected_at IS NULL AND (consumed_at IS NULL OR action='upload') ORDER BY approved_at DESC",
        t["task_id"],
        t["revision"],
        action,
        now,
    ):
        record = AuthorizationRecord.decode(dict(row, subject=t["task_id"]))
        if record.scope == scope:
            return record
    if not create:
        return None
    end = (
        now + 300000
        if action in ("close_task", "release_unresolved_slot")
        else t["deadline_at"]
    )
    require(now < end)
    record = AuthorizationRecord(str(uuid4()), scope, end)
    data = record.encode()
    data["task_id"] = data.pop("subject")
    insert(db, "authorization_plans", data)
    return record


def needed(db, t):
    actions = []
    scope = life.submission_scope(db, t)
    if scope.assets:
        actions.append("upload")
    opts = json.loads(
        json.loads(t["snapshot_json"]).get("request", {}).get("options_json", "{}")
    )
    if opts.get("enhance_prompt"):
        actions.append("enhance")
    return [*actions, "submit"]


def note(db, t, kind, now, **details):
    db.execute(
        """INSERT INTO task_events(task_id,task_revision,from_status,to_status,reason_code,event_type,created_at,details_json)
    VALUES (?,?,?,?,?,?,?,?)""",
        (
            t["task_id"],
            t["revision"],
            t["status"],
            t["status"],
            kind,
            kind,
            now,
            json.dumps({"version": 1, **details}),
        ),
    )


def admit(db, items, now, cap, trace, instance, policy, space_check=None):
    def init(db, bid):
        if space_check:
            new = {
                r[0]
                for r in db.execute(
                    "SELECT task_id FROM batch_items WHERE batch_id=? AND reused=0",
                    (bid,),
                )
            }
            if new:
                space_check(
                    [
                        (
                            row,
                            dict(
                                db.execute(
                                    "SELECT image_index,bytes FROM image_artifacts WHERE task_id=?",
                                    (row["task_id"],),
                                )
                            ),
                            row["task_id"] in new,
                        )
                        for row in db.execute("SELECT * FROM tasks WHERE " + ACTIVE)
                    ]
                )
        for t in batch(db, bid):
            actions = needed(db, t)
            db.execute(
                "UPDATE task_costs SET enhancement_enabled=? WHERE task_id=?",
                (int("enhance" in actions), t["task_id"]),
            )
            for action in actions:
                plan_for(db, t, action, now, create=True)
            note(
                db,
                t,
                "authorization_requested",
                now,
                trace_id=trace,
                backend_instance_id=instance,
                batch_id=bid,
                **policy,
            )

    return admission.accept_batch(
        db,
        items,
        now,
        cap,
        capacity=policy.get("capacity", 20),
        deferred=True,
        initialize=init,
    )


def plans(db, tids, now, action=None):
    with write(db):
        records = []
        for tid in tids:
            t = read(db, tid)
            if action:
                require(
                    action in ("close_task", "release_unresolved_slot")
                    and t["status"] in ("unknown", "recovery_pending", "closed")
                )
            elif t["status"] not in READY or now >= t["deadline_at"]:
                continue
            for name in [action] if action else needed(db, t):
                rec = plan_for(db, t, name, now, create=True)
                assert rec is not None
                if rec.approved_at is None:
                    records.append(rec)
        return records


def approve(db, records, now):
    with write(db):
        for record in records:
            t = read(db, record.scope.subject)
            require(plan_for(db, t, record.scope.action, now) == record)
            require(
                db.execute(
                    "UPDATE authorization_plans SET approved_at=? WHERE plan_id=? AND approved_at IS NULL AND expires_at>?",
                    (now, record.plan_id, now),
                ).rowcount
                == 1
            )


def ready(db, t, now):
    if not t["credential_identity"]:
        return False
    return all(
        (rec := plan_for(db, t, k, now)) and rec.approved_at is not None
        for k in needed(db, t)
    )


def gate(db, bid, now):
    todo = [t for t in batch(db, bid) if t["status"] in READY]
    if not todo or not all(ready(db, t, now) for t in todo):
        return []
    return todo


def transfer_grant(db, t, now):
    with write(db):
        current = task(db, t["task_id"], t["revision"], READY)
        require(ready(db, current, now) and now < current["deadline_at"])
        grant = plan_for(db, current, "upload", now)
        if not grant:
            raise Invalid("authorization", (), "AUTHORIZATION_REQUIRED")
        if grant.consumed_at is None:
            consume(db, grant.plan_id, grant.scope, now, sent=False)
            note(db, current, "transfer_authorized", now)


def begin(db, t, now, instance):
    rec = plan_for(db, t, "submit", now)
    require(rec)
    assert rec is not None

    def verify(db, current):
        note(
            db,
            current,
            "submission_authorized",
            now,
            backend_instance_id=instance,
            trace_id=str(uuid4()),
            batch_id=current["batch_id"],
            operation_id=str(uuid4()),
        )
        require(
            db.execute(
                "SELECT budget_status FROM batch_budgets WHERE batch_id=?",
                (current["batch_id"],),
            ).fetchone()[0]
            in ("within", "not_requested")
        )
        require(gate(db, current["batch_id"], now))
        for k in needed(db, current):
            if k == "upload":
                grant = plan_for(db, current, k, now)
                require(grant and grant.consumed_at is not None)
            elif k != "submit":
                other = plan_for(db, current, k, now)
                require(other)
                assert other is not None
                consume(db, other.plan_id, other.scope, now, sent=False)

    return life.begin_submission(
        db, t["task_id"], t["revision"], now, rec.plan_id, rec.scope, verify=verify
    )


def retry(db, t, aid, now, due):
    tid = t["task_id"]
    life.schedule_retry(
        db, tid, t["revision"] + 1, aid, now, due, proven_not_sent=True, transient=True
    )
    with write(db):
        current = task(db, tid, t["revision"] + 2, {"retry_wait"})
        for name in needed(db, current):
            old = db.execute(
                "SELECT * FROM authorization_plans WHERE task_id=? AND task_version=? AND action=? AND consumed_at IS NOT NULL AND expires_at>?",
                (tid, t["revision"], name, now),
            ).fetchone()
            require(old)
            prior = AuthorizationRecord.decode(dict(old, subject=tid))
            require(
                replace(prior.scope, version=current["revision"])
                == action_scope(db, current, name)
            )
            new = plan_for(db, current, name, now, create=True)
            assert new is not None
            db.execute(
                "UPDATE authorization_plans SET approved_at=?,expires_at=? WHERE plan_id=?",
                (now, old["expires_at"], new.plan_id),
            )


def view(db, tids, bid, now):
    if bid:
        tids = [
            x[0]
            for x in db.execute(
                "SELECT task_id FROM batch_items WHERE batch_id=? ORDER BY input_index",
                (bid,),
            )
        ]
    if not tids:
        raise Invalid("batch_id", (), "NOT_FOUND")
    result = []
    for tid in tids:
        t = read(db, tid)
        out = {
            k: t[k]
            for k in [
                "task_id",
                "batch_id",
                "provider",
                "resolved_model",
                "status",
                "attempt_count",
                "deadline_at",
                "created_at",
                "revision",
                "idempotency_key",
                "channel",
                "width",
                "height",
                "error_category",
                "error_phase",
                "generation_slot_held",
            ]
        }
        out["pending_actions"] = [
            r[0]
            for r in db.execute(
                "SELECT action FROM authorization_plans WHERE task_id=? AND task_version=? AND approved_at IS NULL AND rejected_at IS NULL AND expires_at>?",
                (tid, t["revision"], now),
            )
        ]
        if out["pending_actions"] and t["status"] in READY:
            out["next_action"] = {"tool": "recover_task", "arguments": {"task_id": tid}}
        if t["status"] == "unknown":
            out.update(retryable=False, resubmit_allowed=False)
        out["cost"] = dict(
            db.execute("SELECT * FROM task_costs WHERE task_id=?", (tid,)).fetchone()
        )
        out["warnings"] = (
            ["ESTIMATE_UNAVAILABLE"]
            if out["cost"]["estimate_status"]
            in ("failed", "unsupported", "unavailable")
            else []
        )
        from .results import progress

        progress(db, t, out)
        result.append(out)
    return result


def policy(db, tid):
    row = db.execute(
        "SELECT details_json FROM task_events WHERE task_id=? AND event_type='authorization_requested' ORDER BY event_id LIMIT 1",
        (tid,),
    ).fetchone()
    return json.loads(row[0]) if row else {}


def budget(db, bid, tasks, quotes, report, now, code):
    with write(db):
        for old, q in zip(tasks, quotes, strict=True):
            t = task(db, old["task_id"], old["revision"], READY)
            db.execute(
                """UPDATE task_costs SET estimate_status=?,estimated_amount=?,currency=?,estimated_at=?,budget_status=?,budget_checked_at=?,approximate=?,estimate_basis_json=?,estimate_range_json=?,estimate_confidence=? WHERE task_id=?""",
                (
                    q.estimate_status,
                    admission.amount(q.price),
                    q.price.currency if q.price else None,
                    now if q.price else None,
                    code or "within",
                    now,
                    q.approximate,
                    json.dumps({"basis": q.basis}) if q.basis else None,
                    json.dumps({"range": q.price_range}) if q.price_range else None,
                    q.confidence,
                    t["task_id"],
                ),
            )
            note(db, t, "budget_checked", now)
        db.execute(
            """UPDATE batch_budgets SET estimated_totals_json=?,estimated_count=?,unavailable_count=?,estimate_complete=?,budget_status=?,checked_at=? WHERE batch_id=?""",
            (
                json.dumps({a["currency"]: a["amount"] for a in report["totals"]}),
                report["estimated_count"],
                report["unavailable_count"],
                report["estimate_complete"],
                code or "within",
                now,
                bid,
            ),
        )


def fail_batch(db, bid, now, code, phase):
    with write(db):
        for t in batch(db, bid):
            if t["status"] in READY:
                transition(
                    db,
                    t,
                    "failed",
                    "preparation_failed",
                    now,
                    completed_at=now,
                    error_category=code,
                    error_phase=phase,
                )


def reject(db, t, aid, now, code, http):
    with write(db):
        current = task(db, t["task_id"], t["revision"] + 1, {"submitting"})
        life.finish_attempt(db, current, aid, now, "rejected", http=http)
        transition(
            db,
            current,
            "failed",
            "rejected",
            now,
            aid,
            generation_slot_held=0,
            slot_released_at=now,
            slot_release_reason="rejected",
            completed_at=now,
            error_category=code,
            error_phase="generation_submission",
        )


def evidence(db, t, aid, source, key, now):
    tid = t["task_id"]
    with write(db):
        task(db, tid, t["revision"] + 1, {"submitting"})
        a = db.execute(
            "SELECT * FROM attempts WHERE attempt_id=? AND task_id=?", (aid, tid)
        ).fetchone()
        require(a)
        column = "header_remote_id" if source == "header" else "body_remote_id"
        if a[column] and a[column] != key:
            db.execute(
                "UPDATE attempts SET error_category='CONFLICTING_TASK_ID' WHERE attempt_id=?",
                (aid,),
            )
        else:
            db.execute(f"UPDATE attempts SET {column}=? WHERE attempt_id=?", (key, aid))


def recover_submission(db, t, now, offset=5000):
    tid = t["task_id"]
    a = db.execute(
        "SELECT * FROM attempts WHERE task_id=? AND attempt_no=?",
        (tid, t["attempt_count"]),
    ).fetchone()
    if not a or not a["attempt_id"]:
        with write(db):
            transition(
                db,
                t,
                "unknown",
                "missing_attempt",
                now,
                error_category="SUBMISSION_UNKNOWN",
            )
        return
    head, body = a["header_remote_id"], a["body_remote_id"]
    key = head or body
    if (
        key
        and not a["error_category"]
        and (not head or not body or head == body)
        and not db.execute(
            "SELECT 1 FROM remote_tasks WHERE provider=? AND credential_identity=? AND remote_id=?",
            (t["provider"], t["credential_identity"], key),
        ).fetchone()
    ):
        life.record_remote_acceptance(
            db, tid, t["revision"], a["attempt_id"], now, head, body, delay=offset
        )
    else:
        life.mark_submission_unknown(
            db, tid, t["revision"], a["attempt_id"], now, head, body
        )


def sweep(db, now, restart=False, manual=()):
    previous = db.total_changes
    for t in rows(db, "SELECT * FROM tasks WHERE " + ACTIVE):
        tid = t["task_id"]
        if restart and t["status"] == "submitting":
            recover_submission(db, t, now)
            t = read(db, tid)
        with write(db):
            if tid in manual:
                continue
            if t["deadline_at"] <= now:
                if t["status"] in READY:
                    transition(db, t, "expired", "expired", now, completed_at=now)
                elif t["status"] == "running":
                    transition(
                        db,
                        t,
                        "unknown",
                        "deadline",
                        now,
                        error_category="SUBMISSION_UNKNOWN",
                    )
                    db.execute(
                        """UPDATE remote_tasks SET revision=revision+1,next_poll_at=max(coalesce(next_poll_at,0),?),reconciliation_started_at=?,reconciliation_deadline_at=? WHERE task_id=? AND terminal_at IS NULL AND polling_paused_reason IS NULL""",
                        (
                            t["deadline_at"] + 60000,
                            t["deadline_at"],
                            t["deadline_at"] + 1800000,
                            tid,
                        ),
                    )
                elif (
                    t["status"] == "materializing"
                    and not db.execute(
                        "SELECT 1 FROM remote_tasks WHERE task_id=? AND terminal_at>=? AND reconciliation_deadline_at>?",
                        (tid, t["deadline_at"], now),
                    ).fetchone()
                ):
                    transition(
                        db,
                        t,
                        "recovery_pending",
                        "incomplete",
                        now,
                        error_category="ARTIFACT_UNAVAILABLE",
                    )
            if now >= t["deadline_at"] + 1800000:
                db.execute(
                    "UPDATE remote_tasks SET next_poll_at=NULL,polling_paused_reason='window_elapsed',revision=revision+1 WHERE task_id=? AND next_poll_at IS NOT NULL AND terminal_at IS NULL",
                    (tid,),
                )

    return db.total_changes != previous


def operation(db, t, kind, index, now, instance):
    with write(db):
        current = task(db, t["task_id"], t["revision"], {t["status"]})
        if kind in ("upload", "estimate"):
            require(ready(db, current, now) and now < current["deadline_at"])
        count = db.execute(
            "SELECT count(*) FROM task_events WHERE task_id=? AND event_type=? AND json_extract(details_json,'$.item')=? AND (? != 'download' OR task_revision=?)",
            (t["task_id"], kind, index, kind, t["revision"]),
        ).fetchone()[0]
        if count >= 3:
            raise Invalid(kind, (), "RETRY_EXHAUSTED")
        note(
            db,
            current,
            kind,
            now,
            item=index,
            operation_id=str(uuid4()),
            backend_instance_id=instance,
            trace_id=str(uuid4()),
            batch_id=t["batch_id"],
        )
        return count + 1


def resume(db, tid, now):
    with write(db):
        t = read(db, tid)
        if t["status"] == "recovery_pending":
            transition(
                db, t, "materializing", "manual_recovery", now, error_category=None
            )
        elif t["status"] in ("unknown", "running"):
            require(
                db.execute(
                    "UPDATE remote_tasks SET revision=revision+1,next_poll_at=?,polling_paused_reason=NULL WHERE task_id=? AND credential_identity IS NOT NULL AND terminal_at IS NULL",
                    (now, tid),
                ).rowcount
                == 1
            )
        else:
            require(False)


def load(db):
    # Closed unknown submissions can still hold a slot. Read both sets in
    # the same statement, independently of the unfinished-task filter.
    return dict(
        db.execute(
            """SELECT count(*) AS unfinished,
            (SELECT count(*) FROM tasks WHERE generation_slot_held=1) AS held,
            (SELECT count(*) FROM tasks WHERE generation_slot_held=1
                AND status IN ('unknown','closed')) AS unresolved,
            count(*) FILTER(WHERE status='queued') AS queued,
            count(*) FILTER(WHERE status='recovery_pending') AS recovery_pending,
            min(created_at) AS oldest FROM tasks WHERE """
            + ACTIVE
        ).fetchone()
    )


def finalize(db, t, now, r, raw, result, expires, aid=None, usage=()):

    from hashlib import sha256

    from .results import manifest

    tid = t["task_id"]

    def change(db, ref):
        if aid:
            row = task(db, tid, t["revision"] + 1, {"submitting"})
            life.finish_attempt(db, row, aid, now, "response_received")
        else:
            row = task(db, tid, t["revision"], {"running", "unknown"})
            life.finish_remote_poll(db, row, r["revision"], now, raw, True, ref)
        transition(
            db,
            row,
            "materializing",
            "remote_terminal",
            now,
            aid,
            generation_slot_held=0,
            slot_released_at=now,
            slot_release_reason="terminal",
            response_ref=ref,
            error_category=None,
            error_phase=None,
        )

    refs = [sha256(x.source.encode()).hexdigest() for x in result.artifacts]
    manifest(
        db,
        tid,
        result.artifact_type,
        t["expected_count"],
        refs,
        now,
        expires=expires,
        sources=json.dumps([asdict(x) for x in result.artifacts]).encode(),
        finalize=change,
        mapping=result.artifacts,
    )
    settlement(db, tid, now, usage)


def enhancement(db, t, quota):
    with write(db):
        db.execute(
            "UPDATE task_costs SET enhancement_usage_json=? WHERE task_id=? AND enhancement_enabled=1",
            (json.dumps({"quota": quota}), t["task_id"]),
        )


def settlement(db, tid, now, usage):
    from decimal import Decimal

    from ..domain.models import Money

    data = dict(usage)
    if "currency" in data and "amount" in data:
        admission.settle(
            db, tid, "settled", now, Money(Decimal(data["amount"]), data["currency"])
        )


def source_data(db, tid):
    from .protected import entropy, unprotect

    row = db.execute(
        "SELECT * FROM result_manifests WHERE task_id=?", (tid,)
    ).fetchone()
    require(row)
    if not row["sources_encrypted"]:
        return []
    return json.loads(
        unprotect(row["sources_encrypted"], entropy((tid, row["manifest_digest"])))
    )


def defer_poll(db, t, r, now, raw, state, due, problem, pause):
    tid = t["task_id"]
    life.poll(
        db,
        tid,
        r["revision"],
        now,
        raw,
        state,
        None if pause else due,
        reconcile_until=r["reconciliation_deadline_at"],
        error=problem,
    )
    if pause:
        with write(db):
            db.execute(
                "UPDATE remote_tasks SET polling_paused_reason=? WHERE task_id=?",
                (pause, tid),
            )
            if t["status"] == "running":
                transition(
                    db,
                    t,
                    "unknown",
                    "poll_paused",
                    now,
                    error_category=pause,
                    error_phase="remote_polling",
                )


def restore_links(db, t):
    from .protected import entropy, unprotect

    return tuple(
        (
            r["source_url_digest"],
            unprotect(
                r["source_url_encrypted"],
                entropy(
                    (t["idempotency_key"], r["input_index"], r["source_url_digest"])
                ),
            ).decode(),
        )
        for r in rows(
            db,
            "SELECT * FROM reference_assets WHERE task_id=? AND source_kind='public_url'",
            t["task_id"],
        )
    )


def missing(db, t, now):
    with write(db):
        row = task(db, t["task_id"], t["revision"], {"materializing"})
        transition(
            db,
            row,
            "recovery_pending",
            "incomplete",
            now,
            error_category="ARTIFACT_UNAVAILABLE",
            error_phase="artifact_download",
        )


def record(db, t, kind, now, details):
    with write(db):
        note(db, t, kind, now, **details)
