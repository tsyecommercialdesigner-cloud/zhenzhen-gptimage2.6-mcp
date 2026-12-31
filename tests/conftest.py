"""Development-only paths for subprocesses replaying unpublished v4 internals."""

import importlib.util
import os
from pathlib import Path
import subprocess
import tomllib

import pytest


@pytest.fixture
def legacy_env():
    return {"PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")}


@pytest.fixture
def legacy_subprocess(monkeypatch, legacy_env):
    """pytest's pythonpath does not propagate to child interpreters."""
    monkeypatch.setenv("PYTHONPATH", legacy_env["PYTHONPATH"])


# Last protocol-1 release. Never import the v5 control shim for a v4 server.
V4_COMMIT = "1949c231e364ce0d5e90a519ae39583bf3b1da5c"


def _historical_source(path):
    return subprocess.check_output(
        ["git", "show", f"{V4_COMMIT}:{path}"], cwd=Path(__file__).resolve().parents[1]
    )


@pytest.fixture(scope="session")
def v4_fixture_dir(tmp_path_factory):
    directory = tmp_path_factory.mktemp("v4-control")
    project = tomllib.loads(_historical_source("pyproject.toml").decode())["project"]
    name, version = project["name"], project["version"]
    assert (name, version) == ("zhenzhen-gptimage2-6-mcp", "0.1.9")
    # The protocol-1 handshake includes the historical distribution version.
    info = directory / f"{name.replace('-', '_')}-{version}.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(
        f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n", encoding="utf-8"
    )
    (directory / "control.py").write_bytes(
        _historical_source("src/zhenzhen_gptimage/mcp_api/backend_control.py")
    )
    return directory


@pytest.fixture
def v4_control(v4_fixture_dir, monkeypatch, legacy_env):
    monkeypatch.syspath_prepend(str(v4_fixture_dir))
    monkeypatch.setenv(
        "PYTHONPATH", os.pathsep.join((str(v4_fixture_dir), legacy_env["PYTHONPATH"]))
    )
    spec = importlib.util.spec_from_file_location(
        "zhenzhen_gptimage.mcp_api._test_v4_control", v4_fixture_dir / "control.py"
    )
    control = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(control)
    return control
