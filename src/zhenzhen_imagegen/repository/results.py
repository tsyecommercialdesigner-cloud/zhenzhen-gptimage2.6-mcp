"""Verified file facts only. Decoding, SVG safety and network access live outside SQLite."""

import hashlib
import json
import stat
from dataclasses import dataclass
from pathlib import Path

from .migration import file_hash
from .protected import Unavailable, entropy, protect
from .transactions import require, task, transition, write


def manifest(
    db,
    tid,
    kind,
    expected,
    refs,
    now,
    *,
    revision=None,
    sources=None,
    expires=None,
    finalize=None,
    mapping=None,
):
    require(kind == "layer_group" or expected <= 4)
    require(1 <= expected <= 6 and len(refs) <= expected)
    require(
        all(
            len(ref) == 64 and all(c in "0123456789abcdef" for c in ref) for ref in refs
        )
    )
    entries = [{"image_index": i, "source_ref": ref} for i, ref in enumerate(refs)]
    doc = {"version": 1, "items": entries}
    if mapping is not None:
        for entry, a in zip(entries, mapping, strict=True):
            entry.update(image_index=a.image_index, z_index=a.z_index)
        doc["positions_known"] = (
            kind != "layer_group"
            or len(entries) == expected
            or any(a.image_index != i for i, a in enumerate(mapping))
        )
    if mapping and any(a.source_type == "inline" for a in mapping):
        doc["contains_inline"] = True
    data = json.dumps(doc, sort_keys=True)
    digest = hashlib.sha256(data.encode()).hexdigest()
    cipher = None
    if sources and expires and expires > now:
        try:
            cipher = protect(sources, entropy((tid, digest)))
        except Unavailable:
            pass
    with write(db):
        if finalize:
            finalize(db, digest)
        if revision is None:
            db.execute(
                "INSERT INTO result_manifests VALUES(?,1,?,?,?,?,?,?,?,?,?,0)",
                (
                    tid,
                    kind,
                    expected,
                    len(refs),
                    data,
                    digest,
                    cipher,
                    expires,
                    now,
                    now,
                ),
            )
        else:
            require(
                db.execute(
                    """UPDATE result_manifests SET revision=revision+1,reported_count=?,manifest_json=?,manifest_digest=?,sources_encrypted=?,expires_at=?,updated_at=?
            WHERE task_id=? AND revision=? AND artifact_type=? AND expected_count=?""",
                    (
                        len(refs),
                        data,
                        digest,
                        cipher,
                        expires,
                        now,
                        tid,
                        revision,
                        kind,
                        expected,
                    ),
                ).rowcount
                == 1
            )


@dataclass(frozen=True)
class VerifiedFile:
    index: int
    path: str
    digest: str
    size: int
    mime: str
    width: int
    height: int
    metadata: str = "{}"


def verified_path(root: Path, path: str, digest: str, size: int, legacy=False):
    path_obj = Path(path)
    require(path_obj.is_absolute() == legacy and ".." not in path_obj.parts)
    full = root / path_obj
    require(
        full.is_relative_to(root / "images")
        and full.resolve().is_relative_to((root / "images").resolve())
    )
    for component in (full, *full.parents):
        if component == root:
            break
        info = component.lstat()
        require(
            not component.is_symlink()
            and not getattr(info, "st_file_attributes", 0)
            & stat.FILE_ATTRIBUTE_REPARSE_POINT
        )
    require(
        full.is_file() and full.stat().st_size == size and file_hash(full) == digest
    )
    return full.absolute()


def candidate(db, root, tid, f: VerifiedFile, kind, now):
    verified_path(root, f.path, f.digest, f.size)
    require(
        kind
        in (
            "animation_missing",
            "vector_missing",
            "format_mismatch",
            "quarantined",
            "size_confirmation",
        )
    )
    with write(db):
        db.execute(
            """INSERT INTO pending_image_artifacts VALUES(?,?,?,?,?,?,?,?,NULL,?,?,?,?,'verified_digest',?,?)""",
            (
                tid,
                f.index,
                f.path,
                f.digest,
                f.mime,
                f.size,
                f.width,
                f.height,
                f.metadata,
                kind,
                "blocked",
                kind,
                now,
                now,
            ),
        )


def publish_artifacts(
    db, root, tid, revision, files: list[VerifiedFile], now, cause=None
):
    for f in files:
        verified_path(root, f.path, f.digest, f.size)
    with write(db):
        t = task(db, tid, revision, {"materializing", "recovery_pending"})
        m = db.execute(
            "SELECT * FROM result_manifests WHERE task_id=?", (tid,)
        ).fetchone()
        require(m and m["expected_count"])
        kind = m["artifact_type"]
        for f in files:
            require(0 <= f.index < m["expected_count"] and min(f.width, f.height) > 0)
            require(
                not db.execute(
                    "SELECT 1 FROM pending_image_artifacts WHERE task_id=? AND image_index=?",
                    (tid, f.index),
                ).fetchone()
            )
            meta = json.loads(f.metadata)
            if kind == "vector_svg":
                require(f.mime == "image/svg+xml" and meta.get("safe") is True)
            elif kind == "animated_gif":
                require(f.mime == "image/gif" and meta.get("frames", 0) > 1)
            elif kind == "layer_group":
                require(
                    f.mime == "image/png"
                    and type(meta.get("z_index")) is int
                    and type(meta.get("is_background")) is bool
                )
            else:
                require(f.mime in ("image/png", "image/jpeg", "image/webp"))
            warnings = list(meta.get("warnings", []))
            if (
                t["channel"] != "chat"
                and t["width"]
                and (f.width, f.height) != (t["width"], t["height"])
            ):
                require(
                    kind != "animated_gif"
                    or json.loads(
                        json.loads(t["snapshot_json"])
                        .get("request", {})
                        .get("options_json", "{}")
                    ).get("size_policy")
                    == "accept_actual"
                )
                if "SIZE_MISMATCH" not in warnings:
                    warnings.append("SIZE_MISMATCH")
            db.execute(
                """INSERT INTO image_artifacts VALUES(?,?,?,?,'managed_relative',?,?,?,?,?,NULL,?)""",
                (
                    tid,
                    f.index,
                    kind,
                    f.path,
                    f.digest,
                    f.mime,
                    f.size,
                    f.width,
                    f.height,
                    now,
                ),
            )
            db.execute(
                "INSERT INTO image_format_metadata VALUES(?,?,?)",
                (
                    tid,
                    f.index,
                    json.dumps({**meta, "version": 1, "warnings": warnings}),
                ),
            )
        count = db.execute(
            "SELECT count(*) FROM image_artifacts WHERE task_id=?", (tid,)
        ).fetchone()[0]
        done = count == m["expected_count"] and cause is None
        if done:
            db.execute(
                "UPDATE result_manifests SET sources_encrypted=NULL WHERE task_id=?",
                (tid,),
            )
        transition(
            db,
            t,
            "succeeded" if done else "recovery_pending",
            "published" if done else "incomplete",
            now,
            completed_at=now if done else None,
            error_category=None if done else "ARTIFACT_UNAVAILABLE",
            error_phase=None if done else "artifact_download",
            error_cause=None
            if done
            else cause
            or ("LAYER_INCOMPLETE" if kind == "layer_group" else "RESULT_URL_MISSING"),
        )


def checkpoint(db, root, tid, revision, f: VerifiedFile, now):
    """Journal a validated staging file without creating a confirmation request."""
    from dataclasses import asdict
    from uuid import UUID

    path = Path(f.path)
    require(
        path.parent == Path("staging")
        and path.name.startswith(f"{UUID(tid)}.{f.index}.")
        and path.suffix == ".partial"
    )
    require(
        not (root / path).is_symlink()
        and not (root / path.parent).is_junction()
        and not (root / path.parent).is_symlink()
    )
    require(
        (root / path).stat().st_size == f.size and file_hash(root / path) == f.digest
    )
    with write(db):
        t = task(db, tid, revision, {"materializing", "recovery_pending"})
        require(
            not db.execute(
                "SELECT 1 FROM pending_image_artifacts WHERE task_id=? AND image_index=?",
                (tid, f.index),
            ).fetchone()
        )
        db.execute(
            """INSERT INTO task_events(task_id,from_status,to_status,reason_code,created_at,event_type,task_revision,details_json)
        VALUES(?,?,?,'file_verified',?,'file_verified',?,?)""",
            (
                tid,
                t["status"],
                t["status"],
                now,
                revision,
                json.dumps({"version": 1, "file": asdict(f)}),
            ),
        )


def pending_file(db, tid, index):
    row = db.execute(
        """SELECT details_json FROM task_events WHERE task_id=? AND event_type='file_verified'
    AND json_extract(details_json,'$.file.index')=? AND NOT EXISTS(SELECT 1 FROM image_artifacts WHERE task_id=? AND image_index=?)
    ORDER BY event_id DESC LIMIT 1""",
        (tid, index, tid, index),
    ).fetchone()
    if not row:
        return None
    data = json.loads(row[0])
    require(data["version"] == 1)
    return VerifiedFile(**data["file"])


def progress(db, t, out):
    from ..domain.resources import ALIASES

    tid = t["task_id"]
    m = db.execute("SELECT * FROM result_manifests WHERE task_id=?", (tid,)).fetchone()
    items = []
    for row in db.execute(
        """SELECT a.*,m.metadata_json,c.cleaned_at,EXISTS(SELECT 1 FROM artifact_cleanup_events e WHERE e.task_id=a.task_id AND e.image_index=a.image_index AND e.state IN ('intent','uncertain')) uncertain FROM image_artifacts a LEFT JOIN image_format_metadata m USING(task_id,image_index) LEFT JOIN artifact_cleanup_status c USING(task_id,image_index) WHERE a.task_id=? ORDER BY image_index""",
        (tid,),
    ):
        meta = json.loads(row["metadata_json"] or "{}")
        item = {
            k: row[k]
            for k in (
                "task_id",
                "image_index",
                "local_path",
                "sha256",
                "mime_type",
                "bytes",
                "width",
                "height",
            )
        }
        item.update(
            available=row["cleaned_at"] is None
            and not row["uncertain"]
            and t["status"] != "closed",
            cleaned=row["cleaned_at"] is not None,
        )
        for key in (
            "z_index",
            "is_background",
            "has_transparency",
            "has_alpha_channel",
            "alpha_min",
            "alpha_max",
            "fully_transparent",
            "animated",
            "frame_count",
            "durations_ms",
            "total_duration_ms",
            "loop",
            "viewBox",
        ):
            if key in meta:
                item[key] = meta[key]
        for code in meta.get("warnings", []):
            name = ALIASES.get(code, code)
            if name not in out["warnings"]:
                out["warnings"].append(name)
        out.setdefault("warning_details", []).extend(meta.get("warning_details", []))
        items.append(item)
    indices = [i["image_index"] for i in items if i["available"]]
    expected = t["expected_count"]
    missing = sorted(set(range(expected)) - set(indices)) if expected else None
    if (
        m
        and m["artifact_type"] == "layer_group"
        and len(indices) != expected
        and m["reported_count"] != expected
        and not json.loads(m["manifest_json"]).get("positions_known")
    ):
        missing = None
    actions = (
        ["get_image", "export_image", "export_images", "export_artifacts"]
        if indices
        else []
    )
    if t["status"] == "recovery_pending":
        actions.append("recover_task")
    out.update(
        images=items,
        expected_count=expected,
        reported_count=m["reported_count"] if m else None,
        available_count=len(indices),
        available_indices=indices,
        missing_count=expected - len(indices) if expected else None,
        missing_indices=missing,
        complete=missing == [] and t["status"] == "succeeded",
        artifact_actions=actions,
    )
    out["artifact_type"] = m["artifact_type"] if m else None
    out["delivery"] = {
        k: out[k]
        for k in (
            "expected_count",
            "reported_count",
            "available_count",
            "missing_count",
            "available_indices",
            "missing_indices",
            "complete",
        )
    }
    if (
        t["status"] == "recovery_pending"
        and t["error_category"] == "SIZE_MISMATCH"
        and t["operation"] in ("text_to_image", "image_to_image")
    ):
        previous = db.execute(
            "SELECT digest FROM static_size_candidates WHERE task_id=? AND accepted_at IS NULL",
            (tid,),
        ).fetchone()
        if previous:
            out["candidate_digest"] = previous[0]
    candidate_row = db.execute(
        "SELECT sha256,width,height FROM pending_image_artifacts WHERE task_id=? AND candidate_kind='size_confirmation'",
        (tid,),
    ).fetchone()
    if (
        candidate_row
        and t["status"] == "recovery_pending"
        and t["operation"] == "animated_gif"
    ):
        actions.append("accept_gif_size")
        out["size_candidate"] = dict(candidate_row)
    if t["error_category"] == "ARTIFACT_UNAVAILABLE":
        if t["status"] == "recovery_pending":
            # Publishing increments revision. Never attach an earlier recovery's error.
            last = db.execute(
                """SELECT details_json FROM task_events
                   WHERE task_id=? AND task_revision=? AND event_type='materialization_failure'
                   ORDER BY event_id DESC LIMIT 1""",
                (tid, t["revision"] - 1),
            ).fetchone()
            if last:
                failure = json.loads(last[0])
                if failure.get("cause") == t["error_cause"] and failure.get(
                    "download_diagnostic"
                ):
                    out["download_diagnostic"] = failure["download_diagnostic"]
        out.update(
            phase="materialization",
            cause=ALIASES.get(t["error_cause"], t["error_cause"]),
            generation_submitted=True,
            resubmit_allowed=False,
            retryable=False,
            next_action={"tool": "recover_task", "arguments": {"task_id": tid}}
            if t["status"] == "recovery_pending"
            else None,
        )
    return out
