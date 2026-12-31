"""Explicit Windows packaging checks, excluded from default project discovery."""

import json
import os
import shutil
import subprocess
from contextlib import closing
from pathlib import Path

from zhenzhen_imagegen.repository import migration as sql


def run(exe, action, root):
    result = subprocess.run([exe, "--confirm", action, root], timeout=300, check=False)
    assert result.returncode == 0, (action, result.returncode)
    return json.loads((root / ".imagegen-maintenance/state.json").read_text("utf8"))[
        "stage"
    ]


def download(tmp_path):
    (exe,) = Path(os.environ["RELEASE_DIR"]).glob("*.exe")
    return Path(shutil.copy2(exe, tmp_path / "setup.exe"))


def test_repair(tmp_path):
    root = tmp_path / "安装 1"
    download_file = download(tmp_path)
    assert run(download_file, "install", root) == "ready"
    download_file.unlink()
    manager = root / ".imagegen-maintenance/ImageGen-Maintenance.exe"
    app = root / "imagegen-app/python.exe"
    app.unlink()
    assert run(manager, "repair", root) == "ready"
    subprocess.run(
        [app, "-I", "-B", "-m", "zhenzhen_imagegen.mcp_api.main", "--help"],
        check=True,
        timeout=60,
    )
    assert run(manager, "uninstall", root) == "removed"
    assert not app.exists() and (root / "runtime-data/shared/state.sqlite3").is_file()


def test_legacy(tmp_path):
    root = tmp_path / "old"
    root.mkdir()
    archive = tmp_path / "original.tar"
    subprocess.run(
        [
            "git",
            "archive",
            "--format=tar",
            f"--output={archive}",
            "1949c231e364ce0d5e90a519ae39583bf3b1da5c",
            "src",
            "pyproject.toml",
            "uv.lock",
            ".python-version",
        ],
        check=True,
    )
    subprocess.run(["tar", "-xf", archive, "-C", root], check=True)
    env = dict(os.environ, UV_PROJECT_ENVIRONMENT=str(root / ".venv"))
    subprocess.run(
        ["uv", "sync", "--locked", "--no-dev", "--no-python-downloads"],
        env=env,
        cwd=root,
        check=True,
    )
    db = root / "runtime-data/shared/state.sqlite3"
    db.parent.mkdir(parents=True)
    with closing(sql.connect(db)) as c:
        for v in range(1, 5):
            sql.migrate_step(c, v)
        c.execute("insert into prompt_templates values('cup',3,'blue','[]',1,2)")
    (root / ".env").write_text("ZHENZHEN_GPTIMAGEGEN_API_KEY=test-only\n")
    exe = download(tmp_path)
    original = (root / ".env").read_bytes()
    assert run(exe, "upgrade", root) == "ready"
    assert (root / ".env").read_bytes() == original
    assert sql.preflight(db)["version"] == 5
    exe.unlink()
    manager = root / ".imagegen-maintenance/ImageGen-Maintenance.exe"
    assert run(manager, "rollback", root) == "rolled_back"
    assert (root / ".env").read_bytes() == original
    assert sql.preflight(db)["version"] == 4
    with sql.reading(db) as c:
        assert c.execute("select content from prompt_templates").fetchone()[0] == "blue"
    subprocess.run(
        [root / ".venv/Scripts/zhenzhen-gptimage.exe", "--help"],
        cwd=root,
        check=True,
        timeout=60,
    )
