"""P1 handlers. Only the injected application ports may observe or change state."""

from typing import Protocol

from ..application.costs import enforce, estimate
from ..application.discovery import capabilities, model_info, providers
from ..application.planning import Intent, Planner
from ..domain.models import CostEstimate, Invalid, WarningDetail
from .requests import Command, command, parse
from .schemas.tools import action
from .views import failure, result, runtime_view, task_view


class Ports(Protocol):
    def runtime(self) -> dict: ...
    def quote(self, item: Intent) -> CostEstimate: ...
    async def admit(self, request: Command) -> tuple[str | None, list[dict]]: ...
    async def wait(self, **filters) -> tuple[bool, list[dict]]: ...
    def lookup(self, **filters) -> dict: ...
    def listing(self, **filters) -> tuple[list[dict], str | None]: ...


def wait_view(rows: list[dict], done: bool) -> dict:
    return {
        "wait_completed": done,
        "wait_timeout": not done,
        "tasks": [task_view(r) for r in rows],
    }


async def invoke(planner: Planner, ports: Ports, tool: str, arguments: dict) -> dict:
    """Execute one discovery, planning or task operation. Never retry admission."""
    try:
        router = planner.router
        if tool in (
            "generate_image",
            "generate_batch",
            "estimate_image_cost",
            "estimate_batch_cost",
        ):
            cmd = command(planner, tool, arguments)
            batch = tool in ("generate_batch", "estimate_batch_cost")
            quoting = tool.startswith("estimate")
            warnings = [w for item in cmd.items for w in item.request.warnings]
            if quoting or batch or any(i.request.max_cost for i in cmd.items):
                prices = estimate(cmd.items, ports.quote)
                if prices["unavailable_count"]:
                    warnings.append(
                        WarningDetail(
                            "ESTIMATE_PARTIAL"
                            if prices["estimated_count"]
                            else "ESTIMATE_UNAVAILABLE",
                            "requests" if batch else "request",
                        )
                    )
                if quoting:
                    return result(
                        prices if batch else prices["items"][0], warnings=warnings
                    )
                enforce(cmd.items, prices, cmd.max_total_cost)
            batch_id, rows = await ports.admit(cmd)
            done = None
            if cmd.wait:
                target = (
                    {"batch_id": batch_id}
                    if batch_id
                    else {"task_ids": [r["task_id"] for r in rows]}
                )
                done, updated = await ports.wait(
                    **target, timeout_seconds=cmd.timeout_seconds, return_when="all"
                )
                by_id = {r["task_id"]: r for r in updated}
                rows = [by_id.get(r["task_id"], r) for r in rows]
            if batch:
                data = {
                    "batch_id": batch_id,
                    "items": [
                        {
                            "input_index": i,
                            "reused": bool(item.reused_id),
                            "task": task_view(row),
                        }
                        for i, (item, row) in enumerate(
                            zip(cmd.items, rows, strict=True)
                        )
                    ],
                }
                data["succeeded_count"] = sum(r["status"] == "succeeded" for r in rows)
                data["failed_count"] = sum(
                    r["status"] in ("failed", "cancelled", "expired", "closed")
                    for r in rows
                )
                data["unresolved_count"] = (
                    len(rows) - data["succeeded_count"] - data["failed_count"]
                )
                if batch_id and any(
                    r["status"] in ("running", "queued", "submitting") for r in rows
                ):
                    data["next_action"] = action("wait_image_tasks", batch_id=batch_id)
            else:
                data = task_view(rows[0])
            if done is not None:
                data.update(wait_completed=done, wait_timeout=not done)
            return result(data, warnings=warnings)
        args = parse(tool, arguments)
        if tool == "get_runtime_status":
            return result(runtime_view(ports.runtime()))
        if tool == "list_providers":
            return result(providers(router))
        if tool == "get_capabilities":
            return result(capabilities(router, **args))
        if tool == "get_model_info":
            return result(model_info(router, **args))
        if tool == "get_task":
            events = args.pop("include_events", False)
            limit = args.pop("event_limit", 20)
            return result(
                task_view(
                    ports.lookup(**args), include_events=events, event_limit=limit
                )
            )
        if tool == "list_tasks":
            rows, cursor = ports.listing(**args)
            return result(
                {"items": [task_view(r) for r in rows], "next_cursor": cursor}
            )
        if tool == "wait_image_tasks":
            done, rows = await ports.wait(
                **{"timeout_seconds": 60, "return_when": "all", **args}
            )
            return result(wait_view(rows, done))
        raise Invalid("tool")
    except Invalid as exc:
        phase = (
            "generation_submission"
            if exc.code == "SUBMISSION_UNKNOWN"
            else "cost_estimation"
            if exc.code.startswith(("BUDGET", "ESTIMATE"))
            else "validation"
        )
        return failure(exc, phase)
