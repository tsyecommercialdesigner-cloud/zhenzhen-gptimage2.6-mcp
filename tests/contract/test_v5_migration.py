"""Isolated upgrade matrix. No runtime credentials or provider calls."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from zhenzhen_gptimage.repository.database import initialize
from zhenzhen_imagegen.bootstrap.composition import database_owner
from zhenzhen_imagegen.repository import migration as m

SHA = "a" * 64


def legacy(root: Path, version: int, status="succeeded"):
    path = root / "state.sqlite3"
    if not version:
        return path
    with closing(m.connect(path)) as db:
        for step in range(1, version + 1):
            m.migrate_step(db, step)
        db.execute("insert into batches values('b',1)")
        db.execute("insert into prompt_templates values('cup',3,'blue','[]',1,2)")
        db.execute(
            """insert into tasks(task_id,batch_id,idempotency_key,channel,family,width,height,resolved_model,input_digest,resolved_digest,snapshot_json,status,created_at,updated_at,deadline_at,next_attempt_at)
          values('old','b','key','images','flare',800,800,'gpt-image-2.6-flare',?,?,?, ?,1,1,600001,4)""",
            (SHA, "b" * 64, '{"snapshot_version":2}', status),
        )
        db.execute("insert into batch_items values('b',0,'old',0)")
        db.execute(
            "insert into attempts(task_id,attempt_no,started_at,submission_certainty) values('old',1,1,'unknown')"
        )
        db.execute(
            "insert into task_events(task_id,to_status,reason_code,created_at) values('old',?,'demo',1)",
            (status,),
        )
        if status == "closed":
            db.execute("insert into closure_records values('old','unknown','reason',3)")
        if status == "succeeded":
            image = root / "old.png"
            image.write_bytes(b"offline")
            sha = m.file_hash(image)
            db.execute(
                "insert into image_artifacts values('old',0,?,?,'image/png',7,800,800,null,1)",
                (str(image), sha),
            )
            if version >= 3:
                db.execute(
                    "insert into artifact_cleanup_events values('ev','old',0,?,?,7,'manual',null,'deleted',null,2,2)",
                    (str(image), sha),
                )
                db.execute("insert into artifact_cleanup_status values('old',0,3,'ev')")
                image.unlink()
        if version >= 2:
            db.execute(
                "insert into remote_tasks values('old','t8-star','remote','SUCCESS',3)"
            )
    return path


@pytest.mark.parametrize("version", range(5))
def test_upgrade(tmp_path, version):
    path = legacy(tmp_path, version)
    report = m.preflight(path)
    assert report["version"] == version and path.exists() == bool(version)
    saved = m.upgrade_locked(path)
    if version:
        assert saved and m.inspect_backup(saved)["source"] == version
        assert "old.png" not in (saved / "manifest.json").read_text()
        with m.reading(saved / "state.sqlite3") as original:
            assert (
                original.execute("select * from tasks").fetchone()["input_digest"]
                == SHA
            )
    assert m.upgrade_locked(path) is None
    assert m.preflight(path)["missing"] == report["missing"]
    with closing(m.connect(path)) as db:
        assert (
            len(m.tables(db)) == 28
            and db.execute("pragma foreign_keys").fetchone()[0] == 1
        )
        assert len(list(db.execute("select * from schema_migrations"))) == 5
        assert not db.execute(
            "select 1 from sqlite_schema where type='trigger'"
        ).fetchone()
        if version:
            row = db.execute(
                "select * from tasks where idempotency_key='key'"
            ).fetchone()
            assert (
                row["provider"],
                row["model_family"],
                row["input_digest"],
                row["digest_version"],
                row["snapshot_version"],
            ) == ("aiT8starOrg", "flare", SHA, 1, 2)
            assert (
                db.execute("select content from prompt_templates").fetchone()[0]
                == "blue"
            )
            assert (
                db.execute("select actual_amount from task_costs").fetchone()[0] is None
            )
            assert db.execute("select task_id from batch_items").fetchone()[0] == "old"
            if version >= 2:
                remote = db.execute("select * from remote_tasks").fetchone()
                assert (
                    remote["remote_id"] == "remote"
                    and remote["credential_identity"] is None
                    and remote["next_poll_at"] is None
                )
        with pytest.raises(RuntimeError, match="unsupported database version"):
            initialize(db)


@pytest.mark.parametrize("step", range(1, 6))
@pytest.mark.parametrize("phase", ["begin", "copy", "verified", "committed"])
def test_interruption(tmp_path, step, phase):
    path = legacy(tmp_path, step - 1)

    def fail(stage):
        if stage == f"{phase}:{step}":
            raise OSError("fault")

    with closing(m.connect(path)) as db:
        with pytest.raises(OSError):
            m.migrate_step(db, step, fail)
        assert (
            db.execute("pragma foreign_keys").fetchone()[0] == 1
            and not db.in_transaction
        )
        m.verify(db, step if phase == "committed" else step - 1)
    m.upgrade_locked(path)
    assert m.preflight(path)["version"] == 5


@pytest.mark.parametrize(
    "status",
    [
        "queued",
        "retry_wait",
        "submitting",
        "unknown",
        "succeeded",
        "closed",
        "failed",
        "expired",
        "cancelled",
        "materializing",
        "recovery_pending",
    ],
)
def test_states(tmp_path, status):
    path = legacy(tmp_path, 1, status)
    before = m.file_hash(path)
    if status in ("queued", "retry_wait", "submitting"):
        with pytest.raises(RuntimeError, match="Drain"):
            m.upgrade_locked(path)
        assert before == m.file_hash(path)
        return
    m.upgrade_locked(path)
    with m.reading(path) as db:
        row = db.execute("select * from tasks").fetchone()
        assert row["status"] == status and row["generation_slot_held"] == (
            status in ("unknown", "closed")
        )
        assert db.execute("select count(*) from attempts").fetchone()[0] == 1


def test_positions(tmp_path):
    path = legacy(tmp_path, 1)
    m.upgrade_locked(path)
    with closing(m.connect(path)) as db:
        for i in range(16):
            db.execute(
                """insert into reference_assets(asset_id,task_id,asset_kind,input_index,created_at,source_kind,local_path,sha256,mime_type,bytes,width,height)
                values(?,'old','reference',?,1,'local_file','x',?,'image/png',7,2,2)""",
                (str(i), i, SHA),
            )
        for idx, kind in [(5, "layer_group"), (4, "image_group"), (6, "layer_group")]:

            def image(idx=idx, kind=kind):
                db.execute(
                    "insert into image_artifacts values('old',?,?,?,'managed_relative',?,'image/png',7,2,2,null,1)",
                    (idx, kind, str(idx), SHA),
                )

            if idx == 5:
                image()
            else:
                with pytest.raises(sqlite3.IntegrityError):
                    image()
        assert (
            db.execute("select max(image_index) from image_artifacts").fetchone()[0]
            == 5
        )
        assert (
            db.execute("select max(input_index) from reference_assets").fetchone()[0]
            == 15
        )


@pytest.mark.parametrize(
    "failure", ["corrupt", "checksum", "future", "space", "backup", "unversioned"]
)
def test_block(tmp_path, monkeypatch, failure):
    path = legacy(tmp_path, 4)
    if failure == "corrupt":
        path.write_bytes(b"corrupt")
    elif failure == "space":
        monkeypatch.setattr(
            m.shutil, "disk_usage", lambda _: type("Space", (), {"free": 0})()
        )
    elif failure != "backup":
        with closing(m.connect(path)) as db:
            db.execute(
                {
                    "checksum": "update schema_migrations set checksum='wrong'",
                    "future": "pragma user_version=6",
                    "unversioned": "pragma user_version=0",
                }[failure]
            )

    def corrupt(stage):
        if stage == "backup":
            next(tmp_path.glob("backups/*/state.sqlite3")).write_bytes(b"bad")

    before = m.file_hash(path)
    with pytest.raises((RuntimeError, sqlite3.DatabaseError)):
        m.upgrade_locked(path, corrupt)
    assert before == m.file_hash(path)


def test_wal(tmp_path):
    path = legacy(tmp_path, 4)
    with closing(m.connect(path)) as db:
        db.execute("update prompt_templates set content='in wal'")
        assert Path(str(path) + "-wal").exists()
        a = m.backup(db, tmp_path)
        b = m.backup(db, tmp_path)
        assert a != b
        with m.reading(a / "state.sqlite3") as copy:
            assert (
                copy.execute("select content from prompt_templates").fetchone()[0]
                == "in wal"
            )


@pytest.mark.asyncio
async def test_exclusive_worker(tmp_path):
    async with database_owner(tmp_path) as worker:
        with pytest.raises(RuntimeError, match="already in use"):
            async with database_owner(tmp_path):
                pytest.fail("duplicate backend")
        for key, value in (
            ("journal_mode", "wal"),
            ("foreign_keys", 1),
            ("synchronous", 2),
            ("busy_timeout", 5000),
        ):
            assert (await worker.fetchone("pragma " + key))[0] == value


@pytest.mark.parametrize("version", [1, 2, 3, 4])
def test_restore(tmp_path, version):
    path = legacy(tmp_path, version)
    saved = m.upgrade_locked(path)
    assert saved
    sha = m.file_hash(saved / "manifest.json")
    for confirmed, digest in [(False, sha), (True, "bad")]:
        with pytest.raises(RuntimeError):
            m.stage_rollback_locked(
                path, saved, digest, tmp_path / "rollback", confirmed=confirmed
            )
    dest = m.stage_rollback_locked(
        path, saved, sha, tmp_path / "rollback", confirmed=True
    )
    assert m.preflight(dest)["version"] == version
    with pytest.raises(FileExistsError):
        m.stage_rollback_locked(path, saved, sha, dest.parent, confirmed=True)
    images = tmp_path / "images"
    images.mkdir(exist_ok=True)
    extra = images / "new.png"
    extra.write_bytes(b"addition")
    with pytest.raises(RuntimeError, match="New business"):
        m.stage_rollback_locked(path, saved, sha, tmp_path / "other", confirmed=True)
    assert extra.read_bytes() == b"addition"
    extra.unlink()
    for sql in [
        "update task_costs set settlement_status='settled',actual_amount='1',currency='CNY'",
        "update tasks set idempotency_key='new'",
        "update image_artifacts set bytes=11",
        "insert into batches values('new',4)",
    ]:
        with closing(m.connect(path)) as db:
            db.execute(sql)
            before = m.capture(db)
            with pytest.raises(RuntimeError, match="New business"):
                m.stage_rollback_locked(
                    path, saved, sha, tmp_path / "other", confirmed=True
                )
            assert m.capture(db) == before
    assert not (tmp_path / "other").exists()


@pytest.mark.parametrize(
    "status",
    [
        "succeeded",
        "unknown",
        "closed",
        "recovery_pending",
        "materializing",
        "cancelled",
        "expired",
        "failed",
    ],
)
def test_original_identity(tmp_path, status):
    from dataclasses import replace

    from zhenzhen_imagegen.domain.models import SEED, Invalid, Route
    from zhenzhen_imagegen.repository.admission import Intent, accept_batch, lookup
    from zhenzhen_imagegen.repository.transactions import history

    path = legacy(tmp_path, 4, status)
    m.upgrade_locked(path)
    x = Intent(
        "key",
        SHA,
        "b" * 64,
        "{}",
        "rotated",
        Route(SEED, "different"),
        "future",
        digest_version=1,
    )
    with closing(m.connect(path)) as db:
        before = lookup(db, "key")
        assert history(db, "old")[1]
        for provider in (None, "t8-star", "aiT8starOrg"):
            assert accept_batch(db, [replace(x, provider=provider)], 4)[1] == ["old"]
        for change in (
            replace(x, provider=SEED),
            replace(x, digest_version=2),
            replace(x, digest="e" * 64),
        ):
            with pytest.raises(Invalid, match="IDEMPOTENCY_CONFLICT"):
                accept_batch(db, [change], 4)
        assert lookup(db, "key") == before
        assert db.execute("select count(*) from attempts").fetchone()[0] == 1
        assert db.execute("select next_poll_at from remote_tasks").fetchone()[0] is None


def test_handshake():
    from dataclasses import replace

    from zhenzhen_imagegen.runtime.compatibility import Handshake

    h = Handshake("zhenzhen-imagegen-mcp", "local-build", 1, m.VERSION, 2)
    h.check(h)
    for field, value in [
        ("service_name", "old"),
        ("service_version", "older"),
        ("ipc_protocol_version", 2),
        ("database_schema_version", 4),
        ("capabilities_version", 1),
    ]:
        with pytest.raises(RuntimeError, match="restart"):
            h.check(replace(h, **{field: value}))


@pytest.mark.asyncio
async def test_wait_does_not_block_worker(tmp_path):
    import asyncio

    from zhenzhen_imagegen.domain.models import SEED, Route
    from zhenzhen_imagegen.repository.admission import Intent, accept_batch

    gate = asyncio.Event()
    ready = asyncio.Event()
    async with database_owner(tmp_path) as worker:

        async def host():
            item = Intent("same", SHA, SHA, "{}", "profile", Route(SEED, "m"), "v1")
            _bid, ids = await worker.run(accept_batch, [item], 1)
            ready.set()
            await gate.wait()
            return ids

        jobs = [asyncio.create_task(host()) for _ in range(3)]
        await asyncio.wait_for(ready.wait(), 5)
        assert not await worker.run(lambda db: db.in_transaction)
        with closing(m.connect(tmp_path / "state.sqlite3")) as other:
            other.execute("begin immediate")
            other.rollback()
        gate.set()
        first, second, third = await asyncio.gather(*jobs)
        assert first == second == third


def test_maintenance_and_legacy_candidate(tmp_path):
    from PIL import Image

    from zhenzhen_gptimage.artifacts.export import export_original
    from zhenzhen_imagegen.repository.results import verified_path

    path = legacy(tmp_path, 4, "closed")
    (tmp_path / "images").mkdir()
    original = tmp_path / "images" / "old.0.png"
    Image.new("RGB", (796, 1024)).save(original)
    sha = m.file_hash(original)
    size = original.stat().st_size
    with closing(m.connect(path)) as db:
        db.execute(
            "insert into pending_image_artifacts values('old',0,?,?,'image/png',?,796,1024,NULL,'{}')",
            (str(original), sha, size),
        )
        db.execute("insert into static_size_candidates values('old',?,NULL)", (sha,))
    # Model the maintenance bundle separately. Database backup must never copy originals.
    parts = {
        "repository/database.py": (
            Path(__file__).parents[2] / "src/zhenzhen_gptimage/repository/database.py"
        ).read_bytes(),
        "uv.lock": (Path(__file__).parents[2] / "uv.lock").read_bytes(),
        "config.env": b"offline=yes",
        "images/old.0.png": original.read_bytes(),
    }
    from zipfile import ZipFile

    bundle = tmp_path / "offline-backup.zip"
    with ZipFile(bundle, "x") as out:
        for name, body in parts.items():
            out.writestr(name, body)
    saved = m.upgrade_locked(path)
    assert saved and not (saved / "images").exists()
    with m.reading(path) as db:
        row = dict(db.execute("SELECT * FROM pending_image_artifacts").fetchone())
        assert row["candidate_kind"] == row["evidence_level"] == "legacy_unverified"
        assert (
            verified_path(
                tmp_path, row["local_path"], row["sha256"], row["bytes"], True
            )
            == original
        )
        assert (
            db.execute("select digest from static_size_candidates").fetchone()[0] == sha
        )
        assert db.execute("select status from tasks").fetchone()[0] == "closed"
        assert (
            export_original(
                row, None, tmp_path / "found.png", managed_data_dir=tmp_path
            )["sha256"]
            == sha
        )
    restored = m.stage_rollback_locked(
        path,
        saved,
        m.file_hash(saved / "manifest.json"),
        tmp_path / "restored",
        confirmed=True,
    )
    for name, content in parts.items():
        target = restored.parent / name
        target.parent.mkdir(exist_ok=True)
        with ZipFile(bundle) as archive:
            target.write_bytes(archive.read(name))
        assert target.read_bytes() == content
    assert m.file_hash(original) == sha and m.preflight(restored)["version"] == 4


def test_real_legacy_snapshot(tmp_path):
    from zhenzhen_gptimage.generation.models import GenerationRequest
    from zhenzhen_gptimage.generation.snapshot import create_snapshot
    from zhenzhen_imagegen.application.persistence import freeze, previous
    from zhenzhen_imagegen.application.planning import Planner
    from zhenzhen_imagegen.domain.models import SEED, T8
    from zhenzhen_imagegen.providers.router import Router
    from zhenzhen_imagegen.repository.admission import accept_batch

    raw = {
        "family": "flare",
        "idempotency_key": "key",
        "width": 800,
        "height": 800,
        "template_code": "cup",
        "references": [{"local_path": "missing.png"}],
    }
    snap = create_snapshot(
        GenerationRequest.model_validate(raw),
        final_prompt="original",
        template_version=1,
        reference_hashes=(SHA,),
    )
    path = legacy(tmp_path, 4, "unknown")
    with closing(m.connect(path)) as db:
        db.execute(
            "update tasks set input_digest=?,resolved_digest=?,snapshot_json=?",
            (snap.input_digest, snap.resolved_digest, snap.model_dump_json()),
        )
    m.upgrade_locked(path)
    with closing(m.connect(path)) as db:
        planner = Planner(
            Router(frozenset({SEED, T8}), default_provider=SEED),
            lookup=lambda key: previous(db, key),
        )
        planned = planner.plan(raw)
        assert planned.reused_id == "old" and planned.request.prompt == "original"
        assert accept_batch(db, [freeze(planned, "new", "v2")], 4)[1] == ["old"]
        assert (
            db.execute("select resolved_digest from tasks").fetchone()[0]
            == snap.resolved_digest
        )
