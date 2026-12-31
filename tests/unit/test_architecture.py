"""Offline package dependency checks for the P0 → P5 migration."""

import ast
import graphlib
import importlib.util
import json
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src"
OLD = "zhenzhen_gptimage"
NEW = "zhenzhen_imagegen"
BASELINE = Path(__file__).parents[1] / "fixtures" / "legacy_imports.json"
ALLOWED = {
    "domain": set(),
    "generation": {"domain"},
    "prompts": {"domain"},
    "providers": {"domain", "generation"},
    "repository": {"domain"},
    "artifacts": {"domain"},
    "scheduler": {"domain", "generation", "providers", "artifacts", "repository"},
    "application": {
        "domain",
        "generation",
        "providers",
        "artifacts",
        "repository",
        "prompts",
        "scheduler",
    },
    "runtime": {"domain"},
    "maintenance": {"application", "domain", "runtime"},
    "mcp_api": {"application", "domain", "runtime"},
    "bootstrap": {"domain"},
}
CONCRETE = {"apiSeedanceNz", "aiT8starOrg", "t8_star"}


def imports(package: str, source: str):
    """Resolve relative imports including from .. import module inside functions."""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name
        elif isinstance(node, ast.ImportFrom):
            base = importlib.util.resolve_name(
                "." * node.level + (node.module or ""), package
            )
            for alias in node.names:
                yield f"{base}.{alias.name}"


def edges(root: Path):
    for file in sorted(root.rglob("*.py")):
        path = file.relative_to(root)
        package = ".".join((root.name, *path.parent.parts))
        for target in imports(package, file.read_text("utf-8-sig")):
            yield path.as_posix(), target


def legacy_edges():
    records: dict[str, set[str]] = {}
    for path, target in edges(SRC / OLD):
        parts = target.split(".")
        if len(parts) > 1 and parts[0] == OLD and parts[1] != path.split("/")[0]:
            records.setdefault(path, set()).add(parts[1])
    return {path: sorted(values) for path, values in records.items()}


def check(records):
    graph: dict[str, set[str]] = {}
    for file, target in records:
        owner = file.split("/")[0]
        assert owner in ALLOWED or file == "__init__.py", file
        parts = target.split(".")
        lib = parts[0]
        assert lib != OLD, (file, target)
        if lib in ("mcp", "fastmcp"):
            assert owner == "mcp_api", (file, target)
        if lib == "sqlite3":
            assert owner == "repository", (file, target)
        if owner == "domain" and lib != NEW:
            assert lib in sys.stdlib_module_names, (file, target)
        if owner == "application":
            assert not lib.startswith(("wmi", "win32", "pythoncom")), (file, target)
        if lib != NEW or len(parts) < 2:
            continue
        assert owner in ALLOWED, (file, target)
        dest = parts[1]
        if target.startswith(NEW + ".bootstrap.composition"):
            assert file in {
                "bootstrap/shared_process.py",
                "mcp_api/main.py",
                "mcp_api/backend_control.py",
            } and target.rsplit(".", 1)[-1] in {"main", "run_backend"}, (file, target)
            continue
        if dest == "providers" and len(parts) > 2 and parts[2] in CONCRETE:
            assert file.startswith(f"providers/{parts[2]}/") or file in {
                "providers/registry.py",
                "bootstrap/composition.py",
            }, (file, target)
        if owner == dest:
            continue
        assert dest in ALLOWED and (
            file == "bootstrap/composition.py" or dest in ALLOWED[owner]
        ), (file, target)
        graph.setdefault(owner, set()).add(dest)
    tuple(graphlib.TopologicalSorter(graph).static_order())


def test_migration_edges():
    # Keep exceptions local to the legacy importer and remove them with the importer.
    frozen = json.loads(BASELINE.read_text("utf8"))
    assert legacy_edges() == frozen
    check(edges(SRC / NEW))


def test_composition_and_public_ports():
    check(
        [
            ("bootstrap/composition.py", NEW + ".providers.apiSeedanceNz.client"),
            ("providers/registry.py", NEW + ".providers.aiT8starOrg.client"),
            ("scheduler/engine.py", NEW + ".providers.contracts"),
            ("mcp_api/server.py", "fastmcp.FastMCP"),
            ("repository/database.py", "sqlite3"),
        ]
    )


def test_relative_and_nested():
    targets = list(
        imports(
            NEW + ".application",
            "def f():\n from .. import domain\n from ..generation import models\n import typing",
        )
    )
    assert set(targets) == {NEW + ".domain", NEW + ".generation.models", "typing"}
    check(("application/generate.py", t) for t in targets)
    with pytest.raises(AssertionError):
        check(
            ("domain/task.py", t)
            for t in imports(NEW + ".domain", "def f():\n from .. import application")
        )


@pytest.mark.parametrize(
    ("path", "target"),
    [
        ("application/call.py", "fastmcp"),
        ("domain/model.py", "httpx"),
        ("application/call.py", "win32api"),
        ("scheduler/run.py", NEW + ".providers.aiT8starOrg.client"),
        ("providers/client.py", NEW + ".scheduler"),
        ("generation/schema.py", OLD + ".generation"),
        ("mcp_api/server.py", "sqlite3"),
        ("runtime/start.py", NEW + ".bootstrap.composition"),
    ],
)
def test_reject_forbidden(path, target):
    with pytest.raises(AssertionError):
        check([(path, target)])


def test_cycle_detection(monkeypatch):
    monkeypatch.setitem(ALLOWED, "runtime", {"maintenance"})
    with pytest.raises(graphlib.CycleError):
        check(
            [
                ("runtime/connect.py", NEW + ".maintenance"),
                ("maintenance/status.py", NEW + ".runtime"),
            ]
        )
