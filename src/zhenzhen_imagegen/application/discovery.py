"""Safe model discovery derived from validated registry entries."""

from ..domain.models import SEED, T8, Invalid, Model
from ..generation.rules import controls, double_condition, double_options
from ..providers.router import Router


def providers(router: Router) -> dict:
    return {
        "default_provider": router.default,
        "providers": [
            {
                "provider": p,
                "configured": p in router.configured,
                "default_model": next(
                    (r.model for r in router.defaults if r.provider == p), None
                ),
                "model_count": sum(r.provider == p for r in router.registry.models),
                "supports_estimate": p == SEED,
                "notice": "仅表示本地凭据配置，不代表认证、余额或权限。",
            }
            for p in (SEED, T8)
        ],
    }


def summary(m: Model) -> dict:
    return {
        "provider": m.route.provider,
        "model": m.route.model,
        "model_family": m.model_family,
        "supported_operations": list(m.supported_operations),
        "execution_modes": list(m.execution_modes),
        "output_formats": list(m.formats),
        "verification_status": m.verification_status,
    }


def capabilities(router: Router, provider: str | None = None) -> dict:
    if provider == "t8-star":
        provider = T8
    if provider not in (SEED, T8, None):
        raise Invalid("provider", (SEED, T8))
    return {
        "models": [
            summary(m)
            for r, m in router.registry.models.items()
            if not provider or r.provider == provider
        ]
    }


def model_info(router: Router, model: str, provider: str | None = None) -> dict:
    m = router.resolve(provider, model, discover=True)
    layer = "decompose" in m.supported_operations
    example: dict = {
        "model": model,
        "provider": m.route.provider,
        "idempotency_key": "poster-01",
    }
    pair = double_options(m)
    defaults: dict = {}
    conditions = []
    if pair:
        conditions.append(double_condition(pair))
    if model == "gpt-image-2.6-sunburst":
        conditions.append(
            "Chat rejected this model in round one. Prefer images. No automatic fallback."
        )
    optional = ["template_code", "template_variables", "references", "max_cost"]
    if layer:
        example.update(
            references=[{"url": "https://example.org/poster.png"}],
            layers=["background", "product", "text"],
        )
        defaults.update(num_layers=4, resolution="2k")
        if model == "zhenzhen-image-nb-3-layer-decomposition-lowprice":
            conditions.append(
                "Verified at 2k with num_layers=3 or 4. Five layers unverified. "
                "Six layers timed out twice. Prefer four unless the user requests another count."
            )
        conditions.append(
            "Exactly one source. 3–6 layers, background first. Choose layers or num_layers."
        )
    else:
        example["prompt"] = "Blue cup on white"
    if m.route.provider == T8:
        edge = (
            4096 if model.endswith("-4k") else 2048 if model.endswith("-2k") else 1024
        )
        example["size"] = f"{edge}x{edge}"
        defaults.update(channel="images", execution_mode="sync")
        optional += ["size", "output_format"]
        conditions += [
            "Compatibility only. Offline regression retained; no new live acceptance for T8.",
            "Static images require pixels matching model tier. Legacy chat cannot control size.",
            "Legacy async only for base flare images GIF. No SVG/GIF references.",
        ]
    else:
        optional += list(controls(m, None))
        defaults["enhance_prompt"] = False
        if not layer and m.encoder != "nano_banana_3":
            defaults["n"] = 1
        if len(m.resolutions) == 1:
            defaults["resolution"] = m.resolutions[0]
        if "svg" in m.formats:
            defaults["gif"] = {
                "frame_count": 9,
                "frame_duration_ms": 200,
                "size": "512x512",
            }
        if not layer:
            example["resolution"] = m.resolutions[-1]
            example["size"] = "1:1"
        if "jpeg" in m.formats:
            conditions.append(
                "Compression requires JPEG or WebP. JPEG excludes transparency. Pixels override resolution."
            )
        if "svg" in m.formats:
            conditions += [
                "GIF/SVG are text only. SVG requires svg.model=gpt-5.4-mini. GIF uses pixels or auto.",
                (
                    "SVG generation is unverified. Flare returned no SVG quote. "
                    "If a budget applies, stop without a valid quote."
                ),
                "Choose mask or markup for a static edit. PNG must match the first reference.",
            ]
        if "gif" in m.formats and "svg" not in m.formats:
            conditions.append(
                "GIF is text only. GIF and 9:21, 1:2, 2:1 require 1k. No frame controls."
            )
        if not layer and m.encoder == "nano_banana_3" and "auto" not in m.sizes:
            defaults["size"] = "1:1"
    return {
        **summary(m),
        "required": [
            "idempotency_key",
            "references" if layer else "prompt or template_code",
        ],
        "optional": optional,
        "defaults": defaults,
        "conditions": conditions,
        "sizes": list(m.sizes),
        "resolutions": list(m.resolutions),
        "max_references": m.max_refs,
        "prompt_limit": m.prompt_limit,
        "max_enabled_n": 2 if pair else 1,
        **(
            {
                "double_example": {
                    "request": {**example, **pair, "idempotency_key": "poster-pair-01"}
                }
            }
            if pair
            else {}
        ),
        "pricing": "estimate_image_cost" if m.pricing_capabilities else "unsupported",
        "example": {"request": example},
        "format_fields": {fmt: list(controls(m, fmt)) for fmt in m.formats}
        if m.route.provider == SEED
        else {},
    }
