"""Opt-in offline checks for the reviewed Windows manual command."""

import os
import re
import subprocess
import tomllib
from pathlib import Path

import pytest

from zhenzhen_imagegen.bootstrap.settings import SEED, settings

ROOT = Path(__file__).resolve().parents[1]
KEY = "ZHENZHEN_IMAGE_API_KEY"


def check_template(file):
    text = file.read_bytes().decode("utf8")
    assert text.splitlines()[-1] == f"# {KEY}="
    assert all(line.startswith("#") for line in text.splitlines())
    account = settings(
        file, (), env={}, user=lambda k: "test-only" if k == KEY else None
    )
    assert account.accounts[SEED].token == "test-only"


@pytest.mark.parametrize("shell", ["powershell.exe", "pwsh.exe"])
def test_command(tmp_path, shell):
    manual = (ROOT / "MANUAL.md").read_text("utf8")
    block = re.findall(r"^```powershell\n(.*?)^```", manual, re.MULTILINE | re.DOTALL)[
        0
    ]
    default = r"D:\MCP\zhenzhen-imagegen-mcp"
    editor = r'& "$([Environment]::SystemDirectory)\notepad.exe" $file'
    assert block.count(default) == block.count(editor) == 1
    root = tmp_path / "配置 路径"
    file = root / ".env"
    block = block.replace(default, str(root).replace("'", "''")).replace(
        editor, "[IO.File]::WriteAllText('PLACEHOLDER', $file)"
    )
    marker = tmp_path / "opened"
    block = block.replace("PLACEHOLDER", str(marker).replace("'", "''"))

    def execute(ok, script=block):
        marker.unlink(missing_ok=True)
        path = tmp_path / "example.ps1"
        path.write_text(script, "utf-8-sig")
        p = subprocess.run(
            [shell, "-NoProfile", "-NonInteractive", "-File", path],
            cwd=tmp_path,
            check=False,
            capture_output=True,
            timeout=30,
        )
        assert (p.returncode == 0) == ok
        assert b"test-only" not in p.stdout + p.stderr
        assert marker.exists() == ok
        if ok:
            assert Path(marker.read_text("utf8")) == file

    execute(False)
    assert not root.exists()
    app = root / "imagegen-app"
    app.mkdir(parents=True)
    (app / "python.exe").touch()
    execute(True)
    check_template(file)
    data = b"# test-only\r\n"
    file.write_bytes(data)
    execute(True)
    assert file.read_bytes() == data
    other = tmp_path / "unrelated"
    os.link(file, other)
    execute(False)
    file.unlink()
    file.mkdir()
    execute(False)
    file.rmdir()
    # Another writer wins after the existence check. CreateNew must fail closed.
    execute(
        False,
        block.replace(
            "$stream =", "[IO.File]::WriteAllText($file, 'test-only'); $stream ="
        ),
    )
    assert file.read_bytes() == b"test-only"
    assert other.read_bytes() == data


def test_installed_dialog(tmp_path):
    version = tomllib.loads((ROOT / "pyproject.toml").read_text("utf8"))["project"][
        "version"
    ]
    exe = (
        Path(os.environ["RELEASE_DIR"]).resolve()
        / f"zhenzhen-imagegen-mcp-{version}-win-x64.exe"
    )
    root = tmp_path / "新装 & 配置"
    file = root / ".env"
    subprocess.run([exe, "--confirm", "install", root], check=True, timeout=300)
    assert not file.exists()
    assert (root / "imagegen-app/python.exe").is_file()
    # Load the actual installed maintenance entry. No editor, browser or API call.
    manager = root / ".imagegen-maintenance/ImageGen-Maintenance.exe"

    def exercise():
        subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-STA",
                "-File",
                ROOT / "installer/check_guide.ps1",
                "-Exe",
                manager,
                "-Root",
                root,
                "-Version",
                version,
            ],
            check=True,
            timeout=45,
            env={k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"},
        )

    exercise()
    check_template(file)
    original = b"# test-only\r\n"
    file.write_bytes(original)
    exercise()
    assert file.read_bytes() == original
