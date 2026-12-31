"""Saved intent and tool example compatibility checks."""

import json
from dataclasses import FrozenInstanceError

import pytest
from jsonschema import Draft202012Validator
from test_planning import G, P, R

from zhenzhen_gptimage.generation.contracts import ErrorDetail, Result, TaskView
from zhenzhen_imagegen.application.planning import Planner, Previous
from zhenzhen_imagegen.domain.models import T8, Invalid, VerifiedAsset
from zhenzhen_imagegen.mcp_api.requests import command, parse
from zhenzhen_imagegen.mcp_api.schemas.examples import EXAMPLES
from zhenzhen_imagegen.mcp_api.schemas.tools import TOOLS, schema
from zhenzhen_imagegen.mcp_api.views import failure, result, task_view


def test_examples():
    assert EXAMPLES.keys() == TOOLS.keys()
    for name in TOOLS:
        spec = schema(name)
        for example in spec["examples"]:
            Draft202012Validator(spec).validate(example)
            assert parse(name, example) == example
            if name.startswith(("estimate", "generate")):
                command(P, name, example)


@pytest.mark.parametrize("legacy", [True, False])
def test_replay_before_files(legacy):
    args = {
        "template_code": "cup",
        "template_variables": {"color": "blue"},
        "references": [{"local_path": "D:/img.png"}],
        "idempotency_key": "stable",
    }
    args.update(
        {"family": "flare", "width": 800, "height": 800} if legacy else {"model": G}
    )
    planner = Planner(
        R,
        render=lambda code, values: (values["color"], 2),
        resolve_asset=lambda ref: VerifiedAsset("original"),
    )
    original = command(planner, "generate_image", {"request": args}).items[0]
    snap = original.request
    old = Previous(
        "t1",
        snap.route,
        snap.fingerprint,
        snap.digest_version,
        snap,
        original.input_digest,
    )

    def forbidden(*args):
        raise AssertionError("no mutable input on replay")

    replay = Planner(R, lookup=lambda k: old, render=forbidden, resolve_asset=forbidden)
    item = command(replay, "generate_image", {"request": args}).items[0]
    assert item.request is snap and item.reused_id == "t1"
    with pytest.raises(FrozenInstanceError):
        name = "identity"
        setattr(item.request.references[0], name, "x")
    with pytest.raises(Invalid, match="IDEMPOTENCY_CONFLICT"):
        command(
            replay, "generate_image", {"request": dict(args, template_code="other")}
        )
    if legacy:
        req = item.prepared({})
        assert req.request.route.provider == T8 and not req.links


def test_direct_links():
    url = "https://example.org/test?sig=secret"
    args = {
        "model": G,
        "prompt": "cup",
        "references": [{"url": url, "role": "local only"}] * 2,
    }
    item = command(P, "estimate_image_cost", {"request": args}).items[0]
    prepared = item.prepared({})
    assert prepared.links == (url, url) and "secret" not in repr(prepared) + repr(item)
    assert "local only" not in item.request.options_json


def test_legacy_reader():
    old = TaskView(
        task_id="t",
        idempotency_key="key",
        status="succeeded",
        resolved_model="gpt-image-2.6-flare",
        channel="images",
        width=800,
        height=800,
        created_at="x",
        deadline_at="x",
        attempt_count=1,
        images=[],
        allowed_actions=[],
    )
    raw = Result[TaskView](ok=True, data=old).model_dump(mode="json")
    assert task_view(raw["data"])["delivered"]
    error = failure(Invalid("prompt"))
    assert isinstance(error["error"]["next_action"], str)
    assert ErrorDetail.model_validate_json(
        json.dumps(
            {k: v for k, v in error["error"].items() if k in ErrorDetail.model_fields}
        )
    )
    assert json.loads(json.dumps(result(task_view(raw["data"]))))["ok"]
