"""Translate validated MCP inputs into pure planning calls."""

from dataclasses import dataclass
from decimal import Decimal

from pydantic import ValidationError

from ..application.planning import Intent, Planner
from ..domain.models import Invalid, Money
from .legacy import LegacyRequestAdapter
from .schemas.tools import TOOLS


@dataclass(frozen=True, slots=True)
class Command:
    items: tuple[Intent, ...]
    wait: bool
    timeout_seconds: int
    max_total_cost: Money | None


def parse(tool: str, arguments: dict) -> dict:
    if tool not in TOOLS:
        raise Invalid("tool")
    try:
        return (
            TOOLS[tool]
            .model_validate(arguments)
            .model_dump(exclude_none=True, exclude_unset=True)
        )
    except ValidationError as exc:
        error = exc.errors(include_input=False)[0]
        path = ""
        for piece in error["loc"]:
            if isinstance(piece, int):
                path += f"[{piece}]"
            elif (
                error["type"] == "extra_forbidden"
                and piece == error["loc"][-1]
                and (
                    not piece.isidentifier()
                    or len(piece) > 48
                    or piece.startswith(("sk_", "Bearer"))
                )
            ):
                path += ".extra"
            else:
                path += ("." if path else "") + piece
        limits = error.get("ctx", {})
        allowed = tuple(
            f"{k}={limits[k]}"
            for k in ("ge", "le", "min_length", "max_length", "multiple_of", "expected")
            if k in limits
        )
        raise Invalid(path or tool, allowed) from None


def command(planner: Planner, tool: str, arguments: dict) -> Command:
    parsed = parse(tool, arguments)
    batch = "requests" in parsed
    inputs = parsed["requests"] if batch else [parsed["request"]]
    items = []
    keys = set()
    for i, raw in enumerate(inputs):
        prefix = f"requests[{i}]" if batch else "request"
        try:
            key = raw.get("idempotency_key")
            if key and key in keys:
                raise Invalid("idempotency_key")
            if key:
                keys.add(key)
            items.append(planner.plan(raw, legacy=LegacyRequestAdapter.matches(raw)))
        except Invalid as exc:
            raise Invalid(prefix + "." + exc.field, exc.allowed, exc.code) from None
    cap = parsed.get("max_total_cost")
    legacy = all(i.request.digest_version == 1 for i in items)
    return Command(
        tuple(items),
        parsed.get("wait", legacy and tool.startswith("generate")),
        parsed.get("timeout_seconds", 60),
        Money(Decimal(cap["amount"]), cap["currency"]) if cap else None,
    )
