"""Injected transports only. No provider/network dependency."""

import pytest
from test_planning import NB, G, R, one

from zhenzhen_imagegen.application.planning import prepare
from zhenzhen_imagegen.domain.models import T8, Invalid
from zhenzhen_imagegen.providers.aiT8starOrg.client import Client as Legacy
from zhenzhen_imagegen.providers.apiSeedanceNz.client import Client, receipt, snapshot
from zhenzhen_imagegen.providers.contracts import (
    Artifact,
    QueryContext,
    ResultManifest,
    SubmissionContext,
)

MODEL = R.resolve(model=G)
CTX = SubmissionContext(100, "identity", "intent")


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"task_id": 5},
        {"id": ""},
        {"id": "a", "task_id": "b"},
        {"id": "a", "model": "other"},
        {"id": "a", "status": "mystery"},
        {"id": "a", "error": "bad"},
    ],
)
def test_unknown_submission(body):
    r = receipt(MODEL, 200, body)
    assert r.error == "SUBMISSION_UNKNOWN" and not r.safe_retry


@pytest.mark.parametrize(
    "data", [{}, {"status": 5}, {"task_id": "other", "status": "SUCCESS"}]
)
def test_query_invalid(data):
    with pytest.raises(Invalid, match="RESPONSE_INVALID"):
        snapshot(MODEL, "a", {"data": data})


@pytest.mark.asyncio
async def test_distinct_ports():
    sent = []

    async def send(op, params, context):
        sent.append((op, params))
        if op == "query":
            return 200, {
                "data": {
                    "status": "SUCCESS",
                    "result_url": "https://example.org/secret",
                    "private": "hidden",
                }
            }
        return 200, {"task_id": "abc", "future_field": "hidden"}

    client = Client(MODEL, send)
    r = await client.submit(prepare(one(), {}), CTX)
    assert sent == [("submit", {"model": G, "prompt": "cup"})]
    assert (
        r.outcome == "accepted"
        and r.remote_task_id == "abc"
        and "hidden" not in repr(r)
    )
    q = await client.query("abc", QueryContext(100, "identity"))
    assert (
        q.status == "completed"
        and q.result
        and q.result.complete
        and "secret" not in repr(q)
    )
    for raw, expected in [
        ("FAILURE", "failed"),
        ("completed", "completed"),
        ("IN_PROGRESS", "running"),
        ("SUBMITTED", "pending"),
        ("unexpected", "unknown"),
    ]:
        assert snapshot(MODEL, "a", {"data": {"status": raw}}).status == expected
    assert (
        snapshot(
            R.resolve(model=NB + "3"), "a", {"data": {"status": "completed"}}
        ).status
        == "unknown"
    )
    partial = snapshot(MODEL, "a", {"data": {"status": "SUCCESS"}}).result
    assert partial and not partial.complete

    async def legacy(snapshot, context):
        assert snapshot["provider"] == "t8-star" and "idempotency_key" not in snapshot
        return 200, ResultManifest(
            "single_image", 1, (Artifact(0, "inline", "secret"),)
        )

    t = prepare(one("gpt-image-2.6-flare", size="800x800"), {})
    completed = await Legacy(legacy).submit(t, CTX)
    assert completed.provider == T8 and completed.outcome == "completed"
    with pytest.raises(Invalid):
        await client.submit(t, CTX)
    with pytest.raises(Invalid):
        await Legacy(legacy).submit(prepare(one(), {}), CTX)

    async def lost(*args):
        raise TimeoutError

    assert (
        await Client(MODEL, lost).submit(prepare(one(), {}), CTX)
    ).error == "SUBMISSION_UNKNOWN"
    assert (await Legacy(lost).submit(t, CTX)).error == "SUBMISSION_UNKNOWN"
    assert receipt(MODEL, 503, {}).outcome == "unknown"
    assert receipt(MODEL, 400, {}).outcome == "rejected"
