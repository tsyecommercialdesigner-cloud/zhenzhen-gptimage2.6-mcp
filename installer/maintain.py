"""Windows maintenance. Runs from fresh verified media, never from the live app."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tomllib
from contextlib import ExitStack, closing
from pathlib import Path
from uuid import uuid4

from zhenzhen_imagegen.repository import migration as sql
from zhenzhen_imagegen.runtime.ownership import InstanceLock
from zhenzhen_imagegen.runtime.private_runtime import _windows_create, _windows_verify
from zhenzhen_imagegen.runtime.startup_lock import StartupLock

PRODUCT = "zhenzhen-imagegen-mcp"
LEGACY = "0.1.9"
MEDIA = Path(__file__).resolve().parent
PROBE = """
import asyncio,sys
from importlib.metadata import version
import win32api, httpx, PIL.Image
from fastmcp import Client
from zhenzhen_imagegen.mcp_api.server import create
async def probe():
    name='zhenzhen-imagegen-mcp'
    async with Client(create(None)) as c:
        info=c.initialize_result.serverInfo
        if info.name!=name or info.version!=version(name) or info.version!=sys.argv[1]:
            raise ValueError('identity')
        if not {'list_providers','get_task','export_image'} <= {t.name for t in await c.list_tools()}:
            raise ValueError('tools')
asyncio.run(probe())
"""


def require(ok, code):
    if not ok:
        raise RuntimeError(code)


def safe(path):
    for part in (path, *path.parents):
        require(not part.is_symlink() and not part.is_junction(), "LINK")
    if path.is_file():
        require(path.stat().st_nlink == 1, "HARDLINK")
    return path


def raise_error(exc):
    raise exc


def inventory(folder):
    result = {}
    safe(folder)
    for base, dirs, files in folder.walk(on_error=raise_error):
        for name in dirs + files:
            f = base / name
            require(not f.is_symlink() and not f.is_junction(), "LINK")
            if name in files:
                result[f.relative_to(folder).as_posix()] = sql.file_hash(f)
    return result


def probe(app, version):
    subprocess.run(
        [app / "python.exe", "-I", "-B", "-c", PROBE, version],
        cwd=app,
        timeout=90,
        check=True,
        stdout=subprocess.DEVNULL,
    )


def legacy(root):
    hashes = json.loads((MEDIA / "legacy.json").read_text("utf8"))
    for name, expected in hashes.items():
        content = safe(root / name).read_bytes().replace(b"\r\n", b"\n")
        require(hashlib.sha256(content).hexdigest() == expected, "SOURCE_MISMATCH")
    project = tomllib.loads(safe(root / "pyproject.toml").read_text("utf8"))["project"]
    require(
        (project["name"], project["version"]) == ("zhenzhen-gptimage2-6-mcp", LEGACY),
        "SOURCE",
    )
    files = [
        "pyproject.toml",
        "uv.lock",
        ".venv/Scripts/python.exe",
        ".venv/Scripts/zhenzhen-gptimage.exe",
        ".venv/Lib/site-packages/zhenzhen_gptimage2_6_mcp-0.1.9.dist-info/METADATA",
    ]
    require(
        "Version: 0.1.9\n" in safe(root / files[-1]).read_text("utf8"), "LEGACY_VERSION"
    )
    return {
        **{name: sql.file_hash(safe(root / name)) for name in files},
        "source": {
            k: v
            for k, v in inventory(safe(root / "src")).items()
            if "__pycache__" not in k
        },
    }


def journal(path, record, stage):
    record["stage"] = stage
    tmp = path.with_name(uuid4().hex + ".tmp")
    with tmp.open("x", encoding="utf8") as f:
        json.dump(record, f, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)


def restore(db, meta, record, state):
    saved = record["backup"]
    require(saved and Path(saved).name == saved, "BACKUP")
    staged = sql.stage_rollback_locked(
        db,
        safe(db.parent / "backups" / saved),
        record["manifest"],
        meta / uuid4().hex,
        confirmed=True,
    )
    journal(state, record, "restoring")
    # SQLite backup commits atomically and handles WAL without deleting sidecars.
    with sql.reading(staged) as src, closing(sql.connect(db)) as dest:
        src.backup(dest)
        sql.verify(dest, 4)
        require(sql.capture(src) == sql.capture(dest), "RESTORE_DATA")


def maintain(action, root, exe, media=MEDIA):
    require(
        action in {"install", "upgrade", "repair", "rollback", "uninstall", "verify"},
        "ACTION",
    )
    require(not str(root).startswith(("//", chr(92) * 2)), "LOCAL_ONLY")
    require(
        root.is_absolute() and root.parent != root and root.resolve() == root, "ROOT"
    )
    safe(root)
    require(
        not root.is_relative_to(media) and not media.is_relative_to(root), "OVERLAP"
    )
    meta = safe(root / ".imagegen-maintenance")
    app = safe(root / "imagegen-app")
    data = safe(root / "runtime-data/shared")
    db = safe(data / "state.sqlite3")
    state = safe(meta / "state.json")
    version = (media / "release.txt").read_text("ascii").strip()
    manager = safe(meta / "ImageGen-Maintenance.exe")
    digest = sql.file_hash(exe)
    source = None
    if action in ("install", "upgrade"):
        require(not app.exists() and not meta.exists(), "EXISTS")
        if action == "install":
            require(not root.exists() or not any(root.iterdir()), "NOT_EMPTY")
        else:
            source = legacy(root)
            require(db.is_file(), "DATABASE")
    else:
        require(state.is_file() and data.is_dir(), "NO_INSTANCE")
        if os.name == "nt":
            _windows_verify(meta)
    for f in [
        db,
        Path(str(db) + "-wal"),
        Path(str(db) + "-shm"),
        data / "server.lock",
        data / "startup.lock",
        data / "backups",
        root / ".env",
        root / "config.toml",
    ]:
        safe(f)
    with ExitStack() as locks:
        for lock in (StartupLock(data), InstanceLock(data)):
            lock.acquire()
            locks.callback(lock.release)
        if action in ("install", "upgrade"):
            if source:
                require(sql.preflight(db)["version"] == 4, "DATABASE")
            if os.name == "nt":
                _windows_create(meta)
                _windows_verify(meta)
            else:
                meta.mkdir(mode=0o700)
            record = {
                "product": PRODUCT,
                "instance": str(root),
                "version": version,
                "id": uuid4().hex,
                "source": source,
                "backup": None,
                "media": digest,
            }
            journal(state, record, "prepared")
        else:
            record = json.loads(state.read_text("utf8"))
            require(
                (
                    record["product"],
                    record["instance"],
                    record["version"],
                    record["media"],
                )
                == (PRODUCT, str(root), version, digest),
                "IDENTITY",
            )
        source = record["source"]
        require(
            record["stage"] not in {"ready", "removed", "restoring"} or db.is_file(),
            "DATABASE_LOST",
        )
        require(
            not (source or record.get("requires_db")) or db.is_file(), "DATABASE_LOST"
        )
        if source and record["stage"] == "prepared":
            require(legacy(root) == source, "SOURCE_CHANGED")
        if record["stage"] in {"ready", "removed"}:
            require(sql.preflight(db)["version"] == 5, "DATABASE_CHANGED")
        if action == "rollback":
            require(
                record["backup"] and Path(record["backup"]).name == record["backup"],
                "BACKUP",
            )
            require(source and legacy(root) == source, "SOURCE_CHANGED")
            require(record["stage"] in {"ready", "restoring", "removed"}, "STATE")
            require(record["backup"] not in (".", ".."), "BACKUP")
            saved = safe(data / "backups" / record["backup"])
            for part in ("manifest.json", "state.sqlite3"):
                safe(saved / part)
            if sql.preflight(db)["version"] == 5:
                restore(db, meta, record, state)
            else:
                require(
                    record["stage"] == "restoring"
                    and sql.preflight(db)["version"] == 4,
                    "STATE",
                )
                saved = safe(data / "backups" / record["backup"])
                require(
                    sql.file_hash(saved / "manifest.json") == record["manifest"],
                    "MANIFEST",
                )
                sql.inspect_backup(saved)
                with (
                    sql.reading(db) as live,
                    sql.reading(saved / "state.sqlite3") as original,
                ):
                    require(sql.capture(live) == sql.capture(original), "RESTORE_DATA")
            if app.exists():
                app.rename(meta / uuid4().hex)
            journal(state, record, "rolled_back")
            return
        if action == "uninstall":
            require(record["stage"] in {"ready", "removing"}, "STATE")
            if app.exists():
                require(
                    {k: v for k, v in inventory(app).items() if not k.endswith(".pyc")}
                    == inventory(media),
                    "MODIFIED",
                )
            journal(state, record, "removing")
            if app.exists():
                app.rename(meta / uuid4().hex)
            journal(state, record, "removed")
            return
        require(
            record["stage"]
            in {"prepared", "switching", "migrating", "ready", "removed"},
            "STATE",
        )
        require(action != "verify" or record["stage"] == "ready", "INTERRUPTED")
        if action != "verify":
            if not manager.exists() or sql.file_hash(manager) != digest:
                temp = meta / uuid4().hex
                shutil.copyfile(exe, temp)
                require(sql.file_hash(temp) == digest, "COPY")
                temp.replace(manager)
            stage = meta / uuid4().hex
            shutil.copytree(media, stage)
            require(inventory(stage) == inventory(media), "STAGING")
            probe(stage, version)
            if source and sql.preflight(db)["version"] == 4:
                require(legacy(root) == source, "SOURCE")
                with closing(sql.connect(db)) as live:
                    saved = sql.backup(live, data)
                record.update(
                    backup=saved.name, manifest=sql.file_hash(saved / "manifest.json")
                )
            if db.is_file() and sql.preflight(db)["version"] == 5:
                record["requires_db"] = True
            journal(state, record, "switching")
            if app.exists():
                app.rename(meta / uuid4().hex)
            stage.rename(app)
            journal(state, record, "migrating")
            sql.upgrade_locked(db)
        require(
            sql.file_hash(manager) == digest
            and {k: v for k, v in inventory(app).items() if not k.endswith(".pyc")}
            == inventory(media),
            "APP",
        )
        probe(app, version)
        with sql.reading(db) as conn:
            sql.verify(conn, 5)
        if action != "verify":
            record["requires_db"] = True
            journal(state, record, "ready")


if __name__ == "__main__":
    _, action, folder, executable, nonce = sys.argv
    maintain(action, Path(folder), Path(executable))
    print("OK", nonce, action)
