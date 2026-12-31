"""Build the offline Windows x64 maintenance executable from the checked wheel."""

import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def build(output: Path):
    version = tomllib.loads((ROOT / "pyproject.toml").read_text("utf8"))["project"][
        "version"
    ]
    (wheel,) = output.glob(f"zhenzhen_imagegen_mcp-{version}-*.whl")
    if platform.machine() != "AMD64" or platform.python_version() != "3.12.14":
        raise RuntimeError("Windows x64 CPython 3.12.14 required")
    base = Path(sys.base_prefix)
    target = output / f"zhenzhen-imagegen-mcp-{version}-win-x64.exe"
    if target.exists():
        raise FileExistsError(target)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        env = dict(
            os.environ, UV_PROJECT_ENVIRONMENT=str(tmp / "env"), UV_LINK_MODE="copy"
        )

        def uv(*args):
            subprocess.run(["uv", *args], env=env, cwd=ROOT, check=True)

        uv(
            "sync",
            "--locked",
            "--offline",
            "--no-dev",
            "--no-install-project",
            "--python",
            sys.executable,
        )
        python = tmp / "env/Scripts/python.exe"
        uv(
            "pip",
            "install",
            "--offline",
            "--no-deps",
            "--python",
            str(python),
            str(wheel.resolve()),
        )
        uv("pip", "check", "--offline", "--python", str(python))
        bundle = tmp / "runtime.zip"
        with ZipFile(bundle, "x", ZIP_DEFLATED, compresslevel=3) as z:
            for name in [
                "python.exe",
                "python3.dll",
                "python312.dll",
                "vcruntime140.dll",
                "vcruntime140_1.dll",
                "LICENSE.txt",
            ]:
                z.write(base / name, name)
            for folder, prefix in [
                (base / "DLLs", "DLLs"),
                (base / "Lib", "Lib"),
                (tmp / "env/Lib/site-packages", "Lib/site-packages"),
            ]:
                for path in sorted(folder.rglob("*")):
                    rel = path.relative_to(folder)
                    if prefix == "Lib" and rel.parts[0] in (
                        "site-packages",
                        "test",
                        "idlelib",
                        "tkinter",
                        "ensurepip",
                    ):
                        continue
                    if (
                        not path.is_file()
                        or "__pycache__" in rel.parts
                        or path.suffix in (".pyc", ".pyo")
                    ):
                        continue
                    if (
                        path.is_symlink()
                        or path.name.startswith(".env")
                        or path.name == "direct_url.json"
                    ):
                        continue
                    z.write(path, prefix + "/" + rel.as_posix())
            z.writestr(
                "python312._pth",
                ".\nDLLs\nLib\nLib/site-packages\nLib/site-packages/win32\nLib/site-packages/win32/lib\nLib/site-packages/Pythonwin\nimport site\n",
            )
            z.write(HERE / "maintain.py", "maintain.py")
            z.writestr("release.txt", version)
            old = "1949c231e364ce0d5e90a519ae39583bf3b1da5c"
            archive = tmp / "legacy.zip"
            subprocess.run(
                [
                    "git",
                    "archive",
                    "--format=zip",
                    f"--output={archive}",
                    old,
                    "src",
                    "pyproject.toml",
                    "uv.lock",
                ],
                cwd=ROOT,
                check=True,
            )
            with ZipFile(archive) as legacy:
                hashes = {
                    n: hashlib.sha256(
                        legacy.read(n).replace(b"\r\n", b"\n")
                    ).hexdigest()
                    for n in legacy.namelist()
                    if not n.endswith("/")
                }
            z.writestr("legacy.json", json.dumps(hashes, sort_keys=True))
        with bundle.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        code = (HERE / "Launcher.cs").read_text("utf8").replace("@SHA256@", digest)
        (tmp / "Launcher.cs").write_text(code, encoding="utf-8-sig")
        guide = (HERE / "EnvGuide.cs").read_text("utf8").replace("@VERSION@", version)
        (tmp / "EnvGuide.cs").write_text(guide, encoding="utf-8-sig")
        compiler = (
            Path(os.environ["SystemRoot"])
            / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
        )
        subprocess.run(
            [
                str(compiler),
                "/nologo",
                "/target:winexe",
                "/platform:x64",
                "/optimize+",
                "/r:System.IO.Compression.FileSystem.dll",
                "/r:System.Windows.Forms.dll",
                "/r:System.Drawing.dll",
                f"/out:{target.resolve()}",
                "/resource:runtime.zip,payload",
                "Launcher.cs",
                "EnvGuide.cs",
            ],
            cwd=tmp,
            check=True,
        )


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
