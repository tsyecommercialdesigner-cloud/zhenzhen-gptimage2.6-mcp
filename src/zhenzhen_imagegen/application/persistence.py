"""Map planner evidence into durable facts; transient links never enter snapshots."""

import json
from dataclasses import asdict
from decimal import Decimal

from ..domain.models import (
    CostEstimate,
    Invalid,
    Money,
    Route,
    VerifiedAsset,
    WarningDetail,
)
from ..generation.snapshot import NormalizedGenerationRequest
from ..repository import protected
from ..repository.admission import Intent as StoredIntent
from ..repository.admission import lookup
from .planning import Intent, Previous


def freeze(
    item: Intent,
    credential: str,
    contract: str,
    *,
    estimate: CostEstimate | None = None,
) -> StoredIntent:
    x = item.request
    if not item.key or not item.input_digest:
        raise Invalid("idempotency_key")
    from ..domain.resources import validate_inputs

    if not item.reused_id:
        validate_inputs(x)
    data = asdict(x)
    if x.max_cost:
        data["max_cost"]["amount"] = str(x.max_cost.amount)
    opts = json.loads(x.options_json)
    fmt = opts.get("output_format")
    op = {"gif": "animated_gif", "svg": "vector_svg"}.get(
        fmt,
        {
            "generate": "text_to_image",
            "edit": "image_to_image",
            "decompose": "layer_decomposition",
        }[x.operation],
    )
    links = dict(item.direct_links)
    protected_links = []
    for i, asset in enumerate(x.references):
        if asset.identity in links:
            try:
                cipher = protected.protect(
                    links[asset.identity].encode(),
                    protected.entropy((item.key, i, asset.identity)),
                )
            except protected.Unavailable:
                # Continue with the request's in-memory link only.
                continue
            protected_links.append((i, asset.identity, cipher))
    return StoredIntent(
        item.key,
        item.input_digest,
        x.fingerprint,
        json.dumps({"version": 1, "request": data}, sort_keys=True),
        credential,
        x.route,
        contract,
        x.route.provider,
        x.route.model,
        op,
        opts.get("execution_mode", "async"),
        digest_version=x.digest_version,
        channel=opts.get("channel"),
        family=opts.get("family"),
        output_format=fmt,
        requested_size=opts.get("size"),
        width=opts.get("width"),
        height=opts.get("height"),
        resolution=opts.get("resolution"),
        expected_count=(
            len(opts["layers"]) if "layers" in opts else opts.get("num_layers", 4)
        )
        if x.operation == "decompose"
        else opts.get("n", 1),
        maximum=x.max_cost,
        public_links=tuple(protected_links),
        estimate=estimate or CostEstimate("not_requested"),
    )


def previous(db, key: str) -> Previous | None:
    row = lookup(db, key)
    if not row:
        return None
    route = Route(row["provider"], row["resolved_model"])
    doc = json.loads(row["snapshot_json"])
    if "request" not in doc and row["digest_version"] == 1:
        # v1-v4 stored the rendered prompt and content hashes. Never reopen
        # template or asset paths to satisfy an already accepted local key.
        if (
            doc.get("resolved_model") != route.model
            or doc.get("input_digest") != row["input_digest"]
            or doc.get("resolved_digest") != row["resolved_digest"]
            or not doc.get("prompt")
        ):
            raise Invalid("idempotency_key", (), "IDEMPOTENCY_CONFLICT")
        references = tuple(VerifiedAsset(v) for v in doc.get("reference_hashes", []))
        options = {
            k: doc[k]
            for k in (
                "channel",
                "width",
                "height",
                "execution_mode",
                "size",
                "output_format",
                "size_policy",
                "frame_count",
                "frame_duration_ms",
                "svg_model",
                "svg_reasoning_effort",
            )
            if doc.get(k) is not None
        }
        options.setdefault("execution_mode", "sync")
        template = (
            (doc["template_code"], doc["template_version"])
            if doc.get("template_code")
            else None
        )
        original = NormalizedGenerationRequest(
            route,
            "edit" if references else "generate",
            doc["prompt"],
            json.dumps(options, sort_keys=True),
            references,
            None,
            template,
            None,
            (WarningDetail("LEGACY_ARGUMENTS", "family"),),
            row["input_digest"],
        )
        return Previous(
            row["task_id"], route, row["input_digest"], 1, original, row["input_digest"]
        )
    try:
        if row["snapshot_version"] != 1 or doc["version"] != 1:
            raise ValueError
        x = doc["request"]
        price = x["max_cost"]
        overlay = x["overlay"]
        warnings = tuple(
            WarningDetail(
                w["code"],
                w["field"],
                tuple(w["requested"]) if w["requested"] else None,
                tuple(w["actual"]) if w["actual"] else None,
            )
            for w in x["warnings"]
        )
        snap = NormalizedGenerationRequest(
            Route(**x["route"]),
            x["operation"],
            x["prompt"],
            x["options_json"],
            tuple(VerifiedAsset(**v) for v in x["references"]),
            (overlay[0], VerifiedAsset(**overlay[1])) if overlay else None,
            tuple(x["template"]) if x["template"] else None,
            Money(Decimal(price["amount"]), price["currency"]) if price else None,
            warnings,
            x["legacy_digest"],
        )
        if (
            snap.route != route
            or row["resolved_digest"] != snap.fingerprint
            or snap.digest_version != row["digest_version"]
        ):
            raise ValueError
    except (ValueError, KeyError, TypeError, ArithmeticError, IndexError):
        raise Invalid("snapshot", (), "STATE_CONFLICT") from None
    return Previous(
        row["task_id"],
        route,
        snap.fingerprint,
        snap.digest_version,
        snap,
        row["input_digest"],
    )
