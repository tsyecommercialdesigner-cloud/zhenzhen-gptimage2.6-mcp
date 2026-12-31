"""Quote only new intents. No admission or upload capability is passed here."""

from collections.abc import Callable
from decimal import Decimal, localcontext

from ..domain.models import T8, CostEstimate, Invalid, Money
from .planning import Intent


def estimate(
    items: tuple[Intent, ...], quote: Callable[[Intent], CostEstimate]
) -> dict:
    if not 1 <= len(items) <= 20:
        raise Invalid("requests")
    rows = []
    totals: dict[str, Decimal] = {}
    missing = estimated = 0
    for index, item in enumerate(items):
        if item.reused_id:
            value = CostEstimate("not_requested")
        elif item.request.route.provider == T8:
            value = CostEstimate("unsupported")
        else:
            value = quote(item)
        price = value.price
        if price:
            estimated += 1
            current = totals.get(price.currency, Decimal(0))
            with localcontext() as ctx:
                ctx.prec = (
                    max(current.adjusted(), price.amount.adjusted(), 0)
                    + max(
                        -int(current.as_tuple().exponent),
                        -int(price.amount.as_tuple().exponent),
                        0,
                    )
                    + 3
                )
                totals[price.currency] = current + price.amount
        elif not item.reused_id:
            missing += 1
        rows.append(
            {
                "input_index": index,
                "reused": bool(item.reused_id),
                "estimate_status": value.estimate_status,
                "estimated_amount": format(price.amount, "f") if price else None,
                "currency": price.currency if price else None,
            }
        )
    return {
        "task_count": len(items),
        "estimated_count": estimated,
        "unavailable_count": missing,
        "estimate_complete": missing == 0,
        "totals": [
            {"currency": c, "amount": format(v, "f")} for c, v in totals.items()
        ],
        "items": rows,
    }


def enforce(items: tuple[Intent, ...], report: dict, maximum: Money | None) -> None:
    for item, row in zip(items, report["items"], strict=True):
        cap = item.request.max_cost
        if item.reused_id or not cap:
            continue
        if row["estimated_amount"] is None:
            raise Invalid("max_cost", (), "ESTIMATE_" + row["estimate_status"].upper())
        if cap.currency != row["currency"]:
            raise Invalid("max_cost", (), "BUDGET_CURRENCY_MISMATCH")
        if Decimal(row["estimated_amount"]) > cap.amount:
            raise Invalid("max_cost", (), "BUDGET_EXCEEDED")
    if maximum and not report["estimate_complete"]:
        raise Invalid("max_total_cost", (), "ESTIMATE_UNAVAILABLE")
    if maximum and any(t["currency"] != maximum.currency for t in report["totals"]):
        raise Invalid("max_total_cost", (), "BUDGET_CURRENCY_MISMATCH")
    if maximum and any(Decimal(t["amount"]) > maximum.amount for t in report["totals"]):
        raise Invalid("max_total_cost", (), "BUDGET_EXCEEDED")
