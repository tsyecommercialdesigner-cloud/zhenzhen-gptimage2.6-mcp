"""Artifact operations shared by sessions. Only the trusted confirmation port decides."""

import asyncio
import time
from collections.abc import Callable

from ..artifacts import inspection, local
from ..domain.models import Invalid
from ..repository import catalogue as cat
from ..repository import queue as q
from ..repository import transactions as tx
from ..repository.protected import UploadLocks

HINTS = {
    "EXTENSION_MISMATCH": "使用原件格式对应的扩展名。",
    "DESTINATION_CONFLICT": "选择其他文件名，保留已存在的文件。",
    "INSUFFICIENT_DISK_SPACE": "释放目标磁盘空间后继续导出。",
    "ARTIFACT_UNAVAILABLE": "查看原任务及取件动作，不重新生成。",
    "EXPORT_PERMISSION_DENIED": "请选择有写入权限的本机目录。",
}


class Library:
    def __init__(
        self, originals, confirmation: Callable, now=lambda: int(time.time() * 1000)
    ):
        self.originals = originals
        self.root, self.db = originals.root, originals.db
        self.confirmation, self.now = confirmation, now
        self.locks = UploadLocks()

    async def approve(self, t, action, details):
        record = await self.db.run(cat.plan, t, action, details, self.now())
        approved = await self.confirmation(action, record.plan_id, details)

        def decide(db):
            tx.decide(db, record.plan_id, self.now(), approved=approved is True)

        await self.db.run(decide)
        if approved is not True:
            raise Invalid("authorization", (), "AUTHORIZATION_REQUIRED")
        return record

    async def get_image(
        self, task_id, image_index=None, include_preview=True, renderer=None
    ):
        _, out = await self.db.run(cat.entries, task_id)
        images = [
            a
            for a in out["images"]
            if a["available"]
            and (image_index is None or a["image_index"] == image_index)
        ]
        for item in images:
            i = item["image_index"]
            async with self.locks.serial((task_id, i)):
                try:
                    path = await asyncio.to_thread(local.verify, self.root, item)
                except (OSError, ValueError):
                    continue
                block = None
                warnings = []
                if include_preview:
                    try:
                        block = await self.originals.thumbnail(
                            path, item["mime_type"], renderer
                        )
                    except (OSError, ValueError, RuntimeError):
                        pass
                    if not block:
                        warnings.append("PREVIEW_UNAVAILABLE")
                item.update(
                    local_path=str(path),
                    preview_available=bool(block),
                    preview_mime_type=block[0] if block else None,
                )
                if block and item["mime_type"] == "image/gif":
                    item["preview_note"] = "仅展示首帧，请打开 GIF 原件查看动画。"
                return {**out, **item, "warnings": [*out["warnings"], *warnings]}, block
        raise Invalid("image_index", (), "ARTIFACT_UNAVAILABLE")

    async def export_image(self, task_id, destination, image_index=0):
        p = local.local(destination, self.root)
        result = await self.export_artifacts(
            [{"task_id": task_id, "image_index": image_index, "filename": p.name}],
            p.parent,
        )
        item = result["items"][0]
        if "error" in item:
            raise Invalid("destination", (), item["error"])
        return item

    async def export_images(self, task_id, destination_dir, filename_prefix=None):
        prefix = local.filename(task_id if filename_prefix is None else filename_prefix)
        _, out = await self.db.run(cat.entries, task_id)
        if not out["available_indices"]:
            raise Invalid("task_id", (), "ARTIFACT_UNAVAILABLE")
        items = [
            {
                "task_id": task_id,
                "image_index": a["image_index"],
                "filename": f"{prefix}_{a['image_index']:02d}."
                + inspection.EXT[a["mime_type"]],
            }
            for a in out["images"]
            if a["available"]
        ]
        result = await self.export_artifacts(items, destination_dir)
        result.update(
            {
                k: out[k]
                for k in (
                    "available_indices",
                    "expected_count",
                    "missing_count",
                    "missing_indices",
                )
            }
        )
        if not out["complete"]:
            result.update(complete=False, warnings=["ARTIFACT_INCOMPLETE"])
            if result["status"] == "succeeded":
                result["status"] = "partial_success"
        return result

    async def export_artifacts(self, items, destination_dir):
        folder = local.local(destination_dir, self.root, True)
        if not isinstance(items, list) or not 1 <= len(items) <= 120:
            raise Invalid("items")
        targets = set()
        jobs = []
        cache = {}
        for pos, item in enumerate(items):
            if not isinstance(item, dict) or set(item) != {
                "task_id",
                "image_index",
                "filename",
            }:
                raise Invalid("items")
            tid, i, name = (
                item["task_id"],
                item["image_index"],
                local.filename(item["filename"]),
            )
            if (
                not isinstance(tid, str)
                or not tid
                or type(i) != int
                or i not in range(6)
            ):
                raise Invalid("items")
            if tid not in cache:
                try:
                    cache[tid] = await self.db.run(cat.entries, tid)
                except Invalid:
                    cache[tid] = (None, {"images": []})
            t, out = cache[tid]
            row = next(
                (a for a in out["images"] if a["image_index"] == i and a["available"]),
                None,
            )
            path = folder / name
            issue = None
            if row:
                try:
                    path = local.destination(folder, name, row["mime_type"])
                except Invalid as exc:
                    issue = exc.code
            else:
                issue = "ARTIFACT_UNAVAILABLE"
            key = str(path).casefold()
            if key in targets:
                raise Invalid("filename", (), "DUPLICATE_DESTINATION")
            targets.add(key)
            jobs.append(
                (
                    {"input_index": pos, "task_id": tid, "image_index": i},
                    t,
                    row,
                    path,
                    issue,
                )
            )
        stopped = False
        receipts = []
        for receipt, t, row, path, issue in jobs:
            try:
                if stopped or issue:
                    raise Invalid(
                        "artifact", (), "INSUFFICIENT_DISK_SPACE" if stopped else issue
                    )
                async with (
                    self.locks.serial((receipt["task_id"], receipt["image_index"])),
                    self.locks.serial(str(path).casefold()),
                ):
                    _, fresh = await self.db.run(cat.entries, receipt["task_id"])
                    if row not in fresh["images"]:
                        raise Invalid("artifact", (), "ARTIFACT_UNAVAILABLE")
                    receipt.update(
                        await asyncio.to_thread(local.copy, self.root, row, path)
                    )
                    for k in ("z_index", "is_background", "has_transparency"):
                        if k in row:
                            receipt[k] = row[k]
                    await self.db.run(
                        q.record,
                        t,
                        "export_image",
                        self.now(),
                        {"item": row["image_index"], "status": receipt["status"]},
                    )
            except Invalid as exc:
                receipt.update(
                    status="not_executed" if stopped else "failed",
                    error=exc.code,
                    file_verified=False,
                    host_access_verified=None,
                    next_action=HINTS.get(
                        exc.code, "核对本机目录及原件后重试未完成项。"
                    ),
                )
                stopped = stopped or exc.code == "INSUFFICIENT_DISK_SPACE"
            receipts.append(receipt)
        counts = {
            name: sum(r["status"] == name for r in receipts)
            for name in ("exported", "already_exists", "failed", "not_executed")
        }
        good = counts["exported"] + counts["already_exists"]
        complete = good == len(items)
        return {
            "status": "succeeded"
            if complete
            else "partial_success"
            if good
            else "failed",
            "complete": complete,
            "destination_dir": str(folder),
            "requested_count": len(items),
            "exported_count": counts["exported"],
            "reused_count": counts["already_exists"],
            "failed_count": counts["failed"],
            "not_executed_count": counts["not_executed"],
            "items": receipts,
        }

    async def candidate(self, t, row):
        path = await asyncio.to_thread(local.verify, self.root, row)
        import json

        meta = json.loads(row["metadata_json"])
        w, h, mime, _ = await self.originals.decode(
            inspection.inspect,
            path,
            {**t, "expected_count": t["expected_count"] or 1},
            row["image_index"],
            None,
            None,
            meta.get("z_index"),
            meta.get("is_background"),
        )
        if (mime, w, h) != (row["mime_type"], row["width"], row["height"]):
            raise Invalid("artifact", (), "ARTIFACT_UNAVAILABLE")
        return {
            k: row[k]
            for k in (
                "task_id",
                "image_index",
                "sha256",
                "bytes",
                "mime_type",
                "width",
                "height",
                "evidence_level",
            )
        }

    async def inspect_closed_artifact(self, task_id, image_index=0):
        return await self.candidate(
            *await self.db.run(cat.closed, task_id, image_index)
        )

    async def export_closed_artifact(self, task_id, sha256, destination, image_index=0):
        async with self.locks.serial((task_id, image_index)):
            t, row = await self.db.run(cat.closed, task_id, image_index)
            details = await self.candidate(t, row)
            if sha256 != row["sha256"]:
                raise Invalid("sha256", (), "STATE_CONFLICT")
            p = local.local(destination, self.root)
            target = local.destination(p.parent, p.name, row["mime_type"])
            record = await self.approve(
                t, "export_closed_artifact", {**details, "destination": str(target)}
            )
            async with self.locks.serial(str(target).casefold()):
                if (t, row) != await self.db.run(cat.closed, task_id, image_index):
                    raise Invalid("task_id", (), "STATE_CONFLICT")
                await self.db.run(cat.consume, record, self.now())
                result = await asyncio.to_thread(local.copy, self.root, row, target)
                await self.db.run(
                    q.record,
                    t,
                    "export_closed_artifact",
                    self.now(),
                    {"plan_id": record.plan_id, "item": image_index},
                )
                return result

    async def accept_gif_size(self, task_id, sha256, width, height):
        async with self.locks.serial((task_id, 0)):
            t = await self.db.run(q.read, task_id)
            row = await self.db.fetchone(
                "SELECT * FROM pending_image_artifacts WHERE task_id=? AND image_index=0 AND candidate_kind='size_confirmation'",
                (task_id,),
            )
            if (
                not row
                or t["status"] != "recovery_pending"
                or t["operation"] != "animated_gif"
                or (row["sha256"], row["width"], row["height"])
                != (sha256, width, height)
            ):
                raise Invalid("task_id", (), "STATE_CONFLICT")
            record = await self.approve(
                t, "accept_gif_size", await self.candidate(t, row)
            )
            await self.db.run(cat.accept_size, self.root, t, row, record, self.now())

    async def accept_static_size(self, task_id, candidate_digest):
        async with self.locks.serial((task_id, 0)):
            t, rows = await self.db.run(
                cat.static_candidates, task_id, candidate_digest
            )
            if not rows:
                return
            details = [
                await self.candidate({**t, "expected_count": len(rows)}, r)
                for r in rows
            ]
            record = await self.approve(
                t,
                "accept_static_size",
                {"candidate_digest": candidate_digest, "images": details},
            )
            await self.db.run(
                cat.register_static,
                self.root,
                t,
                rows,
                candidate_digest,
                record,
                self.now(),
            )
