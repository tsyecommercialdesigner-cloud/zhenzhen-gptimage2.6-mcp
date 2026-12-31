"""Run the shipped wheel with locked runtime dependencies and no provider calls."""

import asyncio
import os
import subprocess
from pathlib import Path

import pytest
from fastmcp import Client
from fastmcp.client.transports import StdioTransport


@pytest.mark.asyncio
async def test_installed_wheel(tmp_path: Path) -> None:
    (wheel,) = Path(os.environ["RELEASE_DIR"]).glob("*.whl")
    venv = tmp_path / "runtime"
    env = dict(os.environ, UV_PROJECT_ENVIRONMENT=str(venv))
    await asyncio.to_thread(
        subprocess.run,
        ["uv", "sync", "--locked", "--no-dev", "--no-install-project", "--offline"],
        env=env,
        check=True,
    )
    python = venv / "Scripts/python.exe"
    await asyncio.to_thread(
        subprocess.run,
        [
            "uv",
            "pip",
            "install",
            "--offline",
            "--no-deps",
            "--python",
            str(python),
            str(wheel),
        ],
        env=env,
        check=True,
    )
    (tmp_path / ".env").write_text(
        "ZHENZHEN_GPTIMAGEGEN_API_KEY=test-only\nZHENZHEN_IMAGE_API_KEY=test-only\n",
        encoding="utf8",
    )
    args = ["--config-dir", str(tmp_path), "--data-dir", str(tmp_path / "data")]
    try:
        async with Client(
            StdioTransport(
                str(venv / "Scripts/zhenzhen-gptimage.exe"), args, cwd=str(tmp_path)
            )
        ) as client:
            assert {"list_providers", "get_capabilities"} <= {
                tool.name for tool in await client.list_tools()
            }
            result = await client.call_tool_mcp("get_capabilities", {})
            assert (
                not result.isError
                and result.structuredContent
                and result.structuredContent["ok"]
            )
    finally:
        await asyncio.to_thread(
            subprocess.run,
            [
                str(python),
                "-m",
                "zhenzhen_gptimage.mcp_api.backend_control",
                "stop",
                *args,
            ],
            cwd=tmp_path,
            check=True,
            timeout=30,
        )
