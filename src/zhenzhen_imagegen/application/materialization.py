"""Shared backend original stream, durable transfer boundary and serial inspection."""

import asyncio
import base64
import hashlib
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from ..artifacts.inspection import inspect, preview
from ..artifacts.space import Space
from ..domain.models import Invalid
from ..domain.resources import CHUNK, MIB, Limit, select
from ..repository import queue as q
from ..repository.results import VerifiedFile


class Originals:
    def __init__(self, db, root, download, space=None, quarantine_limit=128 * MIB):
        self.db, self.root, self.download = db, root, download
        self.space = space or Space(root)
        self.executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="image-validation"
        )
        self.quarantine_limit = quarantine_limit

    async def decode(self, fn, *args):
        def run():
            self.active_decoders = 1
            try:
                return fn(*args)
            finally:
                self.active_decoders = 0

        return await asyncio.get_running_loop().run_in_executor(self.executor, run)

    active_decoders = 0
    preview_limits = (1024, MIB)

    async def thumbnail(self, path, mime, renderer=None):
        return await self.decode(preview, path, mime, renderer, *self.preview_limits)

    def close(self):
        self.executor.shutdown(wait=True, cancel_futures=True)

    def directory(self, name):
        p = self.root / name
        p.mkdir(exist_ok=True)
        if p.is_symlink() or p.is_junction() or not p.is_dir():
            raise Invalid("path")
        return p

    def isolate(self, path):
        folder = self.directory("quarantine")
        if (
            sum(
                f.stat().st_size
                for f in folder.iterdir()
                if f.is_file() and not f.is_symlink()
            )
            + path.stat().st_size
            > self.quarantine_limit
        ):
            path.unlink()
            return None
        name = uuid4().hex + ".blocked"
        path.rename(folder / name)
        return name

    async def validate(self, t, i, evidence):
        path = self.directory("staging") / evidence["name"]
        name = f"{UUID(t['task_id'])}.{i}."
        if (
            path.parent != self.root / "staging"
            or not path.name.startswith(name)
            or not path.name.endswith(".partial")
            or path.is_symlink()
            or path.is_junction()
        ):
            raise Invalid("path")

        def verify():
            with path.open("rb") as f:
                return hashlib.file_digest(f, "sha256").hexdigest()

        actual = await self.decode(verify)
        try:
            if actual != evidence["sha256"]:
                raise Invalid("artifact", (), "ARTIFACT_DIGEST_CONFLICT")
            w, h, mime, meta = await self.decode(
                inspect,
                path,
                t,
                i,
                evidence["mime"],
                evidence["suffix"],
                evidence["z"],
                evidence["background"],
            )
        except Invalid as exc:
            if exc.code in (
                "SVG_UNSAFE",
                "ARTIFACT_DIGEST_CONFLICT",
                "ARTIFACT_FORMAT_UNSUPPORTED",
            ):
                key = await self.decode(self.isolate, path)
                await self.db.run(
                    q.record,
                    t,
                    "isolated",
                    int(time.time() * 1000),
                    {
                        "reason": exc.code,
                        "sha256": actual,
                        "item": i,
                        "key": key,
                        "capacity_exhausted": key is None,
                    },
                )
            elif exc.code in ("IMAGE_TRUNCATED", "IMAGE_DECODE_FAILED"):
                path.unlink(missing_ok=True)
            raise
        return VerifiedFile(
            i,
            path.relative_to(self.root).as_posix(),
            actual,
            path.stat().st_size,
            mime,
            w,
            h,
            json.dumps(meta),
        )

    async def resume(self, t, i):
        row = await self.db.fetchone(
            """SELECT details_json FROM task_events WHERE task_id=? AND event_type='received_file' AND json_extract(details_json,'$.item')=? ORDER BY event_id DESC LIMIT 1""",
            (t["task_id"], i),
        )
        if row:
            try:
                return await self.validate(t, i, json.loads(row[0]))
            except FileNotFoundError:
                pass
        return None

    async def __call__(self, t, a, deadline):
        i = a.image_index
        policy = select(t)
        maximum = policy.budget(t["expected_count"])
        if not 0 <= i < t["expected_count"]:
            raise Invalid("image_index")
        name = f"{UUID(t['task_id'])}.{i}.{uuid4()}.partial"
        path = self.directory("staging") / name
        sha = hashlib.sha256()
        size = 0
        headers = {}
        suffix = None
        with path.open("xb") as fp:

            def put(data):
                nonlocal size
                policy.budget(t["expected_count"], size + len(data))
                self.space.check(len(data))
                if fp.write(data) != len(data):
                    raise OSError
                sha.update(data)
                size += len(data)

            async def write(data):
                for pos in range(0, len(data), CHUNK):
                    await asyncio.to_thread(put, data[pos : pos + CHUNK])

            try:
                if a.source_type == "inline":
                    if len(a.source) > min(64 * MIB, 4 * ((maximum + 2) // 3)):
                        raise Limit("ARTIFACT_TOO_LARGE")
                    for offset in range(0, len(a.source), CHUNK):
                        await write(
                            base64.b64decode(
                                a.source[offset : offset + CHUNK], validate=True
                            )
                        )
                else:
                    ext = Path(urlsplit(a.source).path).suffix.lower()
                    suffix = (
                        ext
                        if ext in (".jpg", ".jpeg", ".png", ".webp", ".svg", ".gif")
                        else None
                    )
                    await self.download.fetch(
                        a.source, deadline, write, maximum, headers=headers
                    )
                fp.flush()
                await asyncio.to_thread(os.fsync, fp.fileno())
            except (ValueError, OSError) as exc:
                fp.close()
                path.unlink(missing_ok=True)
                if isinstance(exc, Invalid):
                    raise
                if isinstance(exc, OSError):
                    if exc.errno == 28:
                        raise Limit("INSUFFICIENT_DISK_SPACE") from None
                    raise
                raise Invalid("artifact", (), "IMAGE_DECODE_FAILED") from None
            except BaseException:
                fp.close()
                path.unlink(missing_ok=True)
                raise
        info = {
            "item": i,
            "name": name,
            "sha256": sha.hexdigest(),
            "mime": headers.get("mime")
            if headers.get("mime")
            in (
                None,
                "image/png",
                "image/jpeg",
                "image/webp",
                "image/gif",
                "image/svg+xml",
            )
            else "other",
            "suffix": suffix,
            "z": a.z_index,
            "background": a.is_background,
        }
        await self.db.run(q.record, t, "received_file", int(time.time() * 1000), info)
        return await self.validate(t, i, info)
