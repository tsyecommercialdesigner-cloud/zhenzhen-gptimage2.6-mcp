"""Fixtures shared by the migration and resume implementation stages."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from test_planning import P

from zhenzhen_imagegen.domain.models import T8, Invalid
from zhenzhen_imagegen.mcp_api.requests import command, parse
from zhenzhen_imagegen.mcp_api.views import task_view
from zhenzhen_imagegen.repository.authorization import AuthorizationRecord

F = json.loads(
    (Path(__file__).parents[1] / "fixtures/contracts/resume.json").read_text("utf8")
)


def test_pending_approval_consumption():
    base = F["pending"]
    pending = AuthorizationRecord.decode(base)
    assert pending.encode() == base
    with pytest.raises(Invalid):
        pending.grant()
    active = AuthorizationRecord.decode(base | F["approved"])
    now = F["consumed"]["consumed_at"]
    approved = active.grant()
    approved.verify(active.scope, now, sent=False)
    for change in (
        F["rotated"],
        {"credential_identity": ""},
        {"version": 5},
        {"action": "release_unresolved_slot"},
    ):
        with pytest.raises(Invalid):
            approved.verify(replace(active.scope, **change), now, sent=False)
    with pytest.raises(Invalid, match=F["unknown_delivery"]["error"]):
        approved.verify(active.scope, now, sent=F["unknown_delivery"]["sent"])
    consumed = AuthorizationRecord.decode(base | F["approved"] | F["consumed"])
    with pytest.raises(Invalid):
        consumed.grant().verify(active.scope, now, sent=False)
    for change in (
        F["consumed"],
        {"schema_version": 2},
        {"generation_count": True},
        {"currency": None},
        {"assets_json": "{}"},
        {"credential_identity": None},
    ):
        with pytest.raises(Invalid):
            AuthorizationRecord.decode(base | change)


def test_resume_public_projection():
    args = parse("get_task", F["get_task"])
    view = task_view(
        {
            **args,
            "status": "queued",
            "authorization": {**F["pending"], "required": True, "reference_count": 1},
        }
    )
    assert view["next_action"] == {
        "tool": "recover_task",
        "arguments": parse("recover_task", F["recover_task"]),
    }
    assert (
        not view["resubmit_allowed"]
        and "credential_identity" not in str(view)
        and "request_digest" not in str(view)
    )
    assert (
        command(P, "generate_image", {"request": F["legacy"]})
        .items[0]
        .request.route.provider
        == T8
    )
