"""Cleanup intent before unlink. Incomplete evidence protects the slot on restart."""

from uuid import uuid4

from .transactions import require, write

AGE = 90 * 86400000


def enabled(db):
    return bool(
        db.execute(
            "SELECT enabled FROM artifact_retention_policy WHERE singleton=1"
        ).fetchone()[0]
    )


def configure(db, enabled, now):
    with write(db):
        db.execute(
            "UPDATE artifact_retention_policy SET enabled=?,updated_at=? WHERE singleton=1",
            (int(enabled), now),
        )


def eligible(db):
    from collections import Counter

    candidates = [
        dict(r)
        for r in db.execute("""SELECT a.*,t.completed_at,t.expected_count FROM image_artifacts a JOIN tasks t USING(task_id)
    WHERE t.status='succeeded' AND t.completed_at IS NOT NULL
    AND NOT EXISTS(SELECT 1 FROM artifact_cleanup_events e WHERE e.task_id=a.task_id AND e.image_index=a.image_index AND e.state IN ('intent','uncertain','deleted'))
    AND NOT EXISTS(SELECT 1 FROM artifact_cleanup_status c WHERE c.task_id=a.task_id AND c.image_index=a.image_index)
    AND NOT EXISTS(SELECT 1 FROM tasks busy WHERE busy.status NOT IN ('closed','failed','cancelled','succeeded','expired')
    AND (instr(busy.snapshot_json,a.sha256)>0 OR EXISTS(SELECT 1 FROM reference_assets r WHERE r.task_id=busy.task_id AND r.source_task_id=a.task_id AND r.source_image_index=a.image_index)))""")
    ]
    counts = Counter(r["task_id"] for r in candidates)
    return [
        r
        for r in candidates
        if r["artifact_type"] != "layer_group"
        or counts[r["task_id"]] == r["expected_count"]
    ]


def begin(db, rows, now, plan):
    with write(db):
        if not plan and not enabled(db):
            return []
        current = eligible(db)
        if any(r not in current or (not plan and stamp(r) >= now - AGE) for r in rows):
            return []
        ids = []
        for r in rows:
            eid = uuid4().hex
            db.execute(
                """INSERT INTO artifact_cleanup_events VALUES(?,?,?,?,?,?,?,?,'intent',NULL,?,?)""",
                (
                    eid,
                    r["task_id"],
                    r["image_index"],
                    r["local_path"],
                    r["sha256"],
                    r["bytes"],
                    "manual" if plan else "automatic",
                    plan,
                    now,
                    now,
                ),
            )
            ids.append(eid)
        return ids


def finish(db, row, eid, state, now):
    with write(db):
        require(
            db.execute(
                "UPDATE artifact_cleanup_events SET state=?,updated_at=? WHERE event_id=? AND state='intent'",
                (state, now, eid),
            ).rowcount
            == 1
        )
        if state == "deleted":
            db.execute(
                "INSERT INTO artifact_cleanup_status VALUES(?,?,?,?)",
                (row["task_id"], row["image_index"], now, eid),
            )


def stamp(row):
    return (
        row["completed_at"]
        if row["artifact_type"] == "layer_group"
        else row["created_at"]
    )


def group(row):
    return row["task_id"], -1 if row["artifact_type"] == "layer_group" else row[
        "image_index"
    ]


def select(rows, before=None, keep=None, single=None):
    require(
        sum(v is not None for v in (before, keep, single)) == 1
        and (keep is None or type(keep) == int and keep >= 0)
    )
    units = {}
    for r in sorted(rows, key=lambda x: (stamp(x), group(x)), reverse=True):
        units.setdefault(group(r), []).append(r)
    saved = 0
    selected = []
    for unit in units.values():
        if single is not None:
            selected.extend(
                r for r in unit if (r["task_id"], r["image_index"]) == single
            )
        elif (before is not None and stamp(unit[0]) >= before) or (
            keep is not None and saved < keep
        ):
            saved += len(unit)
        else:
            selected.extend(unit)
    return {
        "items": selected,
        "count": len(selected),
        "bytes": sum(r["bytes"] for r in selected),
        "retained_count": len(rows) - len(selected),
        "layer_exception": single is not None
        and bool(selected)
        and selected[0]["artifact_type"] == "layer_group",
        "boundary_group_retained": keep is not None and saved > keep,
    }


def automatic_round(rows, limit=100):
    """Oldest first. Leave a group that would cross the budget intact."""
    units = {}
    for row in sorted(rows, key=lambda r: (stamp(r), group(r))):
        units.setdefault(group(row), []).append(row)
    selected = []
    for unit in units.values():
        if len(selected) + len(unit) > limit:
            break
        selected.extend(unit)
    return selected


def reconcile(db, now):
    with write(db):
        db.execute(
            "UPDATE artifact_cleanup_events SET state='uncertain',updated_at=? WHERE state='intent'",
            (now,),
        )
