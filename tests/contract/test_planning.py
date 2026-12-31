"""Cross-check public commands against each isolated upstream schema."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft202012Validator

from zhenzhen_gptimage.generation.models import GenerationRequest
from zhenzhen_gptimage.generation.snapshot import input_digest
from zhenzhen_imagegen.application.discovery import capabilities, model_info, providers
from zhenzhen_imagegen.application.planning import Planner, Previous, prepare
from zhenzhen_imagegen.domain.models import SEED, T8, Invalid, Route, VerifiedAsset
from zhenzhen_imagegen.mcp_api.requests import command
from zhenzhen_imagegen.providers.apiSeedanceNz.encoding import encode
from zhenzhen_imagegen.providers.registry import REGISTRY, Registry
from zhenzhen_imagegen.providers.router import Router

ROOT = Path(__file__).parents[2]
BASE = json.loads((ROOT / "tests/fixtures/contracts/baseline.json").read_text("utf8"))
SCHEMAS = {}
for series in BASE[SEED]:
    doc = yaml.safe_load(
        (ROOT / "refs/api-contracts" / series / "openapi.yaml").read_text("utf8")
    )
    for mid in doc["components"]["schemas"]["ModelId"]["enum"]:
        SCHEMAS[mid] = Draft202012Validator(
            {
                "components": doc["components"],
                "$ref": "#/components/schemas/ImageRequest",
            }
        )
R = Router(frozenset([SEED, T8]))
P = Planner(R)
G = "zhenzhen-image-g-v2.6-flare"
NB = "zhenzhen-image-nb-"
URL = "https://example.org/a.png"


def one(*args, **options):
    model = options.pop("model", args[0] if args else G)
    planner = options.pop("planner", args[1] if len(args) > 1 else P)
    fields = {"prompt": "cup", "idempotency_key": "intent", "model": model, **options}
    return command(planner, "generate_image", {"request": fields}).items[0].request


def wire(req, router=R):
    links = {a.identity: URL for a in req.references}
    if req.overlay:
        links[req.overlay[1].identity] = URL
    body = encode(router.registry.models[req.route], prepare(req, links))
    SCHEMAS[req.route.model].validate(body)
    return body


@pytest.mark.parametrize("mid", [*SCHEMAS, *BASE[T8]["models"]])
def test_all_models(mid):
    info = model_info(R, mid)
    example = info["example"]
    c = command(P, "generate_image", example)
    assert not c.wait and c.items[0].request.route.model == mid
    if mid in SCHEMAS:
        wire(c.items[0].request)
    with pytest.raises(Invalid):
        command(
            P, "generate_image", {"request": {**example["request"], "size": "bogus"}}
        )
    with pytest.raises(Invalid):
        one(
            mid,
            output_format="jpeg" if "jpeg" not in info["output_formats"] else "gif",
            references=[{"url": URL}],
        )


def test_routes_and_legacy_replay():
    default = Route(SEED, G)
    planner = Planner(Router(R.configured, None, (default,)))
    assert one(None, planner).route == default
    raw = {
        "family": "flare",
        "width": 2048,
        "height": 1024,
        "prompt": "cup",
        "idempotency_key": "old",
    }
    c = command(planner, "generate_image", {"request": raw})
    old = c.items[0].request
    assert c.wait and old.route == Route(T8, "gpt-image-2.6-flare-2k")
    assert old.fingerprint == input_digest(GenerationRequest.model_validate(raw))
    replay = Planner(
        Router(frozenset()),
        lambda key: Previous("existing", old.route, old.fingerprint, 1),
    )
    assert (
        command(replay, "generate_image", {"request": dict(raw, provider="t8-star")})
        .items[0]
        .reused_id
        == "existing"
    )
    with pytest.raises(Invalid, match="CONFLICT"):
        command(replay, "generate_image", {"request": dict(raw, prompt="new")})
    for extra in (
        {"provider": SEED},
        {"model": G},
        {"explicit_model": "gpt-image-2.6-flare"},
        {"execution_mode": "async"},
    ):
        with pytest.raises(Invalid):
            command(planner, "generate_image", {"request": dict(raw, **extra)})
    with pytest.raises(Invalid, match="CONFIG_ERROR"):
        command(Planner(Router(frozenset([SEED]))), "generate_image", {"request": raw})
    assert (
        one(
            planner=Planner(Router(frozenset([T8]))),
            model=None,
            channel="chat",
            family="flare",
        ).route.provider
        == T8
    )


def test_size_format_and_limits():
    assert wire(one()) == {"prompt": "cup", "model": G}
    assert wire(one(size="auto"))["size"] == "auto"
    old = G.replace("2.6", "2.5")
    with pytest.raises(Invalid):
        one(old, size="790x1200")
    img = one(size="790x1200", resolution="2K")
    assert [w.code for w in img.warnings] == [
        "SIZE_RECOMMENDATION",
        "RESOLUTION_IGNORED",
    ]
    assert "resolution" not in wire(img)
    assert wire(one(old, size="1536x1024", resolution="2k")).get("resolution") is None
    for x in [0, 100]:
        options = {
            "output_format": "jpeg",
            "output_compression": x,
            "quality": "high",
            "complexity": "medium",
            "resolution": "4k",
        }
        body = wire(one(**options))
        for k, v in options.items():
            assert body[k] == v
        for k, v in {
            "output_compression": 1,
            "quality": "low",
            "complexity": "high",
            "resolution": "1k",
        }.items():
            assert wire(one(**{**options, k: v})) == {**body, k: v}
    for fmt in ("png", "gif", "svg"):
        with pytest.raises(Invalid):
            one(output_format=fmt, output_compression=0)
    for x in [-1, 101, True, "50"]:
        with pytest.raises(Invalid):
            one(output_format="webp", output_compression=x)
    with pytest.raises(Invalid):
        one(output_format="jpeg", background="transparent")
    for mid, model in REGISTRY.models.items():
        if mid.provider == SEED and model.prompt_limit:
            with pytest.raises(Invalid, match="prompt"):
                one(mid.model, prompt="蓝" * (model.prompt_limit + 1))


def test_special_formats():
    assert (
        wire(one(output_format="svg", svg={"model": "gpt-5.4-mini"}))["svg"]["model"]
        == "gpt-5.4-mini"
    )
    assert (
        wire(one(output_format="gif", frame_count=4, size="960x960"))["frame_count"]
        == 4
    )
    low = G.replace("flare", "lowprice")
    assert wire(one(low, output_format="gif", resolution="1K"))["metadata"] == {
        "resolution": "1k"
    }
    assert wire(one(low, references=[{"url": URL}]))["images"] == [URL]
    for args in (
        {"output_format": "svg"},
        {"output_format": "gif", "frame_count": 4, "size": "1024x1024"},
        {"model": low, "output_format": "gif", "frame_count": 4},
        {"model": low, "size": "9:21", "resolution": "2k"},
        {"model": NB + "2-lite", "resolution": "2k"},
        {"model": NB + "3", "size": "auto"},
        {"n": 2},
    ):
        with pytest.raises(Invalid):
            one(**args)
    assert (
        wire(one(NB + "3-lowprice", size="auto", resolution="8k"))["aspect_ratio"]
        == "auto"
    )
    assert wire(one(NB + "2", resolution="0.5K"))["metadata"]["resolution"] == "0.5k"


def test_sources_layers():
    planner = Planner(
        R,
        resolve_asset=lambda ref: (
            VerifiedAsset("png", "image/png", 100, 100)
            if ref.get("task_id") != "gone"
            else None
        ),
    )
    local = {"local_path": "D:/asset.png"}
    history = {"task_id": "past", "image_index": 0}
    direct = {"url": URL, "role": "top secret"}
    body = wire(one(planner=planner, references=[local, direct, history], mask=local))
    assert (
        body["images"] == [URL] * 3
        and "role" not in str(body)
        and body["mask_url"] == URL
    )
    for ref in (
        {"url": "http://127.0.0.1"},
        {"url": "data:abc"},
        {**local, **direct},
        {"task_id": "past"},
        {**history, "task_id": "gone"},
    ):
        with pytest.raises(Invalid):
            one(planner=planner, references=[ref])
    for args in (
        {"mask": local, "markup": local},
        {"mask": local, "references": [direct]},
        {"mask": local},
    ):
        with pytest.raises(Invalid):
            one(planner=planner, **args)
    for route, m in REGISTRY.models.items():
        if route.provider != SEED:
            continue
        wire(one(route.model, references=[direct] * m.max_refs))
        with pytest.raises(Invalid):
            one(route.model, references=[direct] * (m.max_refs + 1))
    for suffix in ("", "-lowprice"):
        layer = NB + "3-layer-decomposition" + suffix
        args = {"model": layer, "prompt": None, "references": [direct]}
        assert "metadata" not in wire(one(**args))
        assert wire(one(**args, layers=["bg", "a", "b"], resolution="2k"))[
            "metadata"
        ] == {"resolution": "2K", "layers": ["bg", "a", "b"]}
        for bad in (
            {"size": "1:1"},
            {"layers": ["bg", "a", "b"], "num_layers": 4},
            {"num_layers": 7},
            {"n": 1},
            {"output_format": "png"},
        ):
            with pytest.raises(Invalid):
                one(**args, **bad)


def test_template_identity_and_preparation():
    asset = VerifiedAsset("sha256", "image/png", 8, 8)
    planner = Planner(
        R,
        render=lambda code, v: (v["color"] + " cup", 2),
        resolve_asset=lambda ref: asset,
    )
    args = {
        "model": G,
        "template_code": "item",
        "template_variables": {"color": "blue"},
        "references": [{"local_path": "D:/x.png"}],
    }
    quote = command(planner, "estimate_image_cost", {"request": args}).items[0].request
    request = (
        command(
            planner,
            "generate_image",
            {
                "request": dict(args, idempotency_key="k"),
                "wait": True,
                "timeout_seconds": 1,
            },
        )
        .items[0]
        .request
    )
    assert (
        quote == request
        and quote.prompt == "blue cup"
        and quote.template == ("item", 2)
    )
    with pytest.raises(Invalid, match="AUTHORIZATION_REQUIRED"):
        prepare(quote, {})
    a, b = [
        prepare(request, {"sha256": URL + q}) for q in ("?signature=a", "?signature=b")
    ]
    assert a.links != b.links and a.request.fingerprint == b.request.fingerprint
    assert wire(quote) == wire(request)
    assert replace(request, template=("item", 3)).fingerprint != request.fingerprint


def test_sibling():
    m = REGISTRY.models[Route(SEED, G)]
    new = replace(m, route=Route(SEED, "offline-new"))
    r = Router(R.configured, registry=Registry([*REGISTRY.models.values(), new]))
    example = model_info(r, "offline-new")["example"]
    req = command(Planner(r), "generate_image", example).items[0].request
    assert encode(new, prepare(req, {}))["model"] == "offline-new"
    assert r.resolve(bound=m.route) == m
    assert len(capabilities(r)["models"]) == 24 and len(capabilities(R)["models"]) == 23
    assert providers(r)["providers"][0]["model_count"] == 18


@pytest.mark.parametrize(
    "extra",
    [
        {"n": 3},
        {"size": "auto"},
        {"resolution": "2k"},
        {"quality": "medium"},
        {"output_format": "jpeg"},
        {"references": [{"url": URL}]},
        {"background": "auto"},
        {"enhance_prompt": True},
        {"model": G},
    ],
)
def test_double_scope(extra):
    args = {
        "model": "zhenzhen-image-g-v2.5-flare",
        "size": "1:1",
        "resolution": "1k",
        "quality": "low",
        "output_format": "png",
        "n": 2,
    }
    with pytest.raises(Invalid):
        one(**(args | extra))


def test_verified_double_requests():
    examples = ROOT / "refs/api-contracts"
    samples = {}
    for path in examples.glob("*/examples/a[1-5].json"):
        body = json.loads(path.read_text("utf8"))["request_body"]
        samples[body["model"]] = body
    assert len(samples) == 5
    for model in [*SCHEMAS, *BASE[T8]["models"]]:
        info = model_info(R, model)
        if model not in samples:
            assert info["max_enabled_n"] == 1 and "double_example" not in info
            continue
        sample = samples[model]
        req = info["double_example"]["request"] | {"prompt": sample["prompt"]}
        for op in ("generate_image", "estimate_image_cost"):
            planned = command(P, op, {"request": req})
            assert wire(planned.items[0].request) == sample
        for extra in (
            {"size": "1:1" if model == NB + "2-lite" else "16:9"},
            {"resolution": "2k"},
            {"n": 3},
            {"references": [{"url": URL}]},
            {"enhance_prompt": True},
            {"output_format": "jpeg"},
            {"quality": "high"},
        ):
            with pytest.raises(Invalid):
                command(P, "generate_image", {"request": req | extra})


def test_acceptance_scope():
    for model in BASE[T8]["models"]:
        assert "Compatibility only" in " ".join(model_info(R, model)["conditions"])
    for model in (G, G.replace("flare", "sunburst")):
        notes = " ".join(model_info(R, model)["conditions"])
        assert "SVG generation is unverified" in notes and "valid quote" in notes
    assert "SVG generation" not in " ".join(model_info(R, NB + "3")["conditions"])


def test_d1_lowprice_layers():
    mid = NB + "3-layer-decomposition-lowprice"
    info = model_info(R, mid)
    assert info["defaults"]["num_layers"] == 4
    notes = " ".join(info["conditions"])
    assert "num_layers=3 or 4" in notes and "timed out twice" in notes
    assert "timed out twice" not in " ".join(
        model_info(R, NB + "3-layer-decomposition")["conditions"]
    )
    path = ROOT / "refs/api-contracts/nano-banana-3-series/examples/d1.json"
    sample = json.loads(path.read_text("utf8"))["request_body"]
    request = one(
        mid, prompt=None, references=[{"url": URL}], num_layers=4, resolution="2k"
    )
    assert wire(request) == {**sample, "images": [URL]}
