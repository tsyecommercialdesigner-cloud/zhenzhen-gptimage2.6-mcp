"""Scoped task and prompt queries executed on the existing DB worker."""

import json
import re
from datetime import datetime

from ..domain.models import Invalid
from . import queue
from .transactions import write


def offset(args):
    token = args.get("cursor", "0")
    if not re.fullmatch("[0-9]{1,9}", token):
        raise Invalid("cursor")
    return int(token)


def tasks(db, args, now):
    filters = []
    values = []
    for field, column in (
        ("status", "status"),
        ("provider", "provider"),
        ("model", "resolved_model"),
        ("task_id", "task_id"),
        ("idempotency_key", "idempotency_key"),
    ):
        if field in args:
            filters.append(column + "=?")
            values.append(
                "aiT8starOrg"
                if field == "provider" and args[field] == "t8-star"
                else args[field]
            )
    if "batch_id" in args:
        filters.append("task_id IN (SELECT task_id FROM batch_items WHERE batch_id=?)")
        values.append(args["batch_id"])
    for key, op in (("created_from", ">="), ("created_to", "<")):
        if key in args:
            try:
                when = datetime.fromisoformat(args[key])
                if when.tzinfo is None:
                    raise ValueError
                values.append(int(when.timestamp() * 1000))
            except (ValueError, OverflowError, OSError):
                raise Invalid(key) from None
            filters.append("created_at" + op + "?")
    start = offset(args)
    limit = args.get("limit", 20)
    ids = [
        r[0]
        for r in db.execute(
            "SELECT task_id FROM tasks WHERE "
            + (" AND ".join(filters) or "1")
            + " ORDER BY created_at DESC,task_id LIMIT ? OFFSET ?",
            (*values, limit + 1, start),
        )
    ]
    results = queue.view(db, ids[:limit], None, now) if ids else []
    if args.get("include_events"):
        from .transactions import history

        for row in results:
            events, missing = history(db, row["task_id"], 100)
            if not missing:
                row["events"] = [
                    dict(e, timestamp=e["created_at"], event=e["event_type"])
                    for e in events
                ]
    return results, str(start + limit) if len(ids) > limit else None


PLACEHOLDER = re.compile(r"\{\{([A-Za-z0-9_-]+)\}\}")


def unpack(row):
    data = dict(row)
    data["variables"] = json.loads(data.pop("variables_json"))
    return data


def template(db, code):
    row = db.execute("SELECT * FROM prompt_templates WHERE code=?", (code,)).fetchone()
    if not row:
        raise Invalid("code", (), "NOT_FOUND")
    return unpack(row)


def render(db, code, variables):
    data = template(db, code)
    defaults = {v["name"]: v.get("default") for v in data["variables"]}
    if variables.keys() - defaults.keys():
        raise Invalid("variables")
    defaults.update(variables)
    if None in defaults.values():
        raise Invalid("variables")
    return PLACEHOLDER.sub(lambda m: defaults[m[1]], data["content"]), data["version"]


def templates(db, tool, args, now):
    if tool == "list_prompt_templates":
        start, limit = offset(args), args.get("limit", 20)
        q = args.get("query", "")
        rows = [
            unpack(r)
            for r in db.execute(
                "SELECT * FROM prompt_templates WHERE instr(code,?) OR instr(content,?) ORDER BY code LIMIT ? OFFSET ?",
                (q, q, limit + 1, start),
            )
        ]
        return {
            "items": rows[:limit],
            "next_cursor": str(start + limit) if len(rows) > limit else None,
        }
    code = args["code"]
    if tool == "render_prompt_template":
        prompt, version = render(db, code, args["variables"])
        return {"code": code, "version": version, "prompt": prompt}
    if tool == "save_prompt_template":
        content, variables = args["content"], args["variables"]
        if set(PLACEHOLDER.findall(content)) != {v["name"] for v in variables} or any(
            m in PLACEHOLDER.sub("", content) for m in ("{{", "}}")
        ):
            raise Invalid("variables")
        with write(db):
            version = args.get("expected_version")
            if version is None:
                count = db.execute(
                    "INSERT OR IGNORE INTO prompt_templates VALUES (?,1,?,?,?,?)",
                    (code, content, json.dumps(variables), now, now),
                ).rowcount
            else:
                count = db.execute(
                    "UPDATE prompt_templates SET version=version+1,content=?,variables_json=?,updated_at=? WHERE code=? AND version=?",
                    (content, json.dumps(variables), now, code, version),
                ).rowcount
            if not count:
                raise Invalid("expected_version", (), "STATE_CONFLICT")
    return template(db, code)


def reservations(db, space):
    return sum(
        space.outstanding(
            r,
            dict(
                db.execute(
                    "SELECT image_index,bytes FROM image_artifacts WHERE task_id=?",
                    (r["task_id"],),
                )
            ),
            scan=False,
        )
        for r in db.execute("SELECT * FROM tasks WHERE " + queue.ACTIVE)
    )


def diagnostics(path, deep=False):
    from .migration import reading, version_of

    if not path.exists():
        return {"schema": 0}
    with reading(path) as db:
        version = version_of(db)
        if (
            db.execute(
                "PRAGMA integrity_check" if deep else "PRAGMA quick_check"
            ).fetchone()[0]
            != "ok"
        ):
            raise RuntimeError("integrity")
        out = {"schema": version}
        if version == 5:
            out["queue"] = queue.load(db)
            out["recent_errors"] = dict(
                db.execute(
                    """SELECT CASE WHEN error_category IN ('SUBMISSION_UNKNOWN','ARTIFACT_UNAVAILABLE','INVALID_ARGUMENT','AUTHORIZATION_REQUIRED') THEN error_category ELSE 'other' END AS code,count(*) FROM (SELECT error_category FROM tasks ORDER BY updated_at DESC LIMIT 100) WHERE error_category IS NOT NULL GROUP BY code"""
                )
            )
            if deep:
                from .results import verified_path

                failures = checked = 0
                for row in db.execute(
                    "SELECT a.* FROM image_artifacts a LEFT JOIN artifact_cleanup_status c USING(task_id,image_index) WHERE c.cleaned_at IS NULL"
                ):
                    checked += 1
                    try:
                        verified_path(
                            path.parent,
                            row["local_path"],
                            row["sha256"],
                            row["bytes"],
                            row["path_kind"] == "legacy_absolute",
                        )
                    except (OSError, RuntimeError, ValueError):
                        failures += 1
                out.update(checked=checked, failures=failures)
        return out
