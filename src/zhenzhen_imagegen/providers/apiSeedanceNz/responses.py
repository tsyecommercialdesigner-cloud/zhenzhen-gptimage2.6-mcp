"""Parse only documented receipt, cost and image paths."""

from dataclasses import replace
from decimal import Decimal

from ...domain.models import SEED, CostEstimate, Invalid, Money
from ..contracts import (
    Artifact,
    RemoteTaskSnapshot,
    ResultManifest,
    State,
    SubmissionReceipt,
)
from ..errors import unknown
from ..links import public_link
from ..network import Reply, valid_id


def url(value):
    if not isinstance(value, str):
        return None
    try:
        return public_link(value)
    except Invalid:
        return None


def money(data):
    if not isinstance(data, dict):
        return None
    currency = data.get("currency")
    # This provider also returns the yuan symbol for its CNY prices.
    if currency == "¥":
        currency = "CNY"
    if (
        not isinstance(currency, str)
        or not currency.isascii()
        or not currency.isalpha()
        or len(currency) > 12
    ):
        return None
    try:
        amount = Decimal(str(data.get("amount")))
        if (
            amount.is_finite()
            and 0 <= amount
            and abs(amount.adjusted()) < 64
            and len(amount.as_tuple().digits) < 128
        ):
            return Money(amount, currency)
    except ArithmeticError:
        pass
    return None


def price(doc):
    if doc.get("estimate_available") is False:
        return CostEstimate("unavailable")
    value = money(doc)
    if not value or doc.get("estimate_available") is not True:
        raise Invalid("estimate", (), "INVALID_PROVIDER_RESPONSE")
    bounds = doc.get("range")
    pair = None
    if isinstance(bounds, dict):
        low, high = (
            money({"amount": bounds.get(k), "currency": value.currency})
            for k in ("low", "high")
        )
        if low and high and low.amount <= high.amount:
            pair = (str(low.amount), str(high.amount))

    def label(key):
        v = doc.get(key)
        return (
            v
            if isinstance(v, str) and v.replace("_", "").isalnum() and len(v) < 40
            else None
        )

    flag = doc.get("approximate")
    return CostEstimate(
        "available",
        value,
        flag if type(flag) is bool else None,
        label("confidence"),
        label("basis"),
        pair,
    )


def accepted(model, reply: Reply):
    doc = reply.body
    ids = ([reply.header] if reply.header else []) + [
        doc[k] for k in ("task_id", "id") if k in doc
    ]
    if ids:
        if (
            not all(valid_id(i) and i == ids[0] for i in ids)
            or doc.get("model", model.route.model) != model.route.model
            or doc.get("status", "queued") != "queued"
            or doc.get("error")
        ):
            return replace(unknown(SEED), cause="CONFLICTING_RECEIPT")
        if reply.status == 200 or reply.header:
            return SubmissionReceipt(
                "accepted",
                SEED,
                ids[0],
                "queued",
                http_status=reply.status,
                enhancement_quota=reply.quota,
            )
    error = doc.get("error", doc)
    code = error.get("code") if isinstance(error, dict) else error
    if reply.status in (400, 401, 403, 422) or (
        reply.status in (502, 504)
        and code in ("prompt_enhancement_failed", "prompt_enhancement_timeout")
    ):
        reason = (
            code.upper()
            if code
            in (
                "invalid_max_cost",
                "estimate_exceeds_max_cost",
                "estimate_unavailable",
                "prompt_enhancement_failed",
                "prompt_enhancement_timeout",
            )
            else "PROVIDER_REJECTED"
        )
        return SubmissionReceipt(
            "rejected",
            SEED,
            error=reason,
            http_status=reply.status,
            enhancement_quota=reply.quota,
        )
    return replace(
        unknown(SEED),
        http_status=reply.status,
        retry_after=reply.retry_after,
        enhancement_quota=reply.quota,
    )


def result(data, kind, expected):
    nested = data.get("data")
    content = nested.get("content") if isinstance(nested, dict) else None
    if not isinstance(content, dict):
        content = {}
    if kind == "image_group":
        links = content.get("image_urls")
        files = []
        if (
            expected == 2
            and "layers" not in content
            and isinstance(links, list)
            and len(links) <= expected
        ):
            for index, raw in enumerate(links):
                link = url(raw)
                if link and all(a.source != link for a in files):
                    files.append(Artifact(index, "url", link))
        return ResultManifest(kind, expected, tuple(files))
    if kind == "layer_group":
        links = content.get("image_urls")
        layers = content.get("layers")
        files = []
        if (
            isinstance(links, list)
            and isinstance(layers, list)
            and 3 <= expected <= 6
            and len(links) <= expected
            and len(layers) <= expected
        ):
            for i, (entry, link) in enumerate(zip(layers, links, strict=False)):
                if (
                    not isinstance(entry, dict)
                    or not url(link)
                    or link != entry.get("url")
                    or type(entry.get("zindex")) is not int
                    or any(
                        a.z_index is not None and a.z_index >= entry["zindex"]
                        for a in files
                    )
                    or link in links[:i]
                ):
                    continue
                files.append(Artifact(i, "url", link, entry["zindex"], i == 0))
        return ResultManifest("layer_group", expected, tuple(files))
    main = url(data.get("result_url"))
    backup = url(content.get("image_url"))
    link = main or backup
    warnings = ("RESULT_URL_DIFFERENCE",) if main and backup and main != backup else ()
    return ResultManifest(
        kind, expected, (Artifact(0, "url", link),) if link else (), warnings
    )


def snapshot(model, remote_id, body, kind="single_image", expected=1, prior=None):
    data = body.get("data") if isinstance(body, dict) else None
    if (
        not isinstance(data, dict)
        or data.get("task_id", remote_id) != remote_id
        or (
            data.get("id", remote_id) != remote_id
            and not (type(data["id"]) is int and data.get("task_id") == remote_id)
        )
        or not isinstance(data.get("status"), str)
    ):
        raise Invalid("response", (), "RESPONSE_INVALID")
    raw = data["status"]
    states: dict[str, State] = {
        "NOT_START": "pending",
        "SUBMITTED": "pending",
        "IN_PROGRESS": "running",
        "SUCCESS": "completed",
        "FAILURE": "failed",
    }
    if model.encoder != "nano_banana_3":
        states.update(completed="completed", failed="failed")
    state = states.get(raw, "unknown")
    if (
        prior in ("completed", "failed")
        and state != prior
        or prior == "running"
        and state == "pending"
    ):
        raise Invalid("status", (), "STALE_RESPONSE")
    value = money(data.get("usage"))
    usage = (
        (("amount", format(value.amount, "f")), ("currency", value.currency))
        if value
        else ()
    )
    if "decompose" in model.supported_operations:
        kind = "layer_group"
    manifest = result(data, kind, expected) if state == "completed" else None
    error = None
    if state == "unknown":
        error = "RESPONSE_INVALID"
    elif state == "failed":
        reason = data.get("fail_reason")
        error = (
            "REMOTE_GENERATION_TIMEOUT"
            if isinstance(reason, str)
            and reason.startswith("The generation service timed out.")
            else "REMOTE_FAILED"
        )
    return RemoteTaskSnapshot(
        SEED,
        remote_id,
        state,
        raw,
        manifest,
        usage,
        error=error,
    )
