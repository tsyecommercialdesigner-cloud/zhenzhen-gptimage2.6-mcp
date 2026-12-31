"""Read-only artifact selection and exact-operation authorization."""

import hashlib
import json
from uuid import uuid4

from ..domain.models import Invalid, Route
from ..domain.policy import Scope
from . import queue as q
from . import transactions as tx
from .authorization import AuthorizationRecord


def entries(db, tid):
    t = q.read(db, tid)
    return t, q.view(db, [tid], None, 0)[0]


def closed(db, tid, index):
    t = q.read(db, tid)
    tx.require(t["status"] == "closed")
    row = db.execute(
        """SELECT * FROM pending_image_artifacts WHERE task_id=? AND image_index=?""",
        (tid, index),
    ).fetchone()
    if not row:
        row = db.execute(
            """SELECT a.*,m.metadata_json,'registered' candidate_kind,'verified_digest' evidence_level FROM image_artifacts a JOIN image_format_metadata m USING(task_id,image_index) WHERE task_id=? AND image_index=?""",
            (tid, index),
        ).fetchone()
    if (
        not row
        or row["candidate_kind"] == "quarantined"
        or db.execute(
            "SELECT 1 FROM artifact_cleanup_events WHERE task_id=? AND image_index=? AND state IN ('deleted','uncertain','intent')",
            (tid, index),
        ).fetchone()
    ):
        raise Invalid("artifact", (), "ARTIFACT_UNAVAILABLE")
    return t, dict(row)


def plan(db, t, action, details, now):
    digest = hashlib.sha256(json.dumps(details, sort_keys=True).encode()).hexdigest()
    scope = Scope(
        t["task_id"],
        action,
        Route(t["provider"], t["resolved_model"]),
        t["revision"],
        digest,
        (),
        1,
        None,
        t["credential_identity"] or "local-only",
    )
    record = AuthorizationRecord(uuid4().hex, scope, now + 300000)
    tx.propose(db, record)
    return record


def consume(db, record, now):
    with tx.write(db):
        t = q.read(db, record.scope.subject)
        tx.require(t["revision"] == record.scope.version)
        tx.consume(db, record.plan_id, record.scope, now, sent=None)


def accept_size(db, root, t, row, record, now):
    from .results import verified_path

    verified_path(root, row["local_path"], row["sha256"], row["bytes"])
    with tx.write(db):
        tid = t["task_id"]
        tx.task(db, tid, t["revision"], {"recovery_pending"})
        tx.require(
            record.scope.action == "accept_gif_size"
            and record.scope.subject == tid
            and record.scope.version == t["revision"]
        )
        tx.consume(db, record.plan_id, record.scope, now, sent=None)
        tx.require(
            db.execute(
                "DELETE FROM pending_image_artifacts WHERE task_id=? AND image_index=? AND candidate_kind='size_confirmation' AND sha256=?",
                (tid, row["image_index"], row["sha256"]),
            ).rowcount
            == 1
        )
        db.execute(
            """INSERT INTO image_artifacts VALUES(?,?,'animated_gif',?,'managed_relative',?,?,?,?,?,NULL,?)""",
            (
                tid,
                row["image_index"],
                row["local_path"],
                row["sha256"],
                row["mime_type"],
                row["bytes"],
                row["width"],
                row["height"],
                now,
            ),
        )
        meta = json.loads(row["metadata_json"])
        meta.update(confirmation_required=False, version=1)
        db.execute(
            "INSERT INTO image_format_metadata VALUES(?,?,?)",
            (tid, row["image_index"], json.dumps(meta)),
        )
        db.execute(
            "UPDATE result_manifests SET sources_encrypted=NULL WHERE task_id=?", (tid,)
        )
        tx.transition(
            db,
            t,
            "succeeded",
            "size_confirmed",
            now,
            completed_at=now,
            error_category=None,
            error_phase=None,
            error_cause=None,
        )


def static_candidates(db, tid, digest):
    t = q.read(db, tid)
    record = db.execute(
        "SELECT digest,accepted_at FROM static_size_candidates WHERE task_id=?", (tid,)
    ).fetchone()
    tx.require(record and record[0] == digest)
    if record[1] is not None and t["status"] == "succeeded":
        return t, []
    tx.require(
        record[1] is None
        and t["status"] == "recovery_pending"
        and t["error_category"] == "SIZE_MISMATCH"
        and t["operation"] in ("text_to_image", "image_to_image")
    )
    rows = [
        dict(r)
        for r in db.execute(
            "SELECT * FROM pending_image_artifacts WHERE task_id=? ORDER BY image_index",
            (tid,),
        )
    ]
    tx.require(
        0 < len(rows) <= 4
        and all(
            r["image_index"] == i
            and r["candidate_kind"] == "legacy_unverified"
            and r["mime_type"] in ("image/png", "image/jpeg", "image/webp")
            for i, r in enumerate(rows)
        )
    )
    identity = [(r["image_index"], r["sha256"], r["width"], r["height"]) for r in rows]
    tx.require(
        hashlib.sha256(json.dumps(identity, separators=(",", ":")).encode()).hexdigest()
        == digest
    )
    return t, rows


def register_static(db, root, t, rows, digest, record, now):
    from .results import verified_path

    tid = t["task_id"]
    for r in rows:
        verified_path(root, r["local_path"], r["sha256"], r["bytes"], legacy=True)
    with tx.write(db):
        tx.require(static_candidates(db, tid, digest) == (t, rows))
        tx.require(
            record.scope.action == "accept_static_size"
            and record.scope.subject == tid
            and record.scope.version == t["revision"]
        )
        tx.consume(db, record.plan_id, record.scope, now, sent=None)
        for r in rows:
            idx = r["image_index"]
            db.execute(
                "INSERT INTO image_artifacts VALUES(?,?,?,?,'legacy_absolute',?,?,?,?,?,?,?)",
                (
                    tid,
                    idx,
                    "single_image" if len(rows) == 1 else "image_group",
                    r["local_path"],
                    r["sha256"],
                    r["mime_type"],
                    r["bytes"],
                    r["width"],
                    r["height"],
                    r["revised_prompt"],
                    now,
                ),
            )
            meta = {
                "version": 1,
                "warnings": ["SIZE_MISMATCH"]
                if (t["width"], t["height"]) != (r["width"], r["height"])
                else [],
            }
            db.execute(
                "INSERT INTO image_format_metadata VALUES(?,?,?)",
                (tid, idx, json.dumps(meta)),
            )
        db.execute("DELETE FROM pending_image_artifacts WHERE task_id=?", (tid,))
        db.execute(
            "UPDATE static_size_candidates SET accepted_at=? WHERE task_id=?",
            (now, tid),
        )
        tx.transition(
            db,
            t,
            "succeeded",
            "size_confirmed",
            now,
            completed_at=now,
            expected_count=len(rows),
            error_category=None,
            error_phase=None,
            error_cause=None,
        )
