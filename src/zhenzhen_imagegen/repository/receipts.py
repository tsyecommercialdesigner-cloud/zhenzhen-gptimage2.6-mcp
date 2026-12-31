"""Only local evidence can be replayed. No provider operation is accepted here."""

import json
import os
import sqlite3
import time
from dataclasses import asdict, dataclass
from uuid import UUID

from . import protected
from .lifecycle import record_remote_acceptance, remote_row
from .transactions import require


@dataclass(frozen=True)
class Receipt:
    task_id: str
    attempt_id: str
    provider: str
    credential: str
    remote_id: str
    accepted_at: int
    received_at: int
    source: str
    version: int = 1

    def name(self):
        require(
            self.version == 1
            and self.source in {"header", "body", "both"}
            and 0 <= self.accepted_at <= self.received_at
        )
        require(self.remote_id and not any(c in self.remote_id for c in "/?#\n\r"))
        return f"{UUID(self.task_id)}.{UUID(self.attempt_id)}.receipt"


def store(root, r):
    name = r.name()
    cipher = protected.protect(json.dumps(asdict(r)).encode(), name.encode())
    folder = root / "responses"
    folder.mkdir(exist_ok=True)
    require(not folder.is_symlink() and not folder.is_junction())
    path = folder / name
    with path.open("xb") as f:
        f.write(cipher)
        f.flush()
        os.fsync(f.fileno())
    return path


def restore(db, path):
    require(not path.is_symlink() and path.stat().st_size <= 65536)
    r = Receipt(
        **json.loads(protected.unprotect(path.read_bytes(), path.name.encode()))
    )
    require(r.name() == path.name)
    return bind(db, r)


def bound(db, r):
    prior = remote_row(db, r.task_id)
    if not prior:
        return False
    require(
        (
            prior["provider"],
            prior["credential_identity"],
            prior["remote_id"],
            prior["accepted_attempt_id"],
        )
        == (r.provider, r.credential, r.remote_id, r.attempt_id)
    )
    return True


def bind(db, r):
    r.name()
    if bound(db, r):
        return False
    t = db.execute("SELECT * FROM tasks WHERE task_id=?", (r.task_id,)).fetchone()
    require(
        t and t["credential_identity"] == r.credential and t["provider"] == r.provider
    )
    record_remote_acceptance(
        db,
        r.task_id,
        t["revision"],
        r.attempt_id,
        r.received_at,
        None if r.source == "body" else r.remote_id,
        None if r.source == "header" else r.remote_id,
        http=None,
        accepted_at=r.accepted_at,
    )
    return True


class ReceiptGuard:
    def __init__(self):
        self.paused = False

    def persist(self, db, root, r, budget_ms=5000):
        end = time.monotonic() + min(5000, budget_ms) / 1000
        try:
            for _ in range(3):
                remaining = int((end - time.monotonic()) * 1000)
                if remaining <= 0:
                    break
                try:
                    db.execute(f"PRAGMA busy_timeout={remaining}")
                    bind(db, r)
                    return
                except sqlite3.OperationalError as exc:
                    try:
                        if bound(db, r):
                            return
                    except sqlite3.Error:
                        break
                    if getattr(exc, "sqlite_errorcode", None) != sqlite3.SQLITE_BUSY:
                        break
        finally:
            db.execute("PRAGMA busy_timeout=5000")
        self.paused = True
        try:
            store(root, r)
        except (OSError, ValueError, protected.Unavailable):
            raise RuntimeError("Evidence at risk. Pause new submissions.") from None
        raise RuntimeError("Protected receipt pending. Pause new submissions.")
