"""Offline use cases. Inject read-only template, asset and history lookups."""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal

from pydantic import ValidationError

from ..domain.models import (
    T8,
    Invalid,
    Model,
    Money,
    Route,
    VerifiedAsset,
    WarningDetail,
)
from ..generation.legacy import GenerationRequest, input_digest
from ..generation.rules import validate
from ..generation.snapshot import NormalizedGenerationRequest, digest
from ..providers.contracts import PreparedGenerationRequest
from ..providers.links import public_link
from ..providers.router import Router


@dataclass(frozen=True, slots=True)
class Previous:
    task_id: str
    route: Route
    fingerprint: str
    version: int
    snapshot: NormalizedGenerationRequest | None = None
    input_digest: str | None = None


@dataclass(frozen=True, slots=True)
class Intent:
    key: str | None
    request: NormalizedGenerationRequest
    reused_id: str | None = None
    input_digest: str | None = None
    direct_links: tuple[tuple[str, str], ...] = field(default=(), repr=False)

    def prepared(self, authorized_links: dict[str, str]) -> PreparedGenerationRequest:
        return prepare(self.request, {**authorized_links, **dict(self.direct_links)})


def prepare(
    req: NormalizedGenerationRequest, links: dict[str, str]
) -> PreparedGenerationRequest:
    """Use only previously authorized links indexed by asset identity."""

    if req.route.provider == T8:
        return PreparedGenerationRequest(req)

    def link(asset: VerifiedAsset) -> str:
        if asset.identity not in links:
            raise Invalid("references", (), "AUTHORIZATION_REQUIRED")
        return public_link(links[asset.identity])

    return PreparedGenerationRequest(
        req,
        tuple(map(link, req.references)),
        link(req.overlay[1]) if req.overlay else None,
    )


def legacy_model(raw: dict) -> GenerationRequest:
    data = {**raw, "provider": "t8-star"}
    data.setdefault("idempotency_key", "estimate")
    try:
        return GenerationRequest.model_validate(data)
    except ValidationError as exc:
        issue = exc.errors(include_input=False)[0]
        path = issue["loc"]
        name = (
            str(path[0])
            if path
            else next(
                (
                    key
                    for key in (
                        "execution_mode",
                        "explicit_model",
                        "references",
                        "channel",
                        "size",
                        "width",
                        "prompt",
                    )
                    if key in issue["msg"]
                ),
                "family",
            )
        )
        raise Invalid(name) from None


def t8_options(model: Model, data: dict) -> dict:
    item = {**data, "family": model.model_family, "explicit_model": model.route.model}
    size = item.get("size", "")
    if "x" in size and not item.get("output_format"):
        if size.count("x") != 1 or not all(
            x.isascii() and x.isdigit() for x in size.split("x")
        ):
            raise Invalid("size")
        try:
            w, h = map(int, size.split("x"))
        except ValueError:
            raise Invalid("size") from None
        item.pop("size")
        item.update(width=w, height=h)
    if "svg" in item:
        svg = item.pop("svg")
        item["svg_model"] = svg["model"]
        if "reasoning" in svg:
            item["svg_reasoning_effort"] = svg["reasoning"]["effort"]
    return legacy_model(item).model_dump(exclude_none=True)


@dataclass(slots=True)
class Planner:
    router: Router
    lookup: Callable[[str], Previous | None] = lambda key: None
    render: Callable[[str, dict], tuple[str, int]] | None = None
    resolve_asset: Callable[[dict], VerifiedAsset | None] | None = None

    def asset(self, ref: dict, path: str) -> VerifiedAsset:
        if "url" in ref:
            try:
                return VerifiedAsset(digest(public_link(ref["url"])))
            except Invalid:
                raise Invalid(path + ".url") from None
        value = self.resolve_asset(ref) if self.resolve_asset else None
        if not value:
            raise Invalid(path, (), "ARTIFACT_UNAVAILABLE")
        return value

    def plan(self, raw: dict, *, legacy: bool = False) -> Intent:
        """Plan one schema-checked item without creating a task or uploading."""
        data = raw.copy()
        key = data.pop("idempotency_key", None)
        old = self.lookup(key) if key else None
        provider = data.pop("provider", None)
        name = data.pop("model", None)
        if (
            old
            and provider is not None
            and (T8 if provider == "t8-star" else provider) != old.route.provider
        ):
            raise Invalid("provider", (), "IDEMPOTENCY_CONFLICT")
        if old and old.version == 1 and name is not None and name != old.route.model:
            raise Invalid("model", (), "IDEMPOTENCY_CONFLICT")
        version1 = legacy or bool(old and old.version == 1)
        limit = data.pop("max_cost", None)
        money = Money(Decimal(limit["amount"]), limit["currency"]) if limit else None
        previous_digest = None
        if version1:
            if provider not in (None, T8, "t8-star"):
                raise Invalid("provider", (T8,))
            if money:
                raise Invalid("max_cost")
            request = legacy_model(data)
            provider, name = T8, request.resolved_model()
            previous_digest = input_digest(request)
            data = request.model_dump(exclude_none=True)
        model = self.router.resolve(provider, name, bound=old.route if old else None)
        stable_input = previous_digest or digest(
            [model.route.provider, model.route.model, data, limit]
        )
        if old and old.snapshot:
            if (
                old.snapshot.route != model.route
                or old.snapshot.fingerprint != old.fingerprint
                or old.snapshot.digest_version != old.version
            ):
                raise Invalid("idempotency_key", (), "STATE_CONFLICT")
            if (old.input_digest or old.fingerprint) != stable_input:
                raise Invalid("idempotency_key", (), "IDEMPOTENCY_CONFLICT")
            return Intent(key, old.snapshot, old.task_id, stable_input)
        if model.route.provider == T8:
            if not version1:
                data = t8_options(model, data)
            for prop in ("idempotency_key", "provider", "explicit_model", "family"):
                data.pop(prop, None)
        prompt = data.pop("prompt", None)
        template = data.pop("template_code", None)
        variables = data.pop("template_variables", None)
        if template and prompt or variables is not None and not template:
            raise Invalid("template_code")
        refs = data.pop("references", [])
        template_id = None
        if template:
            if not self.render:
                raise Invalid("template_code")
            try:
                prompt, version = self.render(template, variables or {})
            except (ValueError, KeyError):
                raise Invalid("template_variables") from None
            if not prompt.strip():
                raise Invalid("prompt")
            template_id = (template, version)
        if model.route.provider == T8:
            warnings = (
                (WarningDetail("LEGACY_ARGUMENTS", "family"),) if version1 else ()
            )
            if data.get("channel") == "chat":
                warnings += (WarningDetail("SIZE_UNCONTROLLABLE", "channel"),)
        else:
            warnings = validate(model, prompt, len(refs), data)
        assets = tuple(
            self.asset(ref, f"references[{i}]") for i, ref in enumerate(refs)
        )
        overlay = None
        for kind in ("mask", "markup"):
            if kind not in data:
                continue
            if overlay or not assets:
                raise Invalid(kind)
            layer = self.asset(data.pop(kind), kind)
            if (
                layer.mime_type != "image/png"
                or not layer.width
                or not layer.height
                or (layer.width, layer.height) != (assets[0].width, assets[0].height)
            ):
                raise Invalid(kind)
            overlay = (kind, layer)
        op = (
            "decompose"
            if "decompose" in model.supported_operations
            else "edit"
            if refs
            else "generate"
        )
        normalized = NormalizedGenerationRequest(
            model.route,
            op,
            prompt,
            json.dumps(data, sort_keys=True, separators=(",", ":")),
            assets,
            overlay,
            template_id,
            money,
            warnings,
            previous_digest,
        )
        from ..domain.resources import validate_inputs

        if not old:
            validate_inputs(normalized)
        if old and old.fingerprint != normalized.fingerprint:
            raise Invalid("idempotency_key", (), "IDEMPOTENCY_CONFLICT")
        direct = tuple(
            (asset.identity, ref["url"])
            for asset, ref in zip(assets, refs, strict=True)
            if "url" in ref
        )
        return Intent(
            key, normalized, old.task_id if old else None, stable_input, direct
        )
