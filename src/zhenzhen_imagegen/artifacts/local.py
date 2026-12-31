"""No network resolution or implicit workspace mapping for local paths."""

import errno
import hashlib
import os
import re
import shutil
import stat
from io import BytesIO
from pathlib import Path, PureWindowsPath

from PIL import Image

from ..domain.models import Invalid, VerifiedAsset
from ..domain.resources import reference_size
from .export import export_original, open_managed_image, open_regular
from .export_paths import _check_component
from .inspection import EXT, MIME


def filename(value):
    if (
        not isinstance(value, str)
        or not value
        or value.rstrip(" .") != value
        or re.search(r'[\x00-\x1f<>:"/\\|?*]', value)
        or PureWindowsPath(value).is_reserved()
        or len(value) > 255
    ):
        raise Invalid("filename", (), "INVALID_FILENAME")
    return value


def local(path, root, directory=False):
    raw = str(path)
    p = Path(path)
    if (
        raw.startswith(("//", "\\\\"))
        or ".." in p.parts
        or ".." in PureWindowsPath(raw).parts
    ):
        raise Invalid("destination", (), "EXPORT_PATH_UNSAFE")
    if not p.is_absolute() or (os.name == "nt" and not p.drive):
        raise Invalid("destination", (), "HOST_PATH_UNMAPPED")
    forbidden = [
        root.absolute(),
        Path.home() / ".ssh",
        Path.home() / ".aws",
        Path.home() / ".gnupg",
    ]
    if os.name == "nt":
        forbidden.append(Path(os.environ.get("SystemRoot", r"C:\Windows")))
    if any(p.is_relative_to(x) for x in forbidden) or any(
        piece.lower() in (".git", ".env", ".codex", ".claude", ".dsh")
        for piece in p.parts
    ):
        raise Invalid("destination", (), "EXPORT_PATH_UNSAFE")
    for name in p.parts[1:]:
        filename(name)
    try:
        for parent in reversed(p.parents):
            _check_component(parent)
        if directory:
            _check_component(p)
        elif (
            p.is_symlink()
            or p.is_junction()
            or (p.exists() and (not p.is_file() or p.stat().st_nlink != 1))
        ):
            raise ValueError
    except (OSError, ValueError):
        raise Invalid("destination", (), "EXPORT_PATH_UNSAFE") from None
    return p


def destination(folder, name, mime):
    p = folder / filename(name)
    ext = "." + EXT[mime]
    if not p.suffix:
        return p.with_suffix(ext)
    if p.suffix.lower() != ext and not (ext == ".jpg" and p.suffix.lower() == ".jpeg"):
        raise Invalid("filename", (), "EXTENSION_MISMATCH")
    return p


def matches(stream, row):
    return (
        os.fstat(stream.fileno()).st_size == row["bytes"]
        and hashlib.file_digest(stream, "sha256").hexdigest() == row["sha256"]
    )


def verify(root, row):
    p = root / row["local_path"]
    if (
        p.parent != root / "images"
        or p.is_symlink()
        or p.is_junction()
        or p.stat().st_nlink != 1
    ):
        raise Invalid("artifact", (), "ARTIFACT_UNAVAILABLE")
    with open_managed_image(root, p) as stream:
        if not matches(stream, row):
            raise Invalid("artifact", (), "ARTIFACT_UNAVAILABLE")
    return p


def copy(root, row, target):
    try:
        local(target, root)
        try:
            src = verify(root, row)
        except (FileNotFoundError, ValueError):
            raise Invalid("artifact", (), "ARTIFACT_UNAVAILABLE") from None
        try:
            if not target.exists():
                parent = target.parent
                while not parent.exists() and parent != parent.parent:
                    parent = parent.parent
                if shutil.disk_usage(parent).free < row["bytes"]:
                    raise Invalid("destination", (), "INSUFFICIENT_DISK_SPACE")
            export_original(
                dict(row, local_path=str(src)), None, target, managed_data_dir=root
            )
            reused = False
        except FileExistsError:
            reused = True
        local(target, root)
        with open_regular(target) as stream:
            if not matches(stream, row):
                raise Invalid(
                    "destination",
                    (),
                    "DESTINATION_CONFLICT" if reused else "EXPORT_VERIFY_FAILED",
                )
    except Invalid:
        raise
    except PermissionError:
        raise Invalid("destination", (), "EXPORT_PERMISSION_DENIED") from None
    except ValueError:
        raise Invalid("destination", (), "EXPORT_VERIFY_FAILED") from None
    except OSError as exc:
        raise Invalid(
            "destination",
            (),
            "INSUFFICIENT_DISK_SPACE"
            if exc.errno == errno.ENOSPC
            else "EXPORT_INTERRUPTED",
        ) from None
    result = {
        k: row[k] for k in ("task_id", "image_index", "bytes", "sha256", "mime_type")
    }
    result.update(
        status="already_exists" if reused else "exported",
        local_path=str(target),
        content_identical=True,
        reused=reused,
        file_verified=True,
        host_access_verified=None,
    )
    return result


class References:
    def __init__(self, root):
        self.root = root
        self.paths = {}

    def resolve(self, ref):
        path = local(ref["local_path"], self.root)
        with open_regular(path) as fp:
            info = os.fstat(fp.fileno())
            if not stat.S_ISREG(info.st_mode):
                raise Invalid("references")
            reference_size("", "", info.st_size, 0, 0, 0)
            payload = fp.read(50000001)
        try:
            with Image.open(BytesIO(payload), formats=("PNG", "JPEG", "WEBP")) as im:
                w, h = im.size
                reference_size("", "", len(payload), 0, w, h)
                mime = MIME[im.format or ""]
                if (
                    getattr(im, "is_animated", False)
                    or path.suffix.lower().replace(".jpeg", ".jpg") != "." + EXT[mime]
                ):
                    raise Invalid("references")
                im.verify()
            with Image.open(BytesIO(payload)) as decoded:
                decoded.load()
        except (OSError, Image.DecompressionBombError, SyntaxError):
            raise Invalid("references") from None
        digest = hashlib.sha256(payload).hexdigest()
        self.paths[digest] = path
        return VerifiedAsset(digest, mime, w, h, len(payload))

    async def read(self, asset):
        import asyncio

        def load():
            if asset.identity not in self.paths:
                raise Invalid("references", (), "REFERENCE_FILE_CHANGED")
            with open_regular(local(self.paths[asset.identity], self.root)) as f:
                b = f.read(50000001)
            if hashlib.sha256(b).hexdigest() != asset.identity:
                raise Invalid("references", (), "REFERENCE_FILE_CHANGED")
            return b

        return await asyncio.to_thread(load)
