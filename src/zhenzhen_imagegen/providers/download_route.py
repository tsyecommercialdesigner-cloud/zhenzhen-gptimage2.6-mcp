"""Per-artifact retry history. Never reuse an address without fresh validation."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

import httpx


class TunnelURL(httpx.URL):
    """HTTPX passes raw_host verbatim to httpcore's CONNECT authority builder."""

    @property
    def raw_host(self) -> bytes:
        value = super().raw_host
        if b":" in value and not value.startswith(b"["):
            return b"[" + value + b"]"
        return value


def pinned_target(url: httpx.URL, ip: str, via: str | None) -> httpx.URL:
    target = url.copy_with(host=ip)
    if via and url.scheme == "https" and ":" in ip:
        return TunnelURL(target)
    return target


# Immutable values keep child tasks independent even if the caller shares a client.
_failed: ContextVar[tuple] = ContextVar("download_failed", default=())


@contextmanager
def download_attempts():
    token = _failed.set(())
    try:
        yield
    finally:
        _failed.reset(token)


def choose(origin, addresses):
    # Prefer an untried address, then the least recently failed. Stable ties
    # retain resolver order within each family.
    history = _failed.get()

    def rank(ip):
        key = (*origin, ip)
        last = history.index(key) if key in history else -1
        return last, ":" in ip

    return min(addresses, key=rank)


def failed(key):
    history = tuple(item for item in _failed.get() if item != key)
    _failed.set((*history[-2:], key))


@dataclass
class DownloadTrace:
    """Only stage and routing facts survive a failure, never the request."""

    phase: str = "dns_resolution"
    address_family: str | None = None
    proxy_used: bool = False

    async def __call__(self, name, info):
        if name.endswith("start_tls.started"):
            self.phase = "tls_handshake"
        elif name.endswith("send_request_headers.started"):
            self.phase = (
                "proxy_connect"
                if info["request"].method == b"CONNECT"
                else "response_headers"
            )

    def details(self):
        return {
            "phase": self.phase,
            "address_family": self.address_family,
            "proxy_used": self.proxy_used,
        }
