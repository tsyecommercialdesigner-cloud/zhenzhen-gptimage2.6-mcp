"""Check version bindings and the actual release payload."""

import sys
import tarfile
import tomllib
import zipfile
from pathlib import Path


def check_version(tag: str) -> None:
    project = tomllib.loads(Path("pyproject.toml").read_text("utf8"))["project"]
    assert tag == "v" + project["version"]
    manual = Path("MANUAL.md").read_text("utf8")
    assert f"releases/tag/{tag}" in manual
    assert f"zhenzhen-imagegen-mcp-{tag[1:]}-win-x64.exe" in manual
    assert "ImageGen-Maintenance.exe" in manual


def inspect_packages(folder: Path) -> None:
    (wheel,) = folder.glob("*.whl")
    (source,) = folder.glob("*.tar.gz")
    assert set(folder.iterdir()) == {wheel, source}
    with zipfile.ZipFile(wheel) as archive:
        files = archive.namelist()
        assert archive.testzip() is None
    with tarfile.open(source) as package:
        assert all(item.isfile() or item.isdir() for item in package)
        sources = [item.name.split("/", 1)[1] for item in package if item.isfile()]
    for path in files + sources:
        parts = Path(path).parts
        assert not Path(path).is_absolute() and not {
            "..",
            ".local",
            ".cache",
            "runtime-data",
        }.intersection(parts)
        assert not any(x.startswith(".env") for x in parts)
    project = tomllib.loads(Path("pyproject.toml").read_text("utf8"))["project"]
    assert wheel.name.startswith("zhenzhen_imagegen_mcp-" + project["version"] + "-")
    assert source.name == "zhenzhen_imagegen_mcp-" + project["version"] + ".tar.gz"
    aliases = {
        "zhenzhen_gptimage/" + n
        for n in (
            "__init__.py",
            "mcp_api/__init__.py",
            "mcp_api/main.py",
            "mcp_api/backend_control.py",
        )
    }
    for paths in (files, [s.removeprefix("src/") for s in sources]):
        assert {s for s in paths if s.startswith("zhenzhen_gptimage/")} == aliases
        assert "zhenzhen_imagegen/mcp_api/main.py" in paths
    for n in range(1, 6):
        module = "zhenzhen_imagegen"
        schema = f"{module}/repository/schema_v{n}.sql"
        assert schema in files and "src/" + schema in sources
        expected = Path("src", schema).read_text("utf8")
        if n < 5:
            assert expected == Path(
                "src/zhenzhen_gptimage/repository", Path(schema).name
            ).read_text("utf8")
        with zipfile.ZipFile(wheel) as archive:
            assert archive.read(schema).decode().replace("\r\n", "\n") == expected
    assert {"uv.lock", "pyproject.toml", "MANUAL.md", ".python-version"} <= set(sources)


if __name__ == "__main__":
    if sys.argv[1] == "version":
        check_version(sys.argv[2])
    elif sys.argv[1] == "inspect":
        inspect_packages(Path(sys.argv[2]))
    elif sys.argv[1] == "delivery":
        folder = Path(sys.argv[2])
        version = tomllib.loads(Path("pyproject.toml").read_text("utf8"))["project"][
            "version"
        ]
        exe = folder / f"zhenzhen-imagegen-mcp-{version}-win-x64.exe"
        assert set(folder.iterdir()) == {
            exe,
            folder / f"zhenzhen_imagegen_mcp-{version}-py3-none-any.whl",
            folder / f"zhenzhen_imagegen_mcp-{version}.tar.gz",
        }
        with exe.open("rb") as stream:
            assert stream.read(2) == b"MZ"
    else:
        raise SystemExit("Expected version, inspect or delivery")
