"""Development-only paths for subprocesses replaying unpublished v4 internals."""

from pathlib import Path

import pytest


@pytest.fixture
def legacy_env():
    return {"PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src")}
