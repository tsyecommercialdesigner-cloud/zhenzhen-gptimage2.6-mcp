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
    assert f"--branch {tag} " in manual and f"fetch origin tag {tag}\n" in manual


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
    for n in range(1, 5):
        schema = f"zhenzhen_gptimage/repository/schema_v{n}.sql"
        assert schema in files and "src/" + schema in sources
    assert {"uv.lock", "pyproject.toml", "MANUAL.md", ".python-version"} <= set(sources)


if __name__ == "__main__":
    if sys.argv[1] == "version":
        check_version(sys.argv[2])
    elif sys.argv[1] == "inspect":
        inspect_packages(Path(sys.argv[2]))
    else:
        raise SystemExit("Expected version or inspect")
