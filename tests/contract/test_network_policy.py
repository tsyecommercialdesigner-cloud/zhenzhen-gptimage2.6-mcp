"""Local network policy and transport evidence. No provider IO."""

import socket
import ssl
import time
from dataclasses import replace
from uuid import uuid4

import httpx
import pytest
from test_planning import G, one

from zhenzhen_imagegen.bootstrap.composition import remote_services
from zhenzhen_imagegen.bootstrap.settings import DEFAULT, FIELDS, KEYS, MODELS, settings
from zhenzhen_imagegen.domain.models import SEED, T8, Invalid
from zhenzhen_imagegen.providers import network as n
from zhenzhen_imagegen.providers.contracts import (
    PreparedGenerationRequest,
    PricingProvider,
    QueryContext,
    SubmissionContext,
    UploadProvider,
)
from zhenzhen_imagegen.providers.download import Downloader, Pinned
from zhenzhen_imagegen.providers.registry import REGISTRY

ENV = {KEYS[SEED]: "seed-secret", KEYS[T8]: "old-secret"}
T = "gpt-image-2.6-flare"


def load(path, env, user=lambda key: None):
    return settings(path, REGISTRY.models, env, user)


def services(tmp_path, handler, env=ENV):
    return remote_services(
        tmp_path / "absent",
        env=env,
        user=lambda k: None,
        transport=lambda p: httpx.MockTransport(handler),
    )


def ctx(runtime, p=SEED, saved=None):
    async def save(source, identity):
        if saved is not None:
            saved.append((source, identity))

    return SubmissionContext(
        time.monotonic() + 60, runtime.apis[p].account.identity, str(uuid4()), save
    )


@pytest.mark.parametrize("key", sorted(FIELDS))
def test_config(tmp_path, key):
    field = {**ENV, DEFAULT: SEED, MODELS[SEED]: G, MODELS[T8]: T}[key]
    path = tmp_path / ".env"
    original = load(path, {key: field})
    assert original == load(path, {}, lambda name: field if name == key else None)
    assert key in load(path, {key: " "}, lambda name: field).errors
    path.write_text(f"{key}={field}")
    assert load(path, {key: ""}) == original
    for bad in ("", " ", field + "\n" + key + "=" + field, "invalid value"):
        path.write_text(f"{key}={bad}")
        assert key in load(path, {key: field}).errors
    assert "secret" not in repr(original)
    assert set(load(tmp_path, ENV).errors) == FIELDS


@pytest.mark.asyncio
@pytest.mark.parametrize("active", [(), (SEED,), (T8,), (SEED, T8)])
async def test_creation(tmp_path, active):
    env = {KEYS[p]: ENV[KEYS[p]] for p in active}
    async with services(tmp_path, lambda req: None, env) as app:
        assert app.router.default == next(iter(active), None)
        assert set(app.apis) == set(active)
        for p in active:
            a = app.adapter(p, G if p == SEED else T)
            assert isinstance(a, PricingProvider) == (p == SEED)
            assert isinstance(a, UploadProvider) == (p == SEED)
            assert app.adapter(p, G if p == SEED else T).api is a.api
            assert not a.api.client.trust_env and not a.api.client.follow_redirects
        assert app.router.resolve(SEED, G, discover=True)
    assert (
        all(a.client.is_closed for a in app.apis.values())
        and app.download.client.is_closed
    )
    async with services(tmp_path, lambda r: None, env) as second:
        assert app.identity == second.identity


@pytest.mark.asyncio
async def test_credentials(tmp_path):
    seen = []

    async def handle(req):
        seen.append(req)
        return httpx.Response(200, json={"task_id": "task"})

    async with services(tmp_path, handle, {KEYS[T8]: "old", DEFAULT: SEED}) as app:
        with pytest.raises(Invalid):
            app.adapter(model=G)
        assert app.adapter(model=T)
    async with services(tmp_path, handle) as old:
        before = ctx(old)
        for p in ENV.values():
            assert p not in repr(old)
        for url in (
            "http://api.seedance.nz",
            "https://other.api.seedance.nz",
            "https://api.seedance.nz:444",
            "https://ai.t8star.org",
            "https://a@api.seedance.nz",
        ):
            with pytest.raises(Invalid):
                n.authorize(httpx.URL(url), old.apis[SEED].account)
        assert (
            n.authorize(
                httpx.URL("https://api.seedance.nz:443"), old.apis[SEED].account
            )["Authorization"]
            == "Bearer seed-secret"
        )
    async with services(tmp_path, handle, {**ENV, KEYS[SEED]: "new"}) as current:
        assert current.identity != old.identity
        with pytest.raises(Invalid, match="CREDENTIAL_IDENTITY_MISMATCH"):
            await current.adapter(model=G).query(
                "task", QueryContext(before.deadline, before.credential_identity)
            )
        with pytest.raises(Invalid):
            await current.apis[T8].request("images", before, {})
        assert not seen


@pytest.mark.asyncio
async def test_startup_failure(tmp_path):
    closed = []

    class Probe(httpx.AsyncBaseTransport):
        async def aclose(self):
            closed.append(1)

    def factory(p):
        if p == T8:
            raise RuntimeError
        return Probe()

    with pytest.raises(RuntimeError):
        async with remote_services(
            tmp_path / "empty", env=ENV, user=lambda k: None, transport=factory
        ):
            pytest.fail()
    assert closed == [1]


def test_proxy():
    env = {
        "NO_PROXY": "[::1],localhost,example.com",
        "no_proxy": "::1,LOCALHOST,127.0.0.1",
        "HTTP_PROXY": "http://p:1",
        "https_proxy": "http://p:2",
    }
    copy = env.copy()
    assert n.bypass(env) == "::1,localhost,example.com,127.0.0.1"
    for host in ("localhost", "[::1]", "127.0.0.1", "sub.example.com"):
        assert not n.proxy(httpx.URL("https://" + host), env)
    target = httpx.URL("https://other.invalid")
    assert n.proxy(target, env) == "http://p:2"
    assert n.proxy(target.copy_with(scheme="http"), env) == "http://p:1"
    assert not n.proxy(target, {})
    assert n.proxy(target, {"ALL_PROXY": "http://p:3"}) == "http://p:3"
    with pytest.raises(Invalid):
        n.proxy(target, {"HTTPS_PROXY": "bad proxy"})
    assert env == copy


def test_limits():
    for op, expected in zip(
        ["upload", "estimate", "submit", "query", "sync", "download"],
        [
            (15, 60, 120, 10),
            (10, 30, 15, 10),
            (15, 120, 60, 10),
            (10, 30, 10, 10),
            (15, 600, 120, 10),
            (15, 120, 15, 10),
        ],
        strict=True,
    ):
        assert tuple(n.timeout(op, 600).as_dict().values()) == expected
        assert set(n.timeout(op, 2).as_dict().values()) == {2}
    for p, (total, keep, expiry) in {
        SEED: (20, 10, 30),
        T8: (12, 6, 30),
        "download": (6, 3, 15),
    }.items():
        assert n.limits(p) == httpx.Limits(
            max_connections=total,
            max_keepalive_connections=keep,
            keepalive_expiry=expiry,
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error,safe",
    [
        (httpx.ConnectTimeout, True),
        (httpx.PoolTimeout, True),
        (httpx.ReadTimeout, False),
        (httpx.WriteTimeout, False),
        (httpx.ReadError, False),
        (httpx.ProxyError, False),
        (ssl.SSLError, False),
    ],
)
async def test_network_error(tmp_path, error, safe, caplog):
    attempts = []

    def handler(request):
        attempts.append(request.headers["idempotency-key"])
        raise error("secret-marker")

    async with services(tmp_path, handler) as app:
        c = ctx(app)
        client = app.adapter(model=G)
        for i in range(1, 4 if safe else 2):
            r = await client.submit(
                PreparedGenerationRequest(one()), replace(c, attempt=i)
            )
            assert r.safe_retry == (safe and i < 3)
            assert r.outcome == ("rejected" if safe else "unknown")
            assert "secret-marker" not in repr(r) + caplog.text
    assert attempts == [c.idempotency_key] * (3 if safe else 1)
    assert n.classify("submit", socket.gaierror(socket.EAI_AGAIN, "hidden")).safe


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "hops,bad",
    [
        (3, None),
        (4, "redirect"),
        (2, "dns"),
        (1, "downgrade"),
        (1, "internal"),
        (1, "credentials"),
    ],
)
async def test_pinning(hops, bad, caplog):
    calls = []

    async def resolve(host, port):
        return [
            "127.0.0.1"
            if host == "localhost" or (bad == "dns" and len(calls))
            else "8.8.8.8"
        ]

    async def handler(request):
        assert (
            request.url.host == "8.8.8.8"
            and "authorization" not in request.headers
            and "cookie" not in request.headers
        )
        calls.append(request.headers["host"])
        if len(calls) <= hops:
            next_url = {
                "internal": "https://localhost",
                "credentials": "https://name:pwd@host",
                "downgrade": "http://other",
            }.get(bad, "https://next.example.org/?sig=marker")
            return httpx.Response(
                302, headers={"location": next_url, "set-cookie": "secret=value"}
            )
        return httpx.Response(200, content=b"image")

    async def sink(data):
        assert data == b"image"

    def make(**kwargs):
        assert kwargs["proxy"] == "http://proxy:8080" and not kwargs["trust_env"]
        return httpx.MockTransport(handler)

    async with httpx.AsyncClient(
        transport=Pinned({"ALL_PROXY": "http://proxy:8080"}, resolve, make),
        trust_env=False,
    ) as client:
        op = Downloader(client).fetch(
            "https://start.example.org/?sig=marker", time.monotonic() + 15, sink, 99
        )
        if bad:
            with pytest.raises(n.NetworkError):
                await op
        else:
            assert await op == 5
    assert len(calls) <= 4 and "marker" not in caplog.text


def certs(tmp_path):
    from datetime import UTC, datetime, timedelta

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "local.invalid")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(hours=1))
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName("local.invalid")]), False
        )
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), True)
        .sign(key, hashes.SHA256())
    )
    pem = tmp_path / "local.pem"
    pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    private = tmp_path / "local.key"
    private.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(pem, private)
    return server, pem


@pytest.mark.asyncio
async def test_isolated_http(tmp_path, monkeypatch):
    import asyncio

    from zhenzhen_imagegen.providers import download

    server, pem = certs(tmp_path)
    seen = []
    slow_closed = asyncio.Event()

    async def serve(reader, writer):
        try:
            data = await reader.readuntil(b"\r\n\r\n")
            path = data.split(b" ")[1]
            seen.append(path)
            if path == b"/abort":
                return
            if path == b"/slow":
                # Withhold headers until the client's real deadline closes the stream.
                try:
                    await reader.read(1)
                finally:
                    slow_closed.set()
                return
            writer.write(
                b"HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: 4\r\n\r\n"
                + (b"x" if path == b"/partial" else b"file")
            )
            await writer.drain()
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            writer.close()

    async def resolve(host, port):
        return ["127.0.0.1"]

    # Permit only this test's in-process loopback peer, never change production origins.
    monkeypatch.setattr(
        download,
        "address",
        lambda raw: raw if raw == "127.0.0.1" else pytest.fail("external connection"),
    )
    listener = await asyncio.start_server(serve, "127.0.0.1", 0, ssl=server)
    port = listener.sockets[0].getsockname()[1]

    async def sink(data):
        pass

    async with listener:
        for ca, host, path, ok in [
            (False, "local.invalid", "file", False),
            (True, "other.invalid", "file", False),
            (True, "local.invalid", "file", True),
            (True, "local.invalid", "partial", False),
            (True, "local.invalid", "abort", False),
            (True, "local.invalid", "slow", False),
        ]:
            env = {"SSL_CERT_FILE": str(pem)} if ca else {}
            async with httpx.AsyncClient(
                transport=Pinned(env, resolve), trust_env=False
            ) as client:
                download_file = Downloader(client)
                deadline = time.monotonic() + 4
                op = download_file.fetch(
                    f"https://{host}:{port}/{path}", deadline, sink, 10
                )
                if ok:
                    assert await op == 4
                else:
                    with pytest.raises(n.NetworkError) as err:
                        await op
                    if path == "file":
                        assert err.value.cause == "TLS_VERIFICATION_FAILED"
                    expected = {
                        "file": "tls_handshake",
                        "partial": "response_body",
                        "abort": "response_headers",
                        "slow": "response_headers",
                    }
                    assert err.value.details["download_diagnostic"] == {
                        "phase": expected[path],
                        "address_family": "IPv4",
                        "proxy_used": False,
                    }
        await asyncio.wait_for(slow_closed.wait(), timeout=4)
        assert seen == [b"/file", b"/partial", b"/abort", b"/slow"]


@pytest.mark.asyncio
async def test_download_proxy_interruption_keeps_proxy_and_rotates():
    env = {"HTTPS_PROXY": "http://proxy.invalid:8080"}
    seen = []

    async def resolve(host, port):
        assert host == "media.seedance.nz"
        return ["8.8.8.8", "1.1.1.1"]

    def factory(**kwargs):
        async def handler(req):
            assert req.headers["host"] == "media.seedance.nz"
            assert req.extensions["sni_hostname"] == "media.seedance.nz"
            assert kwargs["verify"].check_hostname
            seen.append((req.url.host, kwargs["proxy"]))
            if req.url.host == "8.8.8.8" and kwargs["proxy"]:
                raise httpx.RemoteProtocolError("signed-private-marker")
            return httpx.Response(200, content=b"ok")

        return httpx.MockTransport(handler)

    async def write(chunk):
        assert chunk == b"ok"

    link = "https://media.seedance.nz/asset?signature=secret"
    async with httpx.AsyncClient(transport=Pinned(env, resolve, factory)) as client:
        d = Downloader(client)
        with pytest.raises(n.NetworkError, match="DOWNLOAD_PROXY_INTERRUPTED") as error:
            await d.fetch(link, time.monotonic() + 5, write, 10)
        assert "secret" not in str(error.value) and "marker" not in str(error.value)
        assert len(seen) == 1
        await d.fetch(link, time.monotonic() + 5, write, 10)
        assert seen == [(ip, env["HTTPS_PROXY"]) for ip in ("8.8.8.8", "1.1.1.1")]
    env["no_proxy"] = "media.seedance.nz:443"
    async with httpx.AsyncClient(transport=Pinned(env, resolve, factory)) as client:
        await Downloader(client).fetch(link, time.monotonic() + 5, write, 10)
    assert seen[-1] == ("8.8.8.8", None)
    assert n.proxy(httpx.URL("https://other.invalid"), env) == env["HTTPS_PROXY"]


@pytest.mark.asyncio
async def test_proxy_dns_rotation_by_artifact():
    import asyncio

    from zhenzhen_imagegen.providers.download_route import download_attempts

    v6 = ["2606:4700:4700::1111", "2001:4860:4860::8888"]
    v4 = ["8.8.8.8", "1.1.1.1"]
    answers = [*v6, *v4]
    calls = []
    seen = {}

    async def resolve(host, port):
        calls.append(host)
        return answers.copy()

    def factory(**kwargs):
        async def handler(req):
            seen.setdefault(req.url.path, []).append(req.url.host)
            await asyncio.sleep(0)
            raise httpx.RemoteProtocolError("lost")

        return httpx.MockTransport(handler)

    env = {"HTTPS_PROXY": "http://proxy.invalid"}
    async with httpx.AsyncClient(transport=Pinned(env, resolve, factory)) as client:

        async def attempt(name):
            with pytest.raises(n.NetworkError, match="DOWNLOAD_PROXY_INTERRUPTED"):
                await client.get("https://media.invalid/" + name)

        async def group(name):
            with download_attempts():
                for _ in range(3):
                    await attempt(name)

        await asyncio.gather(group("a"), group("b"))
        await group("c")
        assert all(seen["/" + key] == [*v4, v6[0]] for key in "abc")
        with download_attempts():
            await attempt("dns")
            answers[:] = v6
            await attempt("dns")
            await attempt("dns")
            answers.append("127.0.0.1")
            with pytest.raises(n.NetworkError, match="REDIRECT_REJECTED"):
                await client.get("https://media.invalid/dns")
        assert seen["/dns"] == [v4[0], *v6] and len(calls) == 13
        answers[:] = [*v6, *v4]
        env["NO_PROXY"] = "media.invalid"
        with pytest.raises(httpx.RemoteProtocolError):
            await client.get("https://media.invalid/direct")
        assert seen["/direct"] == [v6[0]]


@pytest.mark.asyncio
@pytest.mark.parametrize("ip", ["2606:4700:4700::1111", "8.8.8.8"])
async def test_connect_authority_and_tls(tmp_path, ip):
    import asyncio

    server, pem = certs(tmp_path)
    received = []
    names = []
    server.set_servername_callback(lambda sock, name, context: names.append(name))

    async def tunnel(reader, writer):
        try:
            received.append(await reader.readuntil(b"\r\n\r\n"))
            writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            await writer.drain()
            await writer.start_tls(server)
            received.append(await reader.readuntil(b"\r\n\r\n"))
            writer.write(
                b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok"
            )
            await writer.drain()
        finally:
            writer.close()

    async def resolve(host, port):
        return [ip]

    listener = await asyncio.start_server(tunnel, "127.0.0.1", 0)
    port = listener.sockets[0].getsockname()[1]
    env = {"HTTPS_PROXY": f"http://127.0.0.1:{port}", "SSL_CERT_FILE": str(pem)}
    async with (
        listener,
        httpx.AsyncClient(
            transport=Pinned(env, resolve), trust_env=False, timeout=5
        ) as client,
    ):
        reply = await client.get(
            "https://local.invalid:8443/test?value=a",
            headers={"Authorization": "private", "Cookie": "private"},
        )
        assert reply.content == b"ok"
    target = (f"[{ip}]:8443" if ":" in ip else f"{ip}:8443").encode()
    assert received[0].startswith(b"CONNECT " + target + b" HTTP/1.1\r\n")
    assert b"\r\nhost: " + target + b"\r\n" in received[0].lower()
    assert b"value" not in received[0] and names == ["local.invalid"]
    assert b"\r\nhost: local.invalid:8443\r\n" in received[1].lower()
    assert b"private" not in b"".join(received)


@pytest.mark.asyncio
async def test_download_dns_diagnostic():
    async def resolve(host, port):
        raise socket.gaierror(socket.EAI_AGAIN, "secret")

    async def sink(chunk):
        pytest.fail("Unexpected download")

    env = {"HTTPS_PROXY": "http://proxy.invalid"}
    async with httpx.AsyncClient(transport=Pinned(env, resolve)) as client:
        with pytest.raises(n.NetworkError, match="DNS_RESOLUTION_FAILED") as exc:
            await Downloader(client).fetch(
                "https://media.invalid/?secret", time.monotonic() + 4, sink, 10
            )
        assert exc.value.details == {
            "download_diagnostic": {
                "phase": "dns_resolution",
                "address_family": None,
                "proxy_used": True,
            }
        }
