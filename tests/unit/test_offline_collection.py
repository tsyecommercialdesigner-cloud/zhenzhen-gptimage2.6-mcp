"""Keep paid provider cases outside default pytest and PR discovery."""

import os
import re
import subprocess
import sys
from pathlib import Path


def test_live_discovery_boundary(tmp_path):
    root = Path(__file__).resolve().parents[2]
    (tmp_path / "pyproject.toml").write_bytes((root / "pyproject.toml").read_bytes())
    tests = tmp_path / "tests"
    (tests / "live").mkdir(parents=True)
    (tests / "live" / "test_billable.py").write_text(
        "raise AssertionError('unexpected collection')\n"
    )
    (tests / "test_offline.py").write_text("def test_safe(): pass\n")
    env = {**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "PYTEST_ADDOPTS": ""}
    for paths in [[], ["tests"]]:
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "--collect-only",
                "-q",
                "-p",
                "no:cacheprovider",
                *paths,
            ],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        assert result.returncode == 0 and "test_safe" in result.stdout, result.stdout
        assert "test_billable" not in result.stdout
    for stage in ["dev", "main"]:
        script = (root / f"scripts/ci/{stage}.ps1").read_text("utf8")
        paths = re.findall(r"'(tests/[^']+\.py)'", script)
        assert paths and all(
            (root / p).is_file() and "live" not in Path(p).parts for p in paths
        )
    setup = (root / "scripts/ci/project.ps1").read_text("utf8")
    for name in ("ZHENZHEN_IMAGE_API_KEY", "ZHENZHEN_GPTIMAGEGEN_API_KEY"):
        assert f"$env:{name} = 'test-only'" in setup
