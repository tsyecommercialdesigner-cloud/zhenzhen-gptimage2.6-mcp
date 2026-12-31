"""Offline inspection, consistent backups and one transaction per schema revision."""

import hashlib
import json
import shutil
import sqlite3
import time
from collections.abc import Callable
from contextlib import closing, contextmanager
from functools import lru_cache
from pathlib import Path
from uuid import uuid4

VERSION = 5
Hook = Callable[[str], None]


def noop(stage: str) -> None:
    pass


def script(version: int) -> str:
    folder = Path(__file__).parent
    return (folder / f"schema_v{version}.sql").read_text("utf8")


def checksum(version: int) -> str:
    return hashlib.sha256(script(version).encode()).hexdigest()


def connect(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(path, timeout=5, isolation_level=None)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA busy_timeout=5000")
        if db.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
            raise RuntimeError("WAL required")
        db.execute("PRAGMA synchronous=FULL")
        return db
    except BaseException:
        db.close()
        raise


@contextmanager
def reading(path: Path):
    with closing(
        sqlite3.connect(
            path.resolve().as_uri() + "?mode=ro", uri=True, isolation_level=None
        )
    ) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        yield db


def version_of(db):
    return db.execute("PRAGMA user_version").fetchone()[0]


def shape(db):
    return {
        row[0]: row[1]
        for row in db.execute(
            "SELECT name,sql FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%'"
        )
    }


def tables(db):
    return [
        row[0]
        for row in db.execute(
            "SELECT name FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
    ]


def execute_script(db, version):
    pending = ""
    for line in script(version).splitlines(keepends=True):
        pending += line
        if sqlite3.complete_statement(pending):
            db.execute(pending)
            pending = ""
    if pending.strip():
        raise RuntimeError("Incomplete schema migration")


@lru_cache(maxsize=6)
def expected(version: int):
    with closing(sqlite3.connect(":memory:")) as ref:
        ref.execute("PRAGMA legacy_alter_table=ON")
        for step in range(1, version + 1):
            execute_script(ref, step)
        return shape(ref)


def verify(db, version):
    if not 0 <= version <= VERSION:
        raise RuntimeError("Unsupported database version. Use a compatible release.")
    if version_of(db) != version or shape(db) != expected(version):
        raise RuntimeError("Unexpected schema. Preserve database and check release.")
    if (
        db.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
        or db.execute("PRAGMA foreign_key_check").fetchone()
    ):
        raise RuntimeError("Database integrity failure. Restore a verified backup.")
    if version:
        records = dict(db.execute("SELECT version,checksum FROM schema_migrations"))
        if records != {i: checksum(i) for i in range(1, version + 1)}:
            raise RuntimeError("Schema checksum mismatch. Check the installation.")


def fingerprint(db, table, columns, *, legacy=False):
    """Hash all original fields in stable order, mapping only renamed columns."""
    fields = []
    for col in columns:
        if legacy and table == "tasks" and col == "family":
            fields.append("model_family")
        elif table == "remote_tasks" and col == "provider":
            fields.append(
                "CASE provider WHEN 't8-star' THEN 'aiT8starOrg' ELSE provider END"
            )
        else:
            fields.append('"' + col + '"')
    sql = f'SELECT {",".join(fields)} FROM "{table}" ORDER BY ' + ",".join(
        str(i + 1) for i in range(len(fields))
    )
    h = hashlib.sha256()
    for row in db.execute(sql):
        h.update(repr(tuple(row)).encode() + b"\n")
    return h.hexdigest()


def capture(db):
    baseline = {}
    for name in tables(db):
        if name == "schema_migrations":
            continue
        cols = [r[1] for r in db.execute(f'PRAGMA table_info("{name}")')]
        baseline[name] = (cols, fingerprint(db, name, cols))
    return baseline


def migrate_step(db, step: int, hook: Hook = noop):
    """Caller owns server.lock. Never invoke external operations in the transaction."""
    if db.in_transaction or step != version_of(db) + 1:
        raise RuntimeError("Migration order")
    verify(db, step - 1)
    before = capture(db)
    try:
        db.execute("PRAGMA foreign_keys=OFF")
        db.execute("PRAGMA legacy_alter_table=ON")
        db.execute("BEGIN IMMEDIATE")
        hook(f"begin:{step}")
        execute_script(db, step)
        hook(f"copy:{step}")
        for name, (cols, digest) in before.items():
            if fingerprint(db, name, cols, legacy=step == 5) != digest:
                raise RuntimeError("Migration changed " + name)
        if (
            step == 5
            and db.execute(
                "SELECT count(*) FROM task_costs WHERE actual_amount IS NULL AND settlement_status='unknown'"
            ).fetchone()[0]
            != db.execute("SELECT count(*) FROM tasks").fetchone()[0]
        ):
            raise RuntimeError("Legacy cost evidence mismatch")
        db.execute(
            "INSERT INTO schema_migrations VALUES(?,?,?)",
            (step, time.time_ns() // 1000000, checksum(step)),
        )
        db.execute(f"PRAGMA user_version={step}")
        verify(db, step)
        hook(f"verified:{step}")
        db.commit()
    finally:
        if db.in_transaction:
            db.rollback()
        db.execute("PRAGMA legacy_alter_table=OFF")
        db.execute("PRAGMA foreign_keys=ON")
        if not db.execute("PRAGMA foreign_keys").fetchone()[0]:
            raise RuntimeError("Foreign keys unavailable")
    hook(f"committed:{step}")
    verify(db, step)


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def facts(db):
    return {
        "counts": {
            t: db.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0]
            for t in tables(db)
        },
        "artifact_digest": fingerprint(
            db,
            "image_artifacts",
            ["task_id", "image_index", "sha256", "bytes", "local_path"],
        ),
    }


def original_inventory(root: Path):
    folder = root / "images"
    if folder.is_symlink() or folder.is_junction():
        raise RuntimeError("Unsafe image directory")
    result = hashlib.sha256()
    if folder.exists():
        for f in sorted(folder.iterdir()):
            if f.is_symlink() or f.is_junction() or not f.is_file():
                raise RuntimeError("Unexpected image entry")
            result.update(json.dumps([f.name, file_hash(f)]).encode())
    return result.hexdigest()


def inspect_backup(directory: Path):
    path = directory / "state.sqlite3"
    manifest = json.loads((directory / "manifest.json").read_text("utf8"))
    if (
        path.stat().st_size != manifest["bytes"]
        or file_hash(path) != manifest["sha256"]
    ):
        raise RuntimeError("Backup digest mismatch")
    with reading(path) as copy:
        verify(copy, manifest["source"])
        if any(manifest[k] != v for k, v in facts(copy).items()):
            raise RuntimeError("Backup record mismatch")
    return manifest


def backup(db, folder: Path, hook: Hook = noop) -> Path:
    version = version_of(db)
    now = time.time_ns() // 1000000
    destination = folder / "backups" / f"{now}-{uuid4().hex}-v{version}-to-v5"
    destination.mkdir(parents=True, exist_ok=False)
    path = destination / "state.sqlite3"
    path.touch(exist_ok=False)
    with closing(sqlite3.connect(path)) as target:
        db.backup(target)
        target.execute("pragma journal_mode=DELETE")
    manifest = {
        "source": version,
        "target": VERSION,
        "timestamp": now,
        "original_inventory": original_inventory(folder),
        "bytes": path.stat().st_size,
        "sha256": file_hash(path),
        **facts(db),
        "integrity_check": "ok",
        "foreign_key_check": "ok",
    }
    (destination / "manifest.json").write_text(
        json.dumps(manifest, sort_keys=True), "utf8"
    )
    hook("backup")
    inspect_backup(destination)
    return destination


def preflight(path: Path) -> dict:
    """Read-only inspection. Return baselines; reject unverified or active legacy writers."""
    if not path.exists():
        return {"version": 0, "missing": []}
    with reading(path) as db:
        version = version_of(db)
        verify(db, version)
        if version == 0:
            return {"version": 0, "missing": []}
        if version < VERSION:
            if db.execute(
                "SELECT 1 FROM tasks WHERE status IN ('queued','retry_wait','submitting') LIMIT 1"
            ).fetchone():
                raise RuntimeError(
                    "Drain legacy queue and reconcile submission evidence before upgrade."
                )
            if (
                shutil.disk_usage(path.parent).free
                < 3
                * db.execute("PRAGMA page_count").fetchone()[0]
                * db.execute("PRAGMA page_size").fetchone()[0]
            ):
                raise RuntimeError(
                    "Insufficient space for verified backup and migration"
                )
        missing = []
        for row in db.execute(
            "SELECT task_id,image_index,local_path FROM image_artifacts"
        ):
            if not (path.parent / row[2]).is_file():
                missing.append((row[0], row[1]))
        return {"version": version, "missing": missing}


def upgrade_locked(path: Path, hook: Hook = noop) -> Path | None:
    """Only the owner calls this while holding the directory lock."""
    report = preflight(path)
    version = report["version"]
    with closing(connect(path)) as db:
        verify(db, version)
        saved = backup(db, path.parent, hook) if 0 < version < VERSION else None
        for step in range(version + 1, VERSION + 1):
            migrate_step(db, step, hook)
        verify(db, VERSION)
    if sorted(preflight(path)["missing"]) != sorted(report["missing"]):
        raise RuntimeError("Artifact availability changed during upgrade")
    return saved


def stage_rollback_locked(
    live: Path, saved: Path, manifest_sha: str, target: Path, *, confirmed: bool
):
    """Offline staging only, never replace the running installation or its database."""
    if not confirmed or file_hash(saved / "manifest.json") != manifest_sha:
        raise RuntimeError("Trusted backup confirmation required")
    meta = inspect_backup(saved)
    source = saved / "state.sqlite3"
    if not 0 < meta["source"] < VERSION or meta["target"] != VERSION:
        raise RuntimeError("Backup version mismatch")
    with (
        reading(live) as current,
        reading(source) as original,
        closing(sqlite3.connect(":memory:", isolation_level=None)) as shadow,
    ):
        verify(current, VERSION)
        original.backup(shadow)
        for step in range(meta["source"] + 1, VERSION + 1):
            migrate_step(shadow, step)
        if capture(shadow) != capture(current) or meta[
            "original_inventory"
        ] != original_inventory(live.parent):
            raise RuntimeError(
                "New business evidence. Preserve current database and reconcile before rollback."
            )
        target.mkdir(exist_ok=False)
        dest = target / "state.sqlite3"
        with dest.open("xb") as output, source.open("rb") as inp:
            shutil.copyfileobj(inp, output)
        if file_hash(dest) != meta["sha256"]:
            raise RuntimeError("Restored digest mismatch")
        with reading(dest) as restored:
            verify(restored, meta["source"])
        return dest
