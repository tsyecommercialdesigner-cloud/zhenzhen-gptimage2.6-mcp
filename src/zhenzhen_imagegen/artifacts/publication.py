"""Publish already verified bytes on one volume without replacing a prior file."""

import hashlib
import os
from pathlib import Path
from uuid import UUID

from ..domain.models import Invalid


def promote(root: Path, tid: str, index: int, staged: str, digest: str, suffix: str):
    name = f"{UUID(tid)}.{index}"
    path = Path(staged)
    if (
        index not in range(6)
        or path.parent != Path("staging")
        or not path.name.startswith(name + ".")
        or path.suffix != ".partial"
        or suffix not in ("png", "jpg", "webp", "gif", "svg")
    ):
        raise Invalid("path")
    src = root / path
    target = root / "images" / f"{name}.{suffix}"
    target.parent.mkdir(exist_ok=True)
    for p in [src, src.parent, target, target.parent]:
        if p.is_symlink() or p.is_junction():
            raise Invalid("path")

    def matches(p):
        with p.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest() == digest

    if target.exists():
        if not matches(target):
            raise Invalid("artifact", (), "ARTIFACT_DIGEST_CONFLICT")
        if src.exists() and matches(src):
            src.unlink()
    else:
        if not matches(src):
            raise Invalid("artifact", (), "ARTIFACT_DIGEST_CONFLICT")
        if os.name == "nt":
            src.rename(target)
        else:
            os.link(src, target)
            src.unlink()
    return target.relative_to(root).as_posix()
