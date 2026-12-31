"""P1 application contract tests. All I/O ports are deterministic spies."""

import json
from dataclasses import replace
from decimal import Decimal

import pytest
from jsonschema import Draft202012Validator
from test_planning import G, P, R, one

from zhenzhen_imagegen.application.costs import estimate
from zhenzhen_imagegen.application.planning import Planner, Previous
from zhenzhen_imagegen.domain.models import (
    SEED,
    T8,
    CostEstimate,
    Invalid,
    Money,
    WarningDetail,
)
from zhenzhen_imagegen.domain.policy import (
    PHASES,
    POLICY,
    Approval,
    EffectLevel,
    Scope,
    safe_retry,
)
from zhenzhen_imagegen.mcp_api.handlers import invoke
from zhenzhen_imagegen.mcp_api.requests import command, parse
from zhenzhen_imagegen.mcp_api.schemas.tools import TOOLS, schema
from zhenzhen_imagegen.mcp_api.views import failure, result, task_view

RAW = {"model": G, "prompt": "cup", "idempotency_key": "intent"}
ROW = {
    "task_id": "t1",
    "status": "queued",
    "provider": SEED,
    "token": "secret",
    "private": "secret",
}


class Spy:
    def runtime(self) -> dict:
        return {"status": "ready", "secret": "hidden"}

    def __init__(self):
        self.calls = []
        self.row: dict = ROW

    def quote(self, item):
        self.calls.append("quote")
        return CostEstimate("available", Money(Decimal("0.10"), "CNY"))

    async def admit(self, request):
        self.calls.append("admit")
        return ("b" if len(request.items) > 1 else None), [
            dict(self.row, task_id=f"t{i}") for i, _ in enumerate(request.items)
        ]

    async def wait(self, **filters):
        self.calls.append(filters)
        return False, [self.row]

    def lookup(self, **filters):
        self.calls.append(filters)
        return self.row

    def listing(self, **filters):
        self.calls.append(filters)
        return [self.row], None


@pytest.mark.asyncio
async def test_discovery_and_idempotency():
    spy = Spy()
    services = (await invoke(P, spy, "list_providers", {}))["data"]
    assert services["default_provider"] == SEED
    assert [
        (s["configured"], s["model_count"], s["supports_estimate"])
        for s in services["providers"]
    ] == [(True, 17, True), (True, 6, False)]
    assert len((await invoke(P, spy, "get_capabilities", {}))["data"]["models"]) == 23
    for provider in (None, SEED):
        info = await invoke(
            P, spy, "get_model_info", {"model": G, "provider": provider}
        )
        example = info["data"]["example"]
        Draft202012Validator(schema("generate_image")).validate(example)
        assert command(P, "generate_image", example).items[0].request.route.model == G
    assert not spy.calls
    old = one()
    planner = Planner(
        replace(R, default_provider=T8),
        lambda key: Previous("old", old.route, old.fingerprint, 2),
    )
    assert (
        command(
            planner,
            "generate_image",
            {"request": {"prompt": "cup", "idempotency_key": "intent"}},
        )
        .items[0]
        .reused_id
        == "old"
    )
    bad = await invoke(
        planner, spy, "generate_image", {"request": {**RAW, "prompt": "other"}}
    )
    assert bad["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    no_key = await invoke(
        Planner(replace(R, configured=frozenset())),
        spy,
        "generate_image",
        {"request": RAW},
    )
    assert no_key["error"]["code"] == "CONFIG_ERROR" and not spy.calls


@pytest.mark.asyncio
async def test_wait_and_queries():
    spy = Spy()
    first = await invoke(P, spy, "generate_image", {"request": RAW})
    assert (
        first["ok"] and first["data"]["status"] == "queued" and spy.calls == ["admit"]
    )
    assert first["data"]["next_action"] == {
        "tool": "get_task",
        "arguments": {"task_id": "t0"},
    }
    spy.calls.clear()
    args = {"requests": [RAW, dict(RAW, idempotency_key="second")], "wait": True}
    batch = await invoke(P, spy, "generate_batch", args)
    assert (
        batch["ok"]
        and batch["data"]["wait_timeout"]
        and not batch["data"]["wait_completed"]
    )
    assert spy.calls == [
        "quote",
        "quote",
        "admit",
        {"batch_id": "b", "timeout_seconds": 60, "return_when": "all"},
    ]
    for when in ("any", "all"):
        wait = await invoke(
            P,
            spy,
            "wait_image_tasks",
            {"task_ids": ["t"] * 20, "return_when": when, "timeout_seconds": 120},
        )
        assert wait["ok"] and spy.calls[-1]["return_when"] == when
    for args in (
        {},
        {"task_ids": []},
        {"task_ids": ["a"] * 21},
        {"batch_id": "b", "task_ids": ["a"]},
        {"batch_id": "b", "timeout_seconds": 121},
        {"batch_id": "b", "timeout_seconds": 0},
    ):
        with pytest.raises(Invalid):
            parse("wait_image_tasks", args)
    spy.row = dict(ROW, status="failed")
    found = await invoke(P, spy, "get_task", {"idempotency_key": "k"})
    assert (
        found["ok"]
        and not found["data"]["delivered"]
        and spy.calls[-1] == {"idempotency_key": "k"}
    )
    await invoke(P, spy, "list_tasks", {"provider": SEED, "batch_id": "b"})
    assert spy.calls[-1] == {"provider": SEED, "batch_id": "b"}


@pytest.mark.asyncio
async def test_input_errors():
    spy = Spy()
    for item in (
        dict(RAW, wait=True),
        dict(RAW, frame_count=20),
        dict(RAW, metadata={"token": "secret"}),
        dict(RAW, quality="secret"),
        dict(RAW, frame_count=True),
        dict(RAW, output_format="jpeg", background="transparent"),
    ):
        for tool, args, prefix in [
            (
                "generate_batch",
                {"requests": [dict(RAW, idempotency_key="other"), item]},
                "requests[1].",
            ),
            ("generate_image", {"request": item}, "request."),
        ]:
            out = await invoke(P, spy, tool, args)
            assert not out["ok"] and out["error"]["field"].startswith(prefix)
            assert "secret" not in str(out) and out["error"]["next_action"]
    for args in (
        RAW,
        {"request": RAW, "max_total_cost": {}},
        {"request": RAW, "wait": 1},
        {"request": RAW, "timeout_seconds": False},
    ):
        assert not (await invoke(P, spy, "generate_image", args))["ok"]
    for key in ("", "x" * 129, None):
        with pytest.raises(Invalid):
            command(P, "generate_image", {"request": dict(RAW, idempotency_key=key)})
    for key in ("a", "x" * 128):
        command(P, "generate_image", {"request": dict(RAW, idempotency_key=key)})
    with pytest.raises(Invalid):
        command(P, "generate_batch", {"requests": [RAW, RAW]})
    assert not spy.calls


@pytest.mark.asyncio
async def test_estimates():
    spy = Spy()
    args = {"requests": [{"model": G, "prompt": "cup"}] * 20}
    price = await invoke(P, spy, "estimate_batch_cost", args)
    assert (
        price["data"]["totals"] == [{"currency": "CNY", "amount": "2.00"}]
        and spy.calls == ["quote"] * 20
    )
    assert not (
        await invoke(
            P, spy, "estimate_batch_cost", {"requests": args["requests"] + [RAW]}
        )
    )["ok"]
    legacy = command(
        P,
        "estimate_image_cost",
        {"request": {"family": "flare", "width": 800, "height": 800, "prompt": "cup"}},
    ).items[0]
    item = command(P, "generate_image", {"request": RAW}).items[0]
    prices = iter(
        [
            CostEstimate(
                "available", Money(Decimal("0.12345678901234567890123456789"), "CNY")
            ),
            CostEstimate("available", Money(Decimal("0.01"), "USD")),
            CostEstimate("unavailable"),
            CostEstimate("failed"),
        ]
    )
    report = estimate(
        (legacy, replace(item, reused_id="old"), item, item, item, item),
        lambda _: next(prices),
    )
    assert [r["estimate_status"] for r in report["items"]] == [
        "unsupported",
        "not_requested",
        "available",
        "available",
        "unavailable",
        "failed",
    ]
    assert (
        not report["estimate_complete"]
        and report["unavailable_count"] == 3
        and report["estimated_count"] == 2
    )
    assert report["totals"] == [
        {"currency": "CNY", "amount": "0.12345678901234567890123456789"},
        {"currency": "USD", "amount": "0.01"},
    ]
    assert report["items"][0]["estimated_amount"] is None
    for currency, code in (
        ("USD", "BUDGET_CURRENCY_MISMATCH"),
        ("CNY", "BUDGET_EXCEEDED"),
    ):
        deny = await invoke(
            P,
            spy,
            "generate_batch",
            {
                "requests": [RAW],
                "max_total_cost": {"amount": "0.01", "currency": currency},
            },
        )
        assert (
            not deny["ok"]
            and deny["error"]["code"] == code
            and deny["error"]["generation_submitted"] is False
        )
    assert "admit" not in spy.calls


def test_security_and_diagnostics():
    assert TOOLS.keys() <= POLICY.keys() and len(PHASES) == 22
    assert POLICY["submit"].level == EffectLevel.SENSITIVE
    assert POLICY["disable_retention"].authorization != "confirm_exact"
    for attempt in range(1, 4):
        assert safe_retry("submit", attempt, proven_not_sent=True, unchanged=True) == (
            attempt < 3
        )
        assert not safe_retry("submit", attempt, proven_not_sent=False, unchanged=True)
    scope = Scope("t1", "submit", one().route, 1, "digest", ("a",), 1, None, "account")
    proof = Approval("p1", scope, 10)
    proof.verify(scope, 9, sent=False)
    for changed in [
        replace(scope, version=2),
        replace(scope, count=2),
        replace(scope, assets=()),
        replace(scope, action="upload"),
        replace(scope, request_digest="changed"),
    ]:
        with pytest.raises(Invalid):
            proof.verify(changed, 9, sent=False)
    with pytest.raises(Invalid, match="CREDENTIAL_IDENTITY_MISMATCH"):
        proof.verify(replace(scope, credential_identity="other"), 9, sent=False)
    with pytest.raises(Invalid):
        proof.verify(scope, 10, sent=False)
    with pytest.raises(Invalid):
        replace(proof, consumed_at=9).verify(scope, 9, sent=False)
    with pytest.raises(Invalid, match="SUBMISSION_UNKNOWN"):
        proof.verify(scope, 9, sent=None)
    err = failure(
        Invalid("task_id", (), "SUBMISSION_UNKNOWN"),
        "generation_submission",
        retryable=True,
        task_id="t",
    )["error"]
    assert (
        not err["retryable"]
        and not err["resubmit_allowed"]
        and err["generation_submitted"] is None
    )
    assert (
        err["suggested_action"]["tool"] == "get_task"
        and "禁止重发" in err["next_action"]
    )
    local = failure(
        Invalid("images", (), "ARTIFACT_UNAVAILABLE"),
        "artifact_download",
        cause="DOWNLOAD_TIMEOUT",
        retryable=True,
    )["error"]
    assert (
        local["phase"] == "materialization"
        and local["retryable"]
        and local["details"]["phase"] == "artifact_download"
    )
    assert local["cause"] == "DOWNLOAD_TIMEOUT" and not local["resubmit_allowed"]


def test_public_views():
    row = dict(
        ROW,
        authorization={
            "action": "submit",
            "required": True,
            "provider": SEED,
            "plan_token": "secret",
        },
        cost={"estimated_amount": "0.1", "credential": "secret"},
    )
    public = task_view(row)
    assert public["next_action"][
        "tool"
    ] == "recover_task" and "secret" not in json.dumps(public)
    assert task_view(dict(row, status="unknown"))["next_action"]["tool"] == "get_task"
    image = {"image_index": 0, "available": True, "url": "secret"}
    view = task_view(dict(ROW, status="succeeded", images=[image]))
    assert view["available"] and view["delivered"] and "secret" not in str(view)
    out = result(
        view,
        warnings=[WarningDetail("SIZE_MISMATCH", "size", (800, 1024), (796, 1024))],
    )
    assert out["warnings"] == [out["warning_details"][0]["code"]]
    assert task_view(dict(ROW, status="succeeded"))["available"] is False


@pytest.mark.asyncio
async def test_events_and_schema():
    spy = Spy()
    assert len(TOOLS) == 30
    for tool in TOOLS:
        data = schema(tool)
        Draft202012Validator.check_schema(data)
        assert "oneOf" not in str(data)
        for obj in (data, *data.get("$defs", {}).values()):
            assert all(p.get("description") for p in obj.get("properties", {}).values())
    assert "events" not in (await invoke(P, spy, "get_task", {"task_id": "a"}))["data"]
    assert task_view(ROW, include_events=True)["events_missing"]
    spy.row = dict(
        ROW,
        events=[
            {"timestamp": "t", "event_id": i, "payload": "secret"} for i in range(101)
        ],
    )
    for limit in (1, 20, 100):
        args = {"task_id": "a", "include_events": True}
        if limit != 20:
            args.update(event_limit=limit)
        data = (await invoke(P, spy, "get_task", args))["data"]
        assert (
            len(data["events"]) == limit
            and data["events"][0]["event_id"] == 100
            and data["events_truncated"]
        )
        assert "secret" not in str(data)
    for n in (0, 101, True):
        with pytest.raises(Invalid):
            parse("get_task", {"task_id": "a", "event_limit": n})


@pytest.mark.asyncio
async def test_output_boundary():
    from zhenzhen_imagegen.mcp_api.views import RECOVERY, export_batch_view

    spy = Spy()
    assert (await invoke(P, spy, "get_runtime_status", {}))["data"] == {
        "status": "ready"
    }
    for cause in RECOVERY:
        e = failure(
            Invalid("images", (), "ARTIFACT_UNAVAILABLE"),
            "artifact_validation",
            cause=cause,
            task_id="t1",
        )["error"]
        assert (
            e["phase"] == "materialization" and e["cause"] == cause and e["next_action"]
        )
        assert e["suggested_action"]["tool"] == "get_task" and not e["resubmit_allowed"]
    group = {
        "task_id": "t",
        "artifact_type": "layer_group",
        "layer_count": 3,
        "status": "recovery_pending",
        "images": [
            {
                "image_index": 0,
                "available": True,
                "z_index": 9,
                "is_background": True,
                "inline": "secret",
            }
        ],
        "delivery": {
            "expected_count": 3,
            "available_count": 1,
            "complete": False,
            "token": "secret",
        },
    }
    public = task_view(group)
    assert (
        public["available"]
        and not public["delivered"]
        and not public["delivery"]["complete"]
    )
    assert public["images"][0]["z_index"] == 9 and "secret" not in str(public)
    exported = export_batch_view(
        [{"local_path": "D:/a.png", "token": "secret"}, {"error_category": "NOT_FOUND"}]
    )
    assert not exported["complete"] and "secret" not in str(exported)
    mismatch = result(
        public,
        warnings=(WarningDetail("SIZE_MISMATCH", "size", (800, 1024), (796, 1024)),),
    )
    assert mismatch["warning_details"][0]["delta"] == [-4, 0]
    assert (
        failure(Invalid("provider", (), "CREDENTIAL_IDENTITY_MISMATCH"))["error"][
            "details"
        ]["action"]
        == "restore_original_credential"
    )
