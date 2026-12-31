"""Pin validated addresses per hop; never share a TLS connection across origins."""

import asyncio
import ipaddress
import socket
import time
from collections import OrderedDict
from collections.abc import Callable

import httpx

from ..domain.models import Invalid
from .download_route import DownloadTrace, choose, failed, pinned_target
from .network import NetworkError, classify, limits, proxy, timeout, tls


async def resolve(host, port):
    records = await asyncio.get_running_loop().getaddrinfo(
        host, port, type=socket.SOCK_STREAM
    )
    return [r[4][0] for r in records]


def address(raw):
    ip = ipaddress.ip_address(raw)
    if (
        not ip.is_global
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_loopback
        or ip.is_link_local
        or getattr(ip, "ipv4_mapped", None)
        or "%" in raw
    ):
        raise NetworkError("download", "REDIRECT_REJECTED")
    return str(ip)


class Pinned(httpx.AsyncBaseTransport):
    def __init__(
        self,
        env,
        resolver=resolve,
        factory: Callable[..., httpx.AsyncBaseTransport] = httpx.AsyncHTTPTransport,
    ):
        self.env, self.resolver, self.factory = env, resolver, factory
        self.idle = OrderedDict()

    def interrupted(self, key, exc):
        scheme, host, port, ip, via = key
        if not via or not isinstance(exc, (httpx.TransportError, OSError)):
            return
        failure = classify("download", exc)
        if failure.cause in ("READ_TIMEOUT", "WRITE_TIMEOUT"):
            failed((scheme, host, port, ip))
            return
        if failure.cause not in (
            "CONNECTION_INTERRUPTED",
            "PROXY_CONNECTION_FAILED",
            "CONNECT_TIMEOUT",
        ):
            return
        # Rotate only within the next validated DNS answer, never change proxy.
        failed((scheme, host, port, ip))
        raise NetworkError("download", "DOWNLOAD_PROXY_INTERRUPTED") from None

    async def handle_async_request(self, request):
        url = request.url
        if (
            url.scheme not in ("http", "https")
            or url.userinfo
            or not url.host
            or url.fragment
        ):
            raise NetworkError("download", "REDIRECT_REJECTED")
        via = proxy(url, self.env)
        trace = request.extensions.get("download_trace")
        if trace is not None:
            trace.proxy_used = bool(via)
        addresses = [
            address(ip)
            for ip in await self.resolver(
                url.host, url.port or (443 if url.scheme == "https" else 80)
            )
        ]
        if not addresses:
            raise NetworkError("download", "DNS_RESOLUTION_FAILED")
        ip = (
            choose((url.scheme, url.host, url.port), addresses) if via else addresses[0]
        )
        if trace is not None:
            trace.address_family = "IPv6" if ":" in ip else "IPv4"
            trace.phase = "proxy_connect" if via else "response_headers"
            request.extensions["trace"] = trace
        key = (url.scheme, url.host, url.port, ip, via)
        transport = self.idle.pop(key, None)
        if transport is None:
            transport = self.factory(
                verify=tls(self.env, url.host),
                proxy=via,
                trust_env=False,
                limits=limits("download"),
            )
        try:
            # Preserve Host, pin both direct connections and HTTP proxy targets.
            request.url = pinned_target(url, ip, via)
            request.extensions["sni_hostname"] = url.host
            for h in ("cookie", "authorization", "proxy-authorization", "referer"):
                request.headers.pop(h, None)
            response = await transport.handle_async_request(request)
            try:
                stream = response.extensions.get("network_stream")
                if stream and not via:
                    peer = stream.get_extra_info("server_addr")
                    if not peer or address(peer[0]) != ip:
                        raise NetworkError("download", "REDIRECT_REJECTED")
                response.headers.pop("set-cookie", None)
                request.url = request.url.copy_with(path="/", query=None)
                response.stream = Lease(response.stream, self, key, transport)
                return response
            except BaseException:
                await response.aclose()
                raise
        except BaseException as exc:
            await transport.aclose()
            self.interrupted(key, exc)
            raise

    async def aclose(self):
        while self.idle:
            await self.idle.popitem()[1].aclose()


class Lease(httpx.AsyncByteStream):
    def __init__(self, stream, owner, key, transport):
        self.stream, self.owner, self.key, self.transport = (
            stream,
            owner,
            key,
            transport,
        )

    async def __aiter__(self):
        try:
            async for chunk in self.stream:
                yield chunk
        except (httpx.TransportError, OSError) as exc:
            self.owner.interrupted(self.key, exc)
            raise

    async def aclose(self):
        try:
            await self.stream.aclose()
        finally:
            idle = self.owner.idle
            if self.key in idle:
                await self.transport.aclose()
            else:
                idle[self.key] = self.transport
                if len(idle) > 3:
                    await idle.popitem(last=False)[1].aclose()


class Downloader:
    def __init__(self, client):
        self.client = client
        self.slots = asyncio.Semaphore(3)

    async def fetch(self, raw, deadline, write, limit, *, headers=None):
        trace = None
        try:
            async with asyncio.timeout_at(deadline), self.slots:
                url = httpx.URL(raw)
                for hop in range(4):
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError
                    trace = DownloadTrace()
                    async with self.client.stream(
                        "GET",
                        url,
                        extensions={"download_trace": trace},
                        timeout=timeout("download", remaining),
                        follow_redirects=False,
                    ) as res:
                        if res.is_redirect:
                            target = url.join(res.headers.get("location", ""))
                            if (
                                hop == 3
                                or not res.headers.get("location")
                                or (url.scheme == "https" and target.scheme != "https")
                            ):
                                raise NetworkError("download", "REDIRECT_REJECTED")
                            url = target
                            continue
                        if res.status_code in (401, 403, 410) and headers is not None:
                            raise NetworkError("download", "RESULT_URL_EXPIRED")
                        if (
                            res.status_code != 200
                            or "text/html"
                            in res.headers.get("content-type", "").lower()
                        ):
                            raise NetworkError("download", "INVALID_PROVIDER_RESPONSE")
                        if headers is not None:
                            declared = res.headers.get("Content-Type", "").partition(
                                ";"
                            )[0]
                            headers["mime"] = declared.strip().lower()[:64] or None
                        trace.phase = "response_body"
                        count = 0
                        async for chunk in res.aiter_bytes(262144):
                            count += len(chunk)
                            if count > limit:
                                raise NetworkError("download", "RESPONSE_TOO_LARGE")
                            await write(chunk)
                        if not count:
                            raise NetworkError("download", "INVALID_PROVIDER_RESPONSE")
                        return count
        except Invalid:
            raise
        except (
            NetworkError,
            httpx.HTTPError,
            httpx.InvalidURL,
            OSError,
            ValueError,
        ) as exc:
            failure = (
                exc if isinstance(exc, NetworkError) else classify("download", exc)
            )
            if trace is not None and (
                trace.address_family is not None
                or failure.cause == "DNS_RESOLUTION_FAILED"
            ):
                failure.details["download_diagnostic"] = trace.details()
            raise failure from None
