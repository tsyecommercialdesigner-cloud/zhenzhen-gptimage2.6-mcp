"""Independent expectations against mock HTTP transports."""

import asyncio
import io
import json
from dataclasses import replace
from decimal import Decimal
from hashlib import sha256

import httpx
import pytest
from PIL import Image
from test_network_policy import T, ctx, services
from test_planning import BASE, SCHEMAS, G, P, R, one

from zhenzhen_imagegen.application.discovery import model_info
from zhenzhen_imagegen.application.planning import Planner
from zhenzhen_imagegen.application.transfers import prepare_links
from zhenzhen_imagegen.bootstrap.composition import database_owner
from zhenzhen_imagegen.domain.models import SEED, T8, Invalid, Money, VerifiedAsset
from zhenzhen_imagegen.mcp_api.requests import command
from zhenzhen_imagegen.providers.contracts import (
    EstimateContext,
    PreparedGenerationRequest,
    QueryContext,
    UploadContext,
)
from zhenzhen_imagegen.providers.network import Budget, NetworkError, product
from zhenzhen_imagegen.repository.protected import UploadLocks


@pytest.mark.asyncio
@pytest.mark.parametrize("mid", [*SCHEMAS, *BASE[T8]["models"]])
async def test_all(tmp_path, mid):
    seen = []
    seed = mid in SCHEMAS
    provider = SEED if seed else T8

    def handler(req):
        seen.append(req)
        assert req.url.host == ("api.seedance.nz" if seed else "ai.t8star.org")
        assert req.headers["authorization"] == (
            "Bearer seed-secret" if seed else "Bearer old-secret"
        )
        assert req.headers["user-agent"] == "zhenzhen-imagegen-mcp/" + product()
        assert (
            req.headers["accept"] == "application/json" and "cookie" not in req.headers
        )
        if req.method == "GET":
            assert req.url.path == "/v1/image/generations/a"
            return httpx.Response(
                200,
                json={
                    "data": {
                        "task_id": "a",
                        "status": "SUCCESS",
                        "result_url": "https://example.org/one",
                    }
                },
            )
        doc = json.loads(req.content)
        if seed:
            SCHEMAS[mid].validate(doc)
            if req.url.path.endswith("/estimate"):
                assert "idempotency-key" not in req.headers
                return httpx.Response(200, json={"estimate_available": False})
            assert (
                req.url.path == "/v1/image/generations"
                and req.headers["idempotency-key"] == c.idempotency_key
            )
            return httpx.Response(200, json={"id": "a"})
        assert (
            req.url.path == "/v1/images/generations"
            and "idempotency-key" not in req.headers
        )
        assert doc["model"] == (T if mid == T + "-4k" else mid)
        return httpx.Response(200, json={"data": [{"b64_json": "YQ=="}]})

    async with services(tmp_path, handler) as app:
        c = ctx(app, provider)
        item = command(P, "generate_image", model_info(R, mid)["example"]).items[0]
        adapter = app.adapter(model=mid)
        prepared = item.prepared({})
        if seed:
            result = await adapter.estimate(
                prepared, EstimateContext(c.deadline, c.credential_identity)
            )
            assert result.estimate_status == "unavailable" and result.price is None
        receipt = await adapter.submit(prepared, c)
        assert receipt.outcome == ("accepted" if seed else "completed")
        if seed:
            assert seen[0].content == seen[1].content
            q = await adapter.query(
                "a", QueryContext(c.deadline, c.credential_identity)
            )
            assert q.status == "completed"
        assert len(seen) == (3 if seed else 1)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode",
    [
        "header",
        "body",
        "both",
        "conflict",
        "invalid",
        "missing",
        "lost",
        "failed_store",
        "declined",
        "limit",
        "unavailable",
        "enhance",
        "redirect",
        "busy",
        "server",
    ],
)
async def test_receipts(tmp_path, mode, caplog):
    evidence = []
    seen = []

    class Stream(httpx.AsyncByteStream):
        async def __aiter__(self):
            if header:
                assert evidence == [("header", "a")]
            if mode == "lost":
                raise httpx.ReadTimeout("signed-marker")
            yield payload

    header = mode in ("header", "both", "conflict", "lost", "failed_store")
    payload = (
        b"html"
        if mode == "invalid"
        else json.dumps(
            {"task_id": "b" if mode == "conflict" else "a"}
            if mode in ("body", "both", "conflict")
            else {}
        ).encode()
    )
    failures = {
        "declined": (400, "invalid_max_cost"),
        "limit": (400, "estimate_exceeds_max_cost"),
        "unavailable": (400, "estimate_unavailable"),
        "enhance": (502, "prompt_enhancement_failed"),
    }

    def handler(req):
        seen.append(req)
        if mode in failures:
            status, reason = failures[mode]
            return httpx.Response(
                status, json={"error": {"code": reason, "message": "signed-marker"}}
            )
        return httpx.Response(
            {"redirect": 302, "busy": 429, "server": 503}.get(mode, 200),
            headers={"X-Task-Id": "a"} if header else {},
            stream=Stream(),
        )

    async with services(tmp_path, handler) as app:
        c = ctx(app, saved=evidence)

        async def fail(*args):
            raise OSError("signed-marker")

        if mode == "failed_store":
            c = replace(c, save_id=fail)
        receipt = await app.adapter(model=G).submit(PreparedGenerationRequest(one()), c)
        assert (
            not receipt.safe_retry
            and len(seen) == 1
            and "signed-marker" not in caplog.text + repr(receipt)
        )
        if mode in ("header", "body", "both", "lost"):
            assert receipt.remote_task_id == "a" and receipt.outcome == "accepted"
        elif mode in failures:
            assert receipt.error == failures[mode][1].upper()
        else:
            assert receipt.outcome == "unknown"
        if mode == "conflict":
            assert evidence == [("header", "a"), ("task_id", "b")]


@pytest.mark.asyncio
async def test_budget(tmp_path):
    seen = []

    def handler(req):
        seen.append(req)
        if req.url.path.endswith("estimate"):
            return httpx.Response(
                200,
                json={
                    "estimate_available": True,
                    "amount": "0.100000000000000001",
                    "currency": "CNY",
                    "approximate": True,
                    "basis": "history",
                    "confidence": "high",
                },
            )
        if req.method == "GET":
            return httpx.Response(
                200,
                json={
                    "data": {
                        "status": "FAILURE",
                        "usage": {"amount": 0, "currency": "CNY"},
                    }
                },
            )
        assert req.headers["X-Max-Cost"] == "0.20"
        return httpx.Response(
            200,
            headers={"X-Prompt-Enhanced": "true", "X-Prompt-Enhancement-Quota": "8"},
            json={"task_id": "a"},
        )

    async with services(tmp_path, handler) as app:
        client = app.adapter(model=G)
        c = ctx(app)
        prepared = PreparedGenerationRequest(
            replace(one(enhance_prompt=True), max_cost=Money(Decimal("0.20"), "CNY"))
        )
        price = await client.estimate(
            prepared, EstimateContext(c.deadline, c.credential_identity)
        )
        assert price.price and price.price.amount == Decimal("0.100000000000000001")
        for quote in (None, Money(Decimal(1), "CNY"), Money(Decimal("0.1"), "USD")):
            with pytest.raises(Invalid):
                await client.submit(
                    prepared, replace(c, quote=quote, enhancement_authorized=True)
                )
        with pytest.raises(Invalid):
            await client.submit(prepared, replace(c, quote=price.price))
        r = await client.submit(
            prepared, replace(c, quote=price.price, enhancement_authorized=True)
        )
        assert (
            r.enhancement_quota == "8"
            and len(seen) == 2
            and seen[0].content == seen[1].content
        )
        q = await client.query("a", QueryContext(c.deadline, c.credential_identity))
        assert q.status == "failed" and dict(q.usage)["amount"] == "0"
    for op, count in [("upload", 30), ("estimate", 120)]:
        b = Budget()
        for _ in range(count):
            b.take(op, 1)
        with pytest.raises(NetworkError):
            b.take(op, 60)
        b.take(op, 61)


def image(color):
    out = io.BytesIO()
    Image.new("RGB", (4, 4), color).save(out, "PNG")
    return out.getvalue()


@pytest.mark.asyncio
async def test_transfers(tmp_path):
    files = [image(c) for c in ("blue", "red", "black")]
    assets = [VerifiedAsset(sha256(b).hexdigest(), "image/png", 4, 4) for b in files]
    planner = Planner(R, resolve_asset=lambda r: assets[int(r["local_path"][3])])
    local = [{"local_path": f"D:/{i}.png"} for i in range(3)]
    direct = "https://example.org/public?sig=hidden"
    task = planner.plan(
        {
            "model": G,
            "prompt": "cup",
            "references": [local[0], {"url": direct}, local[1]],
            "mask": local[2],
        }
    )
    calls = []

    async def handler(req):
        assert req.method == "POST" and req.url.path == "/v1/files/upload"
        assert req.headers["content-type"].startswith("multipart/form-data; boundary=")
        assert req.content.count(b'name="file"') == 1 and b"D:/" not in req.content
        i = next(i for i, b in enumerate(files) if b in req.content)
        await asyncio.sleep(0.01 * (2 - i))
        calls.append(i)
        return httpx.Response(
            200,
            json={
                "url": f"https://example.org/{i}?sig=hidden",
                "size": len(files[i]),
                "file_type": "image",
                "expires_in": 86400,
            },
        )

    async with services(tmp_path, handler) as app, database_owner(tmp_path) as worker:
        c = ctx(app)
        u = UploadContext(c.deadline, c.credential_identity)
        adapter = app.adapter(model=G)

        async def allow(*args):
            return True

        async def deny(*args):
            return False

        async def read(asset):
            return files[assets.index(asset)]

        locks = UploadLocks()

        async def run(auth):
            return await prepare_links(task, adapter, worker, locks, u, auth, read)

        with pytest.raises(Invalid):
            await run(deny)
        assert not calls
        done = await run(allow)
        assert done.links == (
            "https://example.org/0?sig=hidden",
            direct,
            "https://example.org/1?sig=hidden",
        )
        assert (
            done.overlay_url == "https://example.org/2?sig=hidden"
            and "hidden" not in repr(done)
        )
        with pytest.raises(Invalid):
            await run(deny)
        assert sorted(calls) == [0, 1, 2]
        with pytest.raises(Invalid):
            await prepare_links(
                task, adapter, worker, locks, replace(u, local_limit=1), allow, read
            )
        authorized = replace(u, content=files[0], authorized_digest=assets[0].identity)
        for limit in ("local_limit", "model_limit"):
            with pytest.raises(Invalid):
                await adapter.upload(assets[0], replace(authorized, **{limit: 1}))
        with pytest.raises(Invalid):
            await adapter.upload(replace(assets[0], mime_type="image/jpeg"), authorized)
        with pytest.raises(Invalid):
            await adapter.upload(
                assets[0], replace(authorized, credential_identity="changed")
            )


@pytest.mark.asyncio
async def test_t8_channels(tmp_path):
    seen = []

    def handle(req):
        seen.append(req)
        assert "idempotency-key" not in req.headers and "x-max-cost" not in req.headers
        if req.method == "GET":
            assert req.url.path == "/v1/images/tasks/accepted"
            return httpx.Response(
                200,
                json={
                    "data": {
                        "task_id": "accepted",
                        "status": "SUCCESS",
                        "data": {"data": [{"url": "https://example.org/out.gif"}]},
                    }
                },
            )
        if req.url.query == b"async=true":
            return httpx.Response(200, json={"task_id": "accepted"})
        doc = json.loads(req.content)
        if req.url.path == "/v1/chat/completions":
            assert (
                doc["stream"] is False
                and doc["messages"][0]["content"][1]["type"] == "image_url"
            )
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": "[unrelated](https://other.invalid) ![cup](https://example.org/cup)"
                            }
                        }
                    ]
                },
            )
        if "image" in doc:
            assert doc["image"][0].startswith("data:image/png;base64,")
        return httpx.Response(200, json={"data": [{"url": "https://example.org/img"}]})

    async with services(tmp_path, handle) as app:
        c = ctx(app, T8)
        client = app.adapter(model=T)
        png = image("blue")
        planner = Planner(
            R,
            resolve_asset=lambda r: VerifiedAsset(
                sha256(png).hexdigest(), "image/png", 4, 4
            ),
        )
        for channel in ("chat", "images", "flux"):
            data: dict = {
                "channel": channel,
                "prompt": "cup",
                "family": "flare",
                "idempotency_key": "key",
            }
            if channel != "chat":
                data.update(width=800, height=800)
            if channel != "flux":
                data["references"] = [{"local_path": "D:/f.png"}]
            req = planner.plan(data, legacy=True).prepared({})
            result = await client.submit(
                req, replace(c, reference_bytes=(png,) if channel != "flux" else ())
            )
            assert result.outcome == "completed" and len(result.result.artifacts) == 1
        for fmt in ("svg", "gif"):
            req = planner.plan(
                {
                    "prompt": "cup",
                    "family": "flare",
                    "idempotency_key": "k",
                    "output_format": fmt,
                    "size": "auto",
                    "execution_mode": "async" if fmt == "gif" else "sync",
                },
                legacy=True,
            )
            result = await client.submit(req.prepared({}), c)
            if fmt == "svg":
                assert result.result.artifact_type == "vector_svg"
            else:
                assert result.remote_task_id == "accepted"
        q = QueryContext(c.deadline, c.credential_identity, "animated_gif")
        assert (await client.query("accepted", q)).result.complete
        for mod in (
            replace(q, channel="flux"),
            replace(q, artifact_type="single_image"),
            replace(q, model=T + "-2k"),
        ):
            with pytest.raises(Invalid):
                await client.query("accepted", mod)
        assert len(seen) == 6


@pytest.mark.parametrize("model", list(SCHEMAS))
def test_states(model):
    from zhenzhen_imagegen.providers.apiSeedanceNz.responses import snapshot

    m = R.resolve(model=model)
    receipt = {"status": "SUCCESS", "task_id": "a", "id": 123}
    assert snapshot(m, "a", {"data": receipt}).status == "completed"
    for invalid in ({"id": "b"}, {"task_id": "b"}, {"id": True}, {"task_id": None}):
        with pytest.raises(Invalid, match="RESPONSE_INVALID"):
            snapshot(m, "a", {"data": receipt | invalid})
    for raw, normalized in [
        ("SUBMITTED", "pending"),
        ("NOT_START", "pending"),
        ("IN_PROGRESS", "running"),
        ("SUCCESS", "completed"),
        ("FAILURE", "failed"),
        ("new", "unknown"),
        ("completed", "completed"),
        ("failed", "failed"),
    ]:
        result = snapshot(m, "a", {"data": {"status": raw}})
        assert result.status == (
            "unknown" if m.encoder == "nano_banana_3" and raw.islower() else normalized
        )
        assert result.provider_status == raw
        if result.status == "completed":
            assert result.result and not result.result.complete
    with pytest.raises(Invalid, match="STALE_RESPONSE"):
        snapshot(m, "a", {"data": {"status": "IN_PROGRESS"}}, prior="completed")


def test_result_paths():
    from zhenzhen_imagegen.providers.apiSeedanceNz.responses import result

    urls = ["https://example.org/" + str(i) for i in range(3)]
    content = {
        "image_url": urls[0],
        "image_urls": urls,
        "layers": [{"url": u, "zindex": i} for i, u in enumerate(urls)],
    }
    data = {
        "data": {"content": content},
        "unrelated": {"url": "https://example.org/ignore"},
    }
    for kind in ("single_image", "animated_gif", "vector_svg"):
        assert result(data, kind, 1).artifacts[0].source == urls[0]
        dual = result({**data, "result_url": urls[1]}, kind, 1)
        assert dual.artifacts[0].source == urls[1] and dual.warnings
        assert not result(data["unrelated"], kind, 1).complete
    layers = result(data, "layer_group", 3)
    assert layers.complete and layers.artifacts[0].is_background
    assert [f.z_index for f in layers.artifacts] == [0, 1, 2]
    for i, layer in enumerate(content["layers"]):
        layer["zindex"] = 10 + 2 * i
    assert [f.z_index for f in result(data, "layer_group", 3).artifacts] == [10, 12, 14]
    content["layers"][1]["url"] = "https://example.org/unrelated"
    assert not result(data, "layer_group", 3).complete
    assert not result(data, "image_group", 2).complete


@pytest.mark.asyncio
async def test_query_and_limits(tmp_path):
    seen = []

    def handle(req):
        seen.append(req)
        if req.method == "GET":
            assert req.url.raw_path.endswith(b"a%2Fb%3Fc")
            if len(seen) == 1:
                raise httpx.ReadTimeout("hidden")
            return httpx.Response(404, json={})
        return httpx.Response(429, headers={"Retry-After": "32"})

    async with services(tmp_path, handle) as app:
        c = ctx(app)
        client = app.adapter(model=G)
        for reason in ("READ_TIMEOUT", "REMOTE_NOT_FOUND"):
            with pytest.raises(NetworkError, match=reason):
                await client.query(
                    "a/b?c", QueryContext(c.deadline, c.credential_identity)
                )
        for _ in range(2):
            with pytest.raises(NetworkError, match="RATE_LIMITED"):
                await client.estimate(
                    PreparedGenerationRequest(one()),
                    EstimateContext(c.deadline, c.credential_identity),
                )
        assert len(seen) == 3


@pytest.mark.parametrize("series", BASE[SEED])
def test_examples_on_wire(series):
    from test_provider_baseline import load

    from zhenzhen_imagegen.providers.apiSeedanceNz.encoding import encode

    doc = load(series)
    samples = doc["components"]["requestBodies"]["ImageTask"]["content"][
        "application/json"
    ]["examples"]
    for sample in samples.values():
        expected = sample["value"].copy()
        args = expected.copy()
        if "images" in args:
            args["references"] = [{"url": u} for u in args.pop("images")]
        if "aspect_ratio" in args:
            args["size"] = args.pop("aspect_ratio")
        args.update(args.pop("metadata", {}))
        if args.get("output_format") == "gif" and args.get("references"):
            SCHEMAS[expected["model"]].validate(expected)
            with pytest.raises(Invalid, match="references"):
                P.plan(args)
            continue
        if args.get("n", 1) > 1 and args["model"] != "zhenzhen-image-nb-2-lite":
            with pytest.raises(Invalid, match="n"):
                P.plan(args)
            args["n"] = expected["n"] = 1
        entry = P.plan(args)
        prepared = entry.prepared({})
        model = R.resolve(model=expected["model"])
        body = encode(model, prepared)
        assert body == expected and body == encode(model, prepared)
        SCHEMAS[expected["model"]].validate(body)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "fault", ["wrong_type", "size", "unsafe_url", "ttl", "html", "rate", "redirect"]
)
async def test_upload_rejection(tmp_path, fault):
    payload = image("blue")
    asset = VerifiedAsset(sha256(payload).hexdigest(), "image/png", 4, 4)
    seen = []

    def handle(req):
        seen.append(req)
        assert req.url.path == "/v1/files/upload"
        body = {
            "url": "https://example.org/source",
            "size": len(payload),
            "file_type": "image",
            "expires_in": 86400,
        }
        body.update(
            {
                "wrong_type": {"file_type": "audio"},
                "size": {"size": 0},
                "unsafe_url": {"url": "file:///example"},
                "ttl": {"expires_in": 0},
            }.get(fault, {})
        )
        if fault == "html":
            return httpx.Response(200, text="bad")
        return httpx.Response({"rate": 429, "redirect": 307}.get(fault, 200), json=body)

    async with services(tmp_path, handle) as app:
        c = ctx(app)
        with pytest.raises(NetworkError) as err:
            await app.adapter(model=G).upload(
                asset,
                UploadContext(
                    c.deadline, c.credential_identity, payload, asset.identity
                ),
            )
        assert len(seen) == 1 and err.value.phase == "upload"


def test_price_and_extension():
    from zhenzhen_imagegen.domain.models import Route
    from zhenzhen_imagegen.providers.apiSeedanceNz.encoding import encode
    from zhenzhen_imagegen.providers.apiSeedanceNz.responses import price
    from zhenzhen_imagegen.providers.registry import Registry

    price_info = price(
        {
            "estimate_available": True,
            "amount": "2.01",
            "currency": "CNY",
            "range": {"low": 1, "high": 3},
        }
    )
    assert price_info.price_range == ("1", "3")
    assert (
        price({"estimate_available": True, "amount": "2.01", "currency": "¥"}).price
        == price_info.price
    )
    first = R.resolve(model=G)
    extra = replace(first, route=Route(SEED, "additional-model"))
    with pytest.raises(ValueError):
        Registry([first, first])
    registry = Registry([first, extra])
    req = replace(one(), route=extra.route)
    assert encode(registry.models[extra.route], PreparedGenerationRequest(req)) == {
        "model": "additional-model",
        "prompt": "cup",
    }


@pytest.mark.asyncio
async def test_query_sequence_and_redaction(tmp_path, caplog):
    import logging

    caplog.set_level(logging.INFO)
    events = []
    states = iter(["SUBMITTED", "IN_PROGRESS", "SUCCESS"])

    def handle(req):
        events.append(req.method)
        if req.method == "POST":
            assert "enhance_prompt" not in json.loads(req.content)
            return httpx.Response(200, json={"task_id": "r", "extra": "raw-marker"})
        return httpx.Response(
            200,
            json={
                "data": {
                    "task_id": "r",
                    "status": next(states),
                    "result_url": "https://cdn.example.org/x?sig=secret-marker",
                }
            },
        )

    async with services(tmp_path, handle) as app:
        c = ctx(app)
        client = app.adapter(model=G)
        receipt = await client.submit(
            PreparedGenerationRequest(one(prompt="prompt-marker")), c
        )
        assert receipt.remote_task_id == "r"
        results = [
            await client.query("r", QueryContext(c.deadline, c.credential_identity))
            for _ in range(3)
        ]
        assert [r.status for r in results] == ["pending", "running", "completed"]
        assert events == ["POST", "GET", "GET", "GET"]
        for marker in (
            "raw-marker",
            "secret-marker",
            "prompt-marker",
            "seed-secret",
            "old-secret",
        ):
            assert marker not in caplog.text + repr(results) + repr(receipt)


# Independent reference cardinalities from the approved model matrix.
MAX_REFS = {
    **{
        "zhenzhen-image-g-v" + version + "-" + tier: 15
        if (version, tier) == ("2.5", "lowprice")
        else 16
        for version in ("2.5", "2.6")
        for tier in ("flare", "sunburst", "lowprice")
    },
    **{
        "zhenzhen-image-nb-" + tier: 14
        for tier in (
            "2.1",
            "2.1-lowprice",
            "pro-lowprice",
            "2",
            "2-lite",
            "flash",
            "pro",
            "3",
            "3-lowprice",
        )
    },
    "zhenzhen-image-nb-3-layer-decomposition": 1,
    "zhenzhen-image-nb-3-layer-decomposition-lowprice": 1,
    **{
        "gpt-image-2.6-" + tier + suffix: 4
        for tier in ("flare", "sunburst")
        for suffix in ("", "-2k", "-4k")
    },
}


@pytest.mark.parametrize("mid,limit", MAX_REFS.items())
def test_reference_matrix(mid, limit):
    from test_planning import wire

    assert set(MAX_REFS) == set(SCHEMAS) | set(BASE[T8]["models"])
    refs = [
        {"url": f"https://assets.example.org/{i}.png"}
        if mid in SCHEMAS
        else {"local_path": f"D:/{i}.png"}
        for i in range(limit + 1)
    ]
    args = {**model_info(R, mid)["example"]["request"], "references": refs[:-1]}
    planner = Planner(
        R,
        resolve_asset=lambda r: VerifiedAsset(
            sha256(r["local_path"].encode()).hexdigest(), "image/png", 4, 4
        ),
    )
    item = command(planner, "generate_image", {"request": args}).items[0]
    assert item.request.route.model == mid
    if mid in SCHEMAS:
        assert len(wire(item.request)["images"]) == limit
    with pytest.raises(Invalid):
        command(planner, "generate_image", {"request": {**args, "references": refs}})


@pytest.mark.asyncio
async def test_four_series_share_account_limits(tmp_path):
    models = [G, G.replace("2.6", "2.5"), "zhenzhen-image-nb-2", "zhenzhen-image-nb-3"]
    seen = []
    payload = image("blue")
    asset = VerifiedAsset(sha256(payload).hexdigest(), "image/png", 4, 4)

    def handle(req):
        if req.url.path == "/v1/files/upload":
            assert payload in req.content and req.content.count(b'name="file"') == 1
            return httpx.Response(
                200,
                json={
                    "url": "https://example.org/a?sig=xyz",
                    "file_type": "image",
                    "size": len(payload),
                    "expires_in": 86400,
                },
            )
        seen.append(json.loads(req.content)["model"])
        return httpx.Response(200, json={"estimate_available": False})

    async with services(tmp_path, handle) as app:
        c = ctx(app)
        price = EstimateContext(c.deadline, c.credential_identity)
        for mid in models:
            adapter = app.adapter(model=mid)
            result = await adapter.upload(
                asset,
                UploadContext(
                    c.deadline, c.credential_identity, payload, asset.identity
                ),
            )
            assert result.url.endswith("?sig=xyz")
            for _ in range(30):
                await adapter.estimate(PreparedGenerationRequest(one(mid)), price)
        with pytest.raises(NetworkError, match="RATE_LIMITED"):
            await app.adapter(model=G).estimate(PreparedGenerationRequest(one()), price)
        assert seen == [mid for mid in models for _ in range(30)]


@pytest.mark.asyncio
async def test_upload_error_scrub(tmp_path, caplog):
    caplog.set_level("INFO")
    payload = image("blue") + b"private-image-marker"
    asset = VerifiedAsset(sha256(payload).hexdigest(), "image/png", 4, 4)

    def handle(req):
        raise httpx.ProxyError(
            f"http://proxy-user:pw-marker@proxy.invalid {req.headers['authorization']} {req.content!r}"
        )

    async with services(tmp_path, handle) as app:
        c = ctx(app)
        with pytest.raises(NetworkError) as err:
            await app.adapter(model=G).upload(
                asset,
                UploadContext(
                    c.deadline, c.credential_identity, payload, asset.identity
                ),
            )
        assert err.value.phase == "upload"
        for token in ("private-image-marker", "pw-marker", "seed-secret", "proxy-user"):
            assert token not in caplog.text + repr(err.value) + str(err.value)


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["header", "task_id"])
async def test_id_write_deadline(tmp_path, source):
    def handle(req):
        return httpx.Response(200, headers={"X-Task-Id": "a"}, json={"task_id": "b"})

    async def save(kind, value):
        if kind == source:
            await asyncio.Event().wait()

    async with services(tmp_path, handle) as app:
        c = replace(
            ctx(app), deadline=asyncio.get_running_loop().time() + 0.1, save_id=save
        )
        receipt = await app.adapter(model=G).submit(PreparedGenerationRequest(one()), c)
        assert (
            receipt.outcome == "unknown"
            and not receipt.safe_retry
            and not receipt.remote_task_id
        )


@pytest.mark.parametrize(
    "values,expected",
    [
        (["a", "b"], [0, 1]),
        (["a", "a"], [0]),
        ([None, "b"], [1]),
        (["a"], [0]),
        (["a", "b", "c"], []),
        ([], []),
    ],
)
def test_double_manifest(values, expected):
    from zhenzhen_imagegen.providers.apiSeedanceNz.responses import result

    content = {
        "image_urls": [f"https://example.org/{v}" if v else None for v in values]
    }
    data = {"data": {"content": content}, "result_url": "https://example.org/first"}
    doc = result(data, "image_group", 2)
    assert [x.image_index for x in doc.artifacts] == expected
    assert doc.complete == (expected == [0, 1])
    content["layers"] = []
    assert not result(data, "image_group", 2).artifacts
