"""Owned backend process; the stdio entry point never writes its database."""

from __future__ import annotations

import asyncio
import secrets
from importlib.metadata import version
from pathlib import Path

from ..runtime.discovery import Endpoint, publish_endpoint, read_endpoint
from ..runtime.local_ipc import PROTOCOL_VERSION, IPCServer, configuration_identity
from ..runtime.private_runtime import private_runtime_dir


async def serve_owned_backend(
    config, config_dir: Path, backend, *, idle_seconds: float = 60
):
    token = secrets.token_urlsafe(32)
    identity = configuration_identity(
        config, config_dir, token, version("zhenzhen-imagegen-mcp")
    )
    server = IPCServer(backend, token, identity)
    port = await server.start()
    endpoint = Endpoint(
        port=port,
        instance=secrets.token_hex(16),
        protocol=PROTOCOL_VERSION,
        identity=identity,
        token=token,
    )
    try:
        publish_endpoint(config.data_dir, endpoint)
        idle_since = None
        while True:
            try:
                await asyncio.wait_for(server.stop_requested.wait(), timeout=1)
                break
            except TimeoutError:
                pass
            outstanding = await backend.busy()
            if server.connections or server.tasks or outstanding:
                idle_since = None
            elif idle_since is None:
                idle_since = asyncio.get_running_loop().time()
            elif asyncio.get_running_loop().time() - idle_since >= idle_seconds:
                break
    finally:
        await server.close()
        # The owner still holds the directory lock. Retire only its own
        # descriptor so the next cold start need not probe a dead port.
        if read_endpoint(config.data_dir) == endpoint:
            (private_runtime_dir(config.data_dir) / "endpoint.json").unlink(
                missing_ok=True
            )
