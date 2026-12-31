"""Local writes. No IO callbacks, network waits or interactive approval inside transactions."""

import sqlite3
from contextlib import contextmanager

from ..domain.models import Invalid
from ..domain.policy import Scope
from .authorization import AuthorizationRecord


def require(condition):
    if not condition:
        raise Invalid("task_id", (), "STATE_CONFLICT")


@contextmanager
def write(db: sqlite3.Connection):
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.commit()
    finally:
        if db.in_transaction:
            db.rollback()


def insert(db, table, values):
    # Only internal SQL identifiers and fixed field lists.
    db.execute(
        f"INSERT INTO {table} ({','.join(values)}) VALUES ({','.join('?' for _ in values)})",
        tuple(values.values()),
    )


def task(db, tid, rev, states):
    row = db.execute("SELECT * FROM tasks WHERE task_id=?", (tid,)).fetchone()
    require(row and row["revision"] == rev and row["status"] in states)
    return row


def event(db, tid, rev, previous, status, action, now, attempt=None):
    db.execute(
        """INSERT INTO task_events(task_id,task_revision,from_status,to_status,reason_code,event_type,created_at,attempt_id)
        VALUES (?,?,?,?,?,?,?,?)""",
        (tid, rev, previous, status, action, action, now, attempt),
    )


def transition(db, row, status, action, now, attempt=None, **fields):
    tid, rev, old = row["task_id"], row["revision"], row["status"]
    cols = "".join(f",{k}=?" for k in fields)
    require(
        db.execute(
            f"""UPDATE tasks SET revision=revision+1,status=?,updated_at=?{cols}
        WHERE task_id=? AND revision=? AND status=?""",
            (status, now, *fields.values(), tid, rev, old),
        ).rowcount
        == 1
    )
    event(db, tid, rev + 1, old, status, action, now, attempt)


def history(db, tid, limit=20):
    require(1 <= limit <= 100)
    rows = db.execute(
        """SELECT event_id,event_type,reason_code,from_status,to_status,created_at,task_revision
      FROM task_events WHERE task_id=? ORDER BY created_at DESC,event_id DESC LIMIT ?""",
        (tid, limit),
    ).fetchall()
    return [dict(r) for r in rows], (
        not rows or any(r["event_type"] is None for r in rows)
    )


def propose(db, record: AuthorizationRecord, *, batch=False):
    values = record.encode()
    AuthorizationRecord.decode(values)
    require(record.approved_at is None and record.consumed_at is None)
    values["batch_id" if batch else "task_id"] = values.pop("subject")
    with write(db):
        insert(db, "authorization_plans", values)


def decide(db, plan, now, *, approved: bool):
    field = "approved_at" if approved else "rejected_at"
    with write(db):
        require(
            db.execute(
                f"""UPDATE authorization_plans SET {field}=? WHERE plan_id=? AND
           approved_at IS NULL AND rejected_at IS NULL AND expires_at>?""",
                (now, plan, now),
            ).rowcount
            == 1
        )


def consume(db, plan: str, scope: Scope, now: int, *, sent: bool | None, batch=False):
    require(db.in_transaction)
    row = db.execute(
        "SELECT * FROM authorization_plans WHERE plan_id=?", (plan,)
    ).fetchone()
    require(row and row["rejected_at"] is None)
    subject = row["batch_id" if batch else "task_id"]
    require(subject == scope.subject)
    AuthorizationRecord.decode(dict(row, subject=subject)).grant().verify(
        scope, now, sent=sent
    )
    require(
        db.execute(
            """UPDATE authorization_plans SET consumed_at=? WHERE plan_id=? AND
        consumed_at IS NULL AND approved_at<=? AND expires_at>?""",
            (now, plan, now, now),
        ).rowcount
        == 1
    )
