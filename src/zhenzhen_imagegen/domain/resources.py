"""Internal budgets, independent of user supplied parameters."""

from dataclasses import dataclass

from .models import T8, Invalid

MIB = 1 << 20
CHUNK = MIB // 4


class Limit(Invalid):
    def __init__(self, code, required=None, available=None):
        super().__init__("resources", (), code)
        self.details = (
            {}
            if required is None
            else {"required_bytes": required, "available_bytes": max(0, available or 0)}
        )


@dataclass(frozen=True)
class Policy:
    name: str
    edge: int
    pixels: int
    count: int
    single: int
    total: int

    def dimensions(self, w, h):
        if min(w, h) < 1 or max(w, h) > self.edge or w * h > self.pixels:
            raise Limit("PIXEL_LIMIT_EXCEEDED")

    def budget(self, count, size=0, used=0):
        if not 1 <= count <= self.count or self.name == "layeredRaster" and count < 3:
            raise Limit("RESOURCE_LIMIT_EXCEEDED")
        remaining = min(self.single, self.total - used)
        if size > remaining:
            raise Limit("ARTIFACT_TOO_LARGE", size, remaining)
        return remaining


STANDARD = Policy("standardRaster", 8192, 16777216, 4, 96 * MIB, 384 * MIB)
LARGE = Policy("largeRaster", 16384, 67108864, 1, 320 * MIB, 320 * MIB)
LAYERS = Policy("layeredRaster", 8192, 16777216, 6, 96 * MIB, 576 * MIB)
GIF = Policy("animatedGif", 4096, 8294400, 1, 128 * MIB, 128 * MIB)
SVG = Policy("vectorSvg", 4096, 16777216, 1, 16 * MIB, 16 * MIB)


def select(row):
    resolution = (row["resolution"] or "").lower()
    layered = row["operation"] == "layer_decomposition"
    fmt = row["output_format"]
    if resolution == "8k":
        if (
            layered
            or fmt in ("gif", "svg")
            or row["resolved_model"]
            not in ("zhenzhen-image-nb-3", "zhenzhen-image-nb-3-lowprice")
        ):
            raise Limit("RESOURCE_LIMIT_EXCEEDED")
        policy = LARGE
    elif layered:
        if resolution not in ("", "1k", "2k", "4k") or fmt not in (None, "png"):
            raise Limit("RESOURCE_LIMIT_EXCEEDED")
        policy = LAYERS
    else:
        policy = {"gif": GIF, "svg": SVG}.get(fmt, STANDARD)
    policy.budget(row["expected_count"])
    return policy


def reference_size(provider, model, size, total, w, h):
    single, maximum = (
        (20 * MIB, 40 * MIB)
        if provider == T8
        else (
            10000000 if model.startswith("zhenzhen-image-nb-3") else 50000000,
            256 * MIB,
        )
    )
    if size > single:
        raise Limit("REFERENCE_TOO_LARGE", size, single)
    if w * h > 67108864:
        raise Limit("PIXEL_LIMIT_EXCEEDED")
    if size + total > maximum:
        raise Limit("REFERENCE_TOTAL_TOO_LARGE", size + total, maximum)
    return total + size


def validate_inputs(request):
    text = request.prompt or ""
    if (
        len(text) > 32000
        or len(text.encode()) > 128 * 1024
        or len(request.references) > 16
    ):
        raise Limit("RESOURCE_LIMIT_EXCEEDED")
    total = 0
    for a in (*request.references, *((request.overlay[1],) if request.overlay else ())):
        if a.byte_size is not None:
            total = reference_size(
                request.route.provider,
                request.route.model,
                a.byte_size,
                total,
                a.width or 0,
                a.height or 0,
            )
    return total


ALIASES = {
    "MIME_TYPE_MISMATCH": "MIME_MISMATCH",
    "ARTIFACT_DECODE_FAILED": "IMAGE_DECODE_FAILED",
    "ARTIFACT_HASH_MISMATCH": "ARTIFACT_DIGEST_CONFLICT",
    "VECTOR_OUTPUT_MISSING": "VECTOR_MISSING",
    "LAYER_GROUP_INCOMPLETE": "LAYER_INCOMPLETE",
    "SVG_UNSAFE_CONTENT": "SVG_UNSAFE",
}
