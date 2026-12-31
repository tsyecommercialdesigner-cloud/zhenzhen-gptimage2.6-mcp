"""Model-specific rules shared by discovery, quoting and submission."""

import re

from ..domain.models import SEED, Invalid, Model, WarningDetail


def double_options(model: Model) -> dict:
    """Exact text-only combinations verified in round two, A1 through A5."""
    if model.route.provider != SEED:
        return {}
    if model.route.model == "zhenzhen-image-nb-2-lite":
        return {"n": 2, "size": "16:9", "resolution": "1k"}
    quality = {
        "zhenzhen-image-g-v2.5-sunburst": "low",
        "zhenzhen-image-g-v2.6-flare": "medium",
        "zhenzhen-image-g-v2.5-flare": "low",
        "zhenzhen-image-g-v2.6-sunburst": "medium",
    }.get(model.route.model)
    if not quality:
        return {}
    return {
        "n": 2,
        "size": "1:1",
        "resolution": "1k",
        "output_format": "png",
        "quality": quality,
    }


def double_condition(pair: dict) -> str:
    fields = ", ".join(f"{name}={value}" for name, value in pair.items())
    return f"{fields}: text only. No other drawing options."


def controls(model: Model, fmt: str | None) -> tuple[str, ...]:
    """Return the exhaustive Seedance option names for a validated format."""
    names = ["enhance_prompt", "enhance_style", "resolution"]
    if model.sizes:
        names.append("size")
    if model.formats:
        names.append("output_format")
    if model.encoder == "nano_banana_3":
        names += ["num_layers", "layers"] if not model.sizes else ["background"]
    else:
        names.append("n")
    if model.encoder == "gpt_image_25" and not model.formats:
        names.append("nsfw_check")
    if "jpeg" in model.formats:
        if fmt in ("gif", "svg"):
            names.remove("resolution")
            names += (
                ["frame_count", "frame_duration_ms", "quality"]
                if fmt == "gif"
                else ["svg"]
            )
        else:
            names += ["quality", "background", "moderation", "output_compression"]
            if model.encoder == "gpt_image_26":
                names += ["complexity", "mask", "markup"]
    elif model.encoder == "gpt_image_26":
        names += ["quality"]
    return tuple(names)


def dimensions(model: Model, options: dict, warnings: list[WarningDetail]) -> None:
    size = options.get("size")
    fmt = options.get("output_format")
    if "resolution" in options:
        tier = options["resolution"].lower()
        if tier not in model.resolutions:
            raise Invalid("resolution", model.resolutions)
        if (
            model.encoder == "gpt_image_26"
            and "jpeg" not in model.formats
            and tier != "1k"
            and (fmt == "gif" or size in ("9:21", "1:2", "2:1"))
        ):
            raise Invalid("resolution", ("1k",))
        options["resolution"] = tier
    if size is None:
        return
    if size in model.sizes and size != "WxH":
        if fmt == "gif" and "jpeg" in model.formats and size != "auto":
            raise Invalid("size", ("auto", "WxH"))
        return
    if "WxH" not in model.sizes or not re.fullmatch(
        r"[1-9][0-9]{1,3}x[1-9][0-9]{1,3}", size
    ):
        raise Invalid("size", model.sizes)
    w, h = map(int, size.split("x"))

    def fits(a: int, b: int) -> bool:
        return max(a, b) <= 3840 and a * b <= 8294400 and max(a, b) <= 3 * min(a, b)

    if fmt == "gif":
        count = options.get("frame_count", 9)
        x, y = (
            (4, 2)
            if count <= 8
            else (3, 3)
            if count == 9
            else (4, 3)
            if count <= 12
            else (4, 4)
        )
        if not (fits(x * w, y * h) or fits(y * w, x * h)):
            raise Invalid("size", ("512x512",))
    if w % 16 or h % 16 or (fmt != "gif" and (not fits(w, h) or w * h < 655360)):
        if model.encoder == "gpt_image_25":
            raise Invalid("size", ("1536x1024",))
        warnings.append(WarningDetail("SIZE_RECOMMENDATION", "size"))
    if options.pop("resolution", None):
        warnings.append(WarningDetail("RESOLUTION_IGNORED", "resolution"))


def validate(
    model: Model, prompt: str | None, count: int, options: dict
) -> tuple[WarningDetail, ...]:
    """Validate a private options copy and normalize resolution in place."""
    fmt = options.get("output_format")
    layers = "decompose" in model.supported_operations
    if fmt is not None and fmt not in model.formats:
        raise Invalid("output_format", model.formats)
    allowed = controls(model, fmt)
    for name in options:
        if name not in allowed:
            raise Invalid(name, allowed)
    if not prompt and (not layers or options.get("enhance_prompt")):
        raise Invalid("prompt")
    if model.prompt_limit and len(prompt or "") > model.prompt_limit:
        raise Invalid("prompt", (f"≤{model.prompt_limit}",))
    if options.get("enhance_style") and not options.get("enhance_prompt"):
        raise Invalid("enhance_style")
    if options.get("n", 1) != 1:
        pair = double_options(model)
        supplied = {k: v for k, v in options.items() if k != "enhance_prompt"}
        if count or options.get("enhance_prompt") or not pair or supplied != pair:
            allowed = ("1",)
            if pair:
                allowed += (double_condition(pair),)
            raise Invalid("n", allowed)
    if count and fmt in ("gif", "svg"):
        raise Invalid("references", (f"{fmt}: text only, omit references",))
    if count > model.max_refs or (layers and count != 1):
        raise Invalid("references")
    if "layers" in options and "num_layers" in options:
        raise Invalid("layers")
    if "output_compression" in options and fmt not in ("jpeg", "webp"):
        raise Invalid("output_compression", ("jpeg", "webp"))
    if (
        fmt == "jpeg"
        and options.get("background") == "transparent"
        or model.encoder == "nano_banana_3"
        and options.get("background") == "auto"
    ):
        raise Invalid("background", ("opaque",))
    if fmt == "svg" and options.get("svg", {}).get("model") != "gpt-5.4-mini":
        raise Invalid("svg.model", ("gpt-5.4-mini",))
    warnings = []
    dimensions(model, options, warnings)
    if options.get("enhance_prompt"):
        warnings.append(WarningDetail("ENHANCEMENT_COST_EXCLUDED", "enhance_prompt"))
    return tuple(warnings)
