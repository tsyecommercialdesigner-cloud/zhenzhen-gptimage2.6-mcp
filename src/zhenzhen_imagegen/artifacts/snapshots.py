"""Immutable local reference cache. Only keys from frozen input facts are reclaimable."""

import hashlib
import json
import os
import re
from uuid import UUID, uuid4

from ..domain.models import Invalid
from .space import Space


def path_for(root, tid, identity):
    if not re.fullmatch("[0-9a-f]{64}", identity):
        raise Invalid("references")
    folder = root / "reference-staging"
    if folder.is_symlink() or folder.is_junction():
        raise Invalid("references")
    path = folder / f"{UUID(tid)}.{identity}.snapshot"
    if (
        path.is_symlink()
        or path.is_junction()
        or (path.exists() and (not path.is_file() or path.stat().st_nlink != 1))
    ):
        raise Invalid("references")
    return path


def read(root, tid, identity):
    p = path_for(root, tid, identity)
    if not p.exists():
        return None
    with p.open("rb") as f:
        data = f.read(50000001)
    if len(data) > 50000000 or hashlib.sha256(data).hexdigest() != identity:
        raise Invalid("references", (), "REFERENCE_FILE_CHANGED")
    return data


def store(root, tid, identity, data):
    p = path_for(root, tid, identity)
    if p.exists():
        return
    if hashlib.sha256(data).hexdigest() != identity:
        raise Invalid("references")
    Space(root).check(len(data))
    p.parent.mkdir(exist_ok=True)
    tmp = p.with_suffix(f".{uuid4()}.partial")
    with tmp.open("xb") as f:
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            f.close()
            if os.name == "nt":
                tmp.rename(p)
            else:
                os.link(tmp, p)
        finally:
            f.close()
            tmp.unlink(missing_ok=True)


def reclaim(root, records):
    for t in records:
        if t["status"] not in ("succeeded", "failed", "expired", "cancelled", "closed"):
            continue
        x = json.loads(t["snapshot_json"]).get("request", {})
        for asset in [
            *x.get("references", []),
            *([x["overlay"][1]] if x.get("overlay") else []),
        ]:
            key = asset.get("identity")
            if key and asset.get("byte_size") is not None:
                p = path_for(root, t["task_id"], key)
                if p.exists() and read(root, t["task_id"], key) is not None:
                    p.unlink()
