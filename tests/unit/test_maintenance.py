"""No external service, no production installation."""

import json
from contextlib import closing
from pathlib import Path

import pytest

from installer import maintain as m


@pytest.fixture
def instance(tmp_path, monkeypatch):
    media = tmp_path / "media"
    media.mkdir()
    (media / "legacy.json").write_text("{}")
    monkeypatch.setattr(m, "MEDIA", media)
    (media / "release.txt").write_text("0.2.0")
    (media / "python.exe").write_bytes(b"app")
    exe = tmp_path / "setup.exe"
    exe.write_bytes(b"verified")
    root = tmp_path / "target"
    monkeypatch.setattr(m, "probe", lambda app, v: None)
    return root, lambda op: m.maintain(op, root, exe, media)


def legacy(root: Path):
    root.mkdir()
    (root / "src").mkdir()
    (root / "pyproject.toml").write_text(
        '[project]\nname="zhenzhen-gptimage2-6-mcp"\nversion="0.1.9"'
    )
    for f in [
        "uv.lock",
        ".venv/Scripts/python.exe",
        ".venv/Scripts/zhenzhen-gptimage.exe",
        ".venv/Lib/site-packages/zhenzhen_gptimage2_6_mcp-0.1.9.dist-info/METADATA",
    ]:
        (root / f).parent.mkdir(parents=True, exist_ok=True)
        (root / f).write_text("Version: 0.1.9\n")
    db = root / "runtime-data/shared/state.sqlite3"
    db.parent.mkdir(parents=True)
    with closing(m.sql.connect(db)) as c:
        for v in range(1, 5):
            m.sql.migrate_step(c, v)
        c.execute("insert into prompt_templates values('old',1,'x','[]',1,1)")
    return db


def test_install_repair_remove(instance):
    root, run = instance
    run("install")
    app = root / "imagegen-app/python.exe"
    manager = root / ".imagegen-maintenance/ImageGen-Maintenance.exe"
    assert manager.read_bytes() == b"verified"
    (root / ".env").write_text("local")
    app.unlink()
    with pytest.raises(RuntimeError, match="APP"):
        run("verify")
    run("repair")
    run("verify")
    run("uninstall")
    assert (
        not app.exists() and manager.exists() and (root / ".env").read_text() == "local"
    )
    assert (root / "runtime-data/shared/state.sqlite3").exists()


def test_upgrade_and_offline_rollback(instance):
    root, run = instance
    db = legacy(root)
    run("upgrade")
    assert m.sql.preflight(db)["version"] == 5
    run("rollback")
    assert m.sql.preflight(db)["version"] == 4
    with m.sql.reading(db) as c:
        assert c.execute("select code from prompt_templates").fetchone()[0] == "old"


def test_hold_and_new_data(instance):
    root, run = instance
    db = legacy(root)
    lock = m.InstanceLock(db.parent)
    lock.acquire()
    try:
        with pytest.raises(RuntimeError, match="in use"):
            run("upgrade")
    finally:
        lock.release()
    run("upgrade")
    with closing(m.sql.connect(db)) as c:
        c.execute("insert into prompt_templates values('new',1,'x','[]',1,1)")
    with pytest.raises(RuntimeError, match="New business evidence"):
        run("rollback")
    run("verify")
    db.unlink()
    with pytest.raises(RuntimeError, match="DATABASE_LOST"):
        run("repair")
    assert not db.exists()


def test_interrupted_and_foreign(instance, monkeypatch):
    root, run = instance
    with monkeypatch.context() as patch:
        patch.setattr(m.sql, "upgrade_locked", lambda db: pytest.fail("simulated"))
        with pytest.raises(pytest.fail.Exception):
            run("install")
    run("repair")
    state = root / ".imagegen-maintenance/state.json"
    record = json.loads(state.read_text())
    record["instance"] = "other"
    state.write_text(json.dumps(record))
    with pytest.raises(RuntimeError, match="IDENTITY"):
        run("repair")
