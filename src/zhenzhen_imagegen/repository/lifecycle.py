"""Compare-and-swap operations for task, attempt and remote state."""

import json
from decimal import Decimal
from uuid import uuid4

from ..domain.models import Money, Route
from ..domain.policy import Scope
from .transactions import consume, event, require, task, transition, write


def scope_for(row, action, assets=(), maximum=None):
    return Scope(
        row["task_id"],
        action,
        Route(row["provider"], row["resolved_model"]),
        row["revision"],
        row["input_digest"],
        assets,
        row["expected_count"] or 1,
        maximum,
        row["credential_identity"],
    )


def submission_scope(db, t, *, bind_batch=False):
    price = db.execute(
        "SELECT max_cost,budget_currency FROM task_costs WHERE task_id=?",
        (t["task_id"],),
    ).fetchone()
    require(price)
    maximum = Money(Decimal(price[0]), price[1]) if price[0] is not None else None
    request = json.loads(t["snapshot_json"]).get("request", {})
    assets = [a["identity"] for a in request.get("references", [])]
    if request.get("overlay"):
        assets.append(request["overlay"][1]["identity"])
    linked = db.execute(
        """SELECT input_index,coalesce(sha256,source_url_digest) FROM reference_assets
        WHERE task_id=? ORDER BY input_index IS NULL,input_index""",
        (t["task_id"],),
    ).fetchall()
    if linked:
        require(
            all(
                assets
                and (index is None or index < len(assets))
                and assets[index if index is not None else -1] == identity
                for index, identity in linked
            )
        )
    scope = scope_for(t, "submit", tuple(assets), maximum)
    if not bind_batch:
        return scope
    from dataclasses import replace
    from hashlib import sha256

    budget = db.execute(
        "SELECT max_total_cost,budget_currency FROM batch_budgets WHERE batch_id=?",
        (t["batch_id"],),
    ).fetchone()
    require(budget)
    identity = [
        scope.request_digest,
        t["resolved_digest"],
        t["contract_version"],
        t["batch_id"],
        *budget,
    ]
    return replace(
        scope, request_digest=sha256(json.dumps(identity).encode()).hexdigest()
    )


def begin_submission(db, tid, rev, now, plan, scope: Scope, limit=6, *, verify=None):
    with write(db):
        t = task(db, tid, rev, {"queued", "uploading", "retry_wait"})
        require(
            now < t["deadline_at"]
            and not t["generation_slot_held"]
            and t["attempt_count"] < 3
            and (t["next_attempt_at"] or 0) <= now
        )
        if t["attempt_count"]:
            require(
                db.execute(
                    "SELECT 1 FROM attempts WHERE task_id=? AND attempt_no=? AND submission_certainty='not_sent'",
                    (tid, t["attempt_count"]),
                ).fetchone()
            )
        require(
            db.execute(
                "SELECT count(*) FROM tasks WHERE generation_slot_held=1"
            ).fetchone()[0]
            < limit
            <= 6
        )
        require(scope == submission_scope(db, t, bind_batch=verify is not None))
        if verify:
            verify(db, t)
        consume(db, plan, scope, now, sent=False)
        aid = str(uuid4())
        n = t["attempt_count"] + 1
        db.execute(
            "INSERT INTO attempts(task_id,attempt_no,attempt_id,started_at,submission_certainty) VALUES(?,?,?,?,'prepared')",
            (tid, n, aid, now),
        )
        transition(
            db,
            t,
            "submitting",
            "prepared",
            now,
            aid,
            attempt_count=n,
            generation_slot_held=1,
            slot_acquired_at=now,
            slot_released_at=None,
            slot_release_reason=None,
            next_attempt_at=None,
        )
        return aid


def finish_attempt(db, t, aid, now, certainty, header=None, body=None, http=None):
    require(
        db.execute(
            """UPDATE attempts SET finished_at=?,submission_certainty=?,header_remote_id=?,body_remote_id=?,http_status=?
      WHERE task_id=? AND attempt_no=? AND attempt_id=? AND submission_certainty IN ('prepared','unknown')""",
            (now, certainty, header, body, http, t["task_id"], t["attempt_count"], aid),
        ).rowcount
        == 1
    )


def schedule_retry(
    db, tid, rev, aid, now, due, *, proven_not_sent: bool, transient: bool
):
    with write(db):
        t = task(db, tid, rev, {"submitting"})
        require(
            proven_not_sent
            and transient
            and t["attempt_count"] < 3
            and now < due < t["deadline_at"]
        )
        finish_attempt(db, t, aid, now, "not_sent")
        transition(
            db,
            t,
            "retry_wait",
            "not_sent",
            now,
            aid,
            generation_slot_held=0,
            slot_released_at=now,
            slot_release_reason="not_sent",
            next_attempt_at=due,
        )


def mark_submission_unknown(db, tid, rev, aid, now, header=None, body=None, http=None):
    with write(db):
        t = task(db, tid, rev, {"submitting"})
        finish_attempt(db, t, aid, now, "unknown", header, body, http)
        transition(
            db,
            t,
            "unknown",
            "submission_unknown",
            now,
            aid,
            error_category="SUBMISSION_UNKNOWN",
            error_phase="generation_submission",
        )


def record_remote_acceptance(
    db,
    tid,
    rev,
    aid,
    now,
    header,
    body,
    http: int | None = 200,
    *,
    accepted_at=None,
    delay=0,
):
    with write(db):
        t = task(db, tid, rev, {"submitting", "unknown"})
        remote = header or body
        require(
            t["credential_identity"]
            and remote
            and remote.strip()
            and (header is None or body is None or header == body)
        )
        a = db.execute(
            "SELECT * FROM attempts WHERE task_id=? AND attempt_id=?", (tid, aid)
        ).fetchone()
        require(
            a
            and all(
                v in (None, remote)
                for v in (a["header_remote_id"], a["body_remote_id"])
            )
        )
        finish_attempt(
            db,
            t,
            aid,
            now,
            "accepted",
            header or a["header_remote_id"],
            body or a["body_remote_id"],
            http,
        )
        db.execute(
            """INSERT INTO remote_tasks(task_id,provider,credential_identity,remote_id,accepted_attempt_id,submitted_at,accepted_at,updated_at,next_poll_at,normalized_status)
         VALUES(?,?,?,?,?,?,?,?,?,'pending')""",
            (
                tid,
                t["provider"],
                t["credential_identity"],
                remote,
                aid,
                a["started_at"],
                now if accepted_at is None else accepted_at,
                now,
                now + delay,
            ),
        )
        transition(
            db,
            t,
            "running",
            "accepted",
            now,
            aid,
            error_category=None,
            error_phase=None,
        )


def remote_row(db, tid):
    return db.execute("SELECT * FROM remote_tasks WHERE task_id=?", (tid,)).fetchone()


def poll(
    db, tid, revision, now, raw, normalized, due, *, reconcile_until=None, error=None
):
    with write(db):
        r = remote_row(db, tid)
        require(
            r
            and r["credential_identity"]
            and not r["terminal_at"]
            and normalized in ("running", "pending", "unknown")
        )
        require(
            db.execute(
                """UPDATE remote_tasks SET revision=revision+1,remote_status=?,normalized_status=?,updated_at=?,last_polled_at=?,
          next_poll_at=?,poll_count=poll_count+1,last_poll_error=?,poll_failure_count=CASE WHEN ? IS NULL THEN 0 ELSE poll_failure_count+1 END,
          reconciliation_started_at=coalesce(reconciliation_started_at,?),reconciliation_deadline_at=coalesce(reconciliation_deadline_at,?),
          reconciliation_count=reconciliation_count+? WHERE task_id=? AND revision=? AND polling_paused_reason IS NULL
          AND EXISTS(SELECT 1 FROM tasks WHERE task_id=? AND status IN ('running','unknown'))""",
                (
                    raw,
                    normalized,
                    now,
                    now,
                    due,
                    error,
                    error,
                    now if reconcile_until else None,
                    reconcile_until,
                    int(bool(reconcile_until)),
                    tid,
                    revision,
                    tid,
                ),
            ).rowcount
            == 1
        )
        t = db.execute("SELECT * FROM tasks WHERE task_id=?", (tid,)).fetchone()
        for changed, reason in (
            (raw != r["remote_status"], "remote_status"),
            (
                bool(error) != bool(r["last_poll_error"]),
                "poll_failure" if error else "poll_recovered",
            ),
            (
                reconcile_until and not r["reconciliation_started_at"],
                "reconciliation_started",
            ),
        ):
            if changed:
                event(db, tid, t["revision"], t["status"], t["status"], reason, now)


def finish_remote_poll(db, row, remote_rev, now, raw, success, ref):
    """Commit the terminal poll inside the caller's task/manifest transaction."""
    require(ref)
    require(
        db.execute(
            """UPDATE remote_tasks SET revision=revision+1,remote_status=?,normalized_status=?,
            terminal_at=?,updated_at=?,last_polled_at=?,next_poll_at=NULL,last_response_ref=?,
            last_poll_error=NULL,poll_failure_count=0,poll_count=poll_count+1,
            reconciliation_count=reconciliation_count+?
            WHERE task_id=? AND revision=? AND terminal_at IS NULL AND credential_identity IS NOT NULL""",
            (
                raw,
                "completed" if success else "failed",
                now,
                now,
                now,
                ref,
                int(now >= row["deadline_at"]),
                row["task_id"],
                remote_rev,
            ),
        ).rowcount
        == 1
    )


def record_remote_terminal(
    db, tid, rev, remote_rev, now, raw, success, ref, error=None
):
    with write(db):
        t = task(db, tid, rev, {"running", "unknown"})
        finish_remote_poll(db, t, remote_rev, now, raw, success, ref)
        transition(
            db,
            t,
            "materializing" if success else "failed",
            "remote_terminal",
            now,
            generation_slot_held=0,
            slot_released_at=now,
            slot_release_reason="terminal",
            response_ref=ref,
            completed_at=None if success else now,
            error_category=None
            if success
            else (
                "REMOTE_GENERATION_TIMEOUT"
                if error == "REMOTE_GENERATION_TIMEOUT"
                else "REMOTE_FAILED"
            ),
        )


def close_task(db, tid, rev, now, plan, release=None):
    with write(db):
        t = task(db, tid, rev, {"unknown", "recovery_pending"})
        consume(db, plan, scope_for(t, "close_task"), now, sent=None)
        db.execute(
            "INSERT INTO closure_records VALUES(?,?,?,?)",
            (tid, t["status"], "user_confirmed", now),
        )
        if release:
            release_record(db, t, release, now)
        transition(
            db,
            t,
            "closed",
            "closed",
            now,
            completed_at=now,
            **release_fields(now) if release else {},
        )
        if release:
            event(db, tid, rev + 1, "closed", "closed", "slot_released", now)


def release_record(db, t, plan, now):
    require(t["generation_slot_held"])
    consume(db, plan, scope_for(t, "release_unresolved_slot"), now, sent=None)
    tid = t["task_id"]
    db.execute(
        """INSERT INTO slot_release_records VALUES (?,?,?,?,'explicit',?,1,'unresolved_risk_accepted',?,?)""",
        (
            str(uuid4()),
            tid,
            t["status"],
            int(remote_row(db, tid) is not None),
            plan,
            t["revision"],
            now,
        ),
    )


def release_fields(now):
    return {
        "generation_slot_held": 0,
        "slot_released_at": now,
        "slot_release_reason": "explicit",
    }


def release_unresolved_slot(db, tid, rev, now, plan):
    with write(db):
        t = task(db, tid, rev, {"closed"})
        release_record(db, t, plan, now)
        transition(db, t, "closed", "slot_released", now, **release_fields(now))
