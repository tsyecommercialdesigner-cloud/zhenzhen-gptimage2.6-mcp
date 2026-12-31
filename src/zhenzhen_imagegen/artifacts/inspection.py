"""Inspect original bytes without rewriting or rendering active content."""

import json
import math
import re
from io import BytesIO
from typing import Any, NoReturn, cast
from xml.etree import ElementTree as ET

from PIL import Image, UnidentifiedImageError

from ..domain.models import Invalid
from ..domain.resources import GIF, LAYERS, MIB, SVG, Limit, select

SVG_TAGS = {
    "svg",
    "g",
    "path",
    "rect",
    "circle",
    "ellipse",
    "line",
    "polyline",
    "polygon",
    "defs",
    "linearGradient",
    "radialGradient",
    "stop",
    "clipPath",
    "title",
    "desc",
}
SVG_ATTRS = {
    "width",
    "height",
    "viewBox",
    "x",
    "y",
    "x1",
    "y1",
    "x2",
    "y2",
    "cx",
    "cy",
    "r",
    "rx",
    "ry",
    "d",
    "points",
    "fill",
    "fill-opacity",
    "fill-rule",
    "stroke",
    "stroke-width",
    "stroke-opacity",
    "stroke-linecap",
    "stroke-linejoin",
    "stroke-miterlimit",
    "opacity",
    "transform",
    "id",
    "clip-path",
    "offset",
    "stop-color",
    "stop-opacity",
    "gradientUnits",
    "gradientTransform",
    "version",
    "preserveAspectRatio",
    "role",
    "aria-label",
    "aria-labelledby",
    "aria-describedby",
}
SVG_NS = "http://www.w3.org/2000/svg"


MIME = {
    "PNG": "image/png",
    "JPEG": "image/jpeg",
    "WEBP": "image/webp",
    "GIF": "image/gif",
    "SVG": "image/svg+xml",
}
EXT = {m: k.lower() if k != "JPEG" else "jpg" for k, m in MIME.items()}


def reject(code) -> NoReturn:
    raise Invalid("artifact", (), code)


def svg(data):
    SVG.budget(1, len(data))
    text = data.decode("utf-8-sig")
    if "\x00" in text or re.search(
        r"<!\s*(?:DOCTYPE|ENTITY)|<\?(?!xml\s)", text, re.IGNORECASE
    ):
        reject("SVG_UNSAFE")
    depth = count = complexity = 0
    unsupported = False
    root = None
    for event, node in ET.iterparse(BytesIO(text.encode()), events=("start", "end")):
        if event == "end":
            depth -= 1
            node.clear()
            continue
        if root is None:
            root = dict(node.attrib)
        depth += 1
        count += 1
        if depth > 128 or count > 100000:
            raise Limit("RESOURCE_LIMIT_EXCEEDED")
        tag = node.tag.split("}")[-1]
        if tag.lower() in (
            "script",
            "style",
            "foreignobject",
            "iframe",
            "object",
            "embed",
            "animate",
            "set",
            "animatetransform",
            "html",
        ):
            reject("SVG_UNSAFE")
        if count == 1 and tag != "svg":
            reject("IMAGE_DECODE_FAILED")
        if node.tag not in (tag, "{" + SVG_NS + "}" + tag) or tag not in SVG_TAGS:
            unsupported = True
        for name, value in node.attrib.items():
            key = name.split("}")[-1].lower()
            if (
                key.startswith("on")
                or key in ("href", "src", "base", "style")
                or re.search(
                    r"javascript:|data:|https?:|file:|@import|\\|/\*",
                    value,
                    re.IGNORECASE,
                )
                or (
                    "url" in value.lower()
                    and not re.fullmatch(r"url\(\s*#[\w.-]+\s*\)", value)
                )
            ):
                reject("SVG_UNSAFE")
            if name not in SVG_ATTRS:
                unsupported = True
            if name in ("d", "points"):
                complexity += len(value)
                if complexity > 2 * MIB:
                    raise Limit("RESOURCE_LIMIT_EXCEEDED")
    if unsupported:
        reject("SVG_UNSUPPORTED")
    assert root is not None
    box = [float(n) for n in root.get("viewBox", "").replace(",", " ").split()]
    if "viewBox" in root and (
        len(box) != 4 or not all(map(math.isfinite, box)) or min(box[2:]) <= 0
    ):
        reject("IMAGE_DECODE_FAILED")
    dims = []
    for i, k in enumerate(("width", "height")):
        v = root.get(k)
        n = float(v.removesuffix("px")) if v else box[i + 2] if box else 0
        if not math.isfinite(n) or n <= 0:
            reject("IMAGE_DECODE_FAILED")
        dims.append(math.ceil(n))
    SVG.dimensions(*dims)
    return dims[0], dims[1], {"safe": True, "viewBox": box or None, "nodes": count}


def raster(path, policy) -> tuple[int, int, str, dict[str, Any]]:
    with Image.open(path, formats=("PNG", "JPEG", "WEBP", "GIF")) as im:
        w, h = im.size
        policy.dimensions(w, h)
        mime = MIME[im.format or ""]
        if im.format == "GIF":
            GIF.dimensions(w, h)
            times = []
            loop = im.info.get("loop")
            while True:
                if len(times) >= 64 or (len(times) + 1) * w * h > 33554432:
                    raise Limit("PIXEL_LIMIT_EXCEEDED")
                im.load()
                times.append(im.info.get("duration"))
                try:
                    im.seek(len(times))
                except EOFError:
                    break
            with path.open("rb") as fp:
                fp.seek(-1, 2)
                if fp.read() != b";":
                    reject("IMAGE_TRUNCATED")
            return (
                w,
                h,
                mime,
                {
                    "animated": len(times) > 1,
                    "frames": len(times),
                    "frame_count": len(times),
                    "durations_ms": times,
                    "total_duration_ms": None if None in times else sum(times),
                    "loop": loop,
                },
            )
        if getattr(im, "is_animated", False):
            reject("ARTIFACT_FORMAT_UNSUPPORTED")
        im.verify()
    with Image.open(path) as im:
        im.load()
        alpha = "A" in im.getbands()
        lo, hi = (
            cast(
                tuple[int, int],
                (im if alpha else im.convert("RGBA")).getchannel("A").getextrema(),
            )
            if alpha or "transparency" in im.info
            else (255, 255)
        )
        return (
            w,
            h,
            mime,
            {
                "has_alpha_channel": alpha,
                "has_transparency": lo < 255,
                "alpha_min": lo,
                "alpha_max": hi,
                "fully_transparent": hi == 0,
            },
        )


def inspect(path, row, index, declared=None, suffix=None, z=None, background=None):
    meta: dict[str, Any]
    policy = select(row)
    policy.budget(row["expected_count"], path.stat().st_size)
    try:
        with path.open("rb") as stream:
            vector = stream.read(4096).lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"<")
        if vector:
            SVG.budget(1, path.stat().st_size)
            w, h, meta = svg(path.read_bytes())
            mime = MIME["SVG"]
        else:
            w, h, mime, meta = raster(path, policy)
    except Invalid:
        raise
    except Image.DecompressionBombError:
        raise Limit("PIXEL_LIMIT_EXCEEDED") from None
    except (
        OSError,
        UnidentifiedImageError,
        ValueError,
        SyntaxError,
        ET.ParseError,
        EOFError,
        IndexError,
        OverflowError,
    ) as exc:
        reject(
            "IMAGE_TRUNCATED"
            if "truncated" in str(exc).lower()
            else "IMAGE_DECODE_FAILED"
        )
        raise
    meta.update(width=w, height=h)
    opts = json.loads(
        json.loads(row["snapshot_json"]).get("request", {}).get("options_json", "{}")
    )
    details = []

    def warn(code, message, **kw):
        details.append(
            dict(
                code=code, severity="warning", image_index=index, message=message, **kw
            )
        )

    if declared and declared.split(";")[0].strip().lower() != mime:
        warn("MIME_MISMATCH", "响应类型与原件不符，按实测格式保存。")
    fmt = row["output_format"]
    if (fmt and MIME.get(fmt.upper().replace("JPG", "JPEG")) != mime) or (
        suffix and suffix.lower().lstrip(".").replace("jpeg", "jpg") != EXT[mime]
    ):
        warn("FORMAT_MISMATCH", "原件格式与请求或后缀不同。")
    size = row["requested_size"] or opts.get("aspect_ratio") or ""
    rw, rh = row["width"], row["height"]
    if re.fullmatch(r"\d+x\d+", size):
        rw, rh = map(int, size.split("x"))
    if opts.get("channel") == "chat" or (dict(row).get("channel") == "chat"):
        rw = rh = None
        size = ""
    if rw and rh and (rw, rh) != (w, h):
        warn(
            "SIZE_MISMATCH",
            "按返回的实际尺寸原样保存。",
            requested_size={"width": rw, "height": rh},
            actual_size={"width": w, "height": h},
            delta={"width": w - rw, "height": h - rh},
        )
        if policy == GIF and opts.get("size_policy") != "accept_actual":
            meta["confirmation_required"] = True
    elif not rw and re.fullmatch(r"\d+:\d+", size):
        a, b = map(int, size.split(":"))
        if abs(w * b - h * a) * 100 > h * a:
            warn("ASPECT_RATIO_MISMATCH", "实际比例偏差超过 1%。")
    if policy == GIF:
        if not meta.get("animated"):
            reject("ANIMATION_MISSING")
        if meta["frames"] != opts.get("frame_count", 9):
            warn("FRAME_COUNT_MISMATCH", "实际帧数有偏差。")
        if any(t != opts.get("frame_duration_ms", 200) for t in meta["durations_ms"]):
            warn("FRAME_DURATION_MISMATCH", "部分帧时长未知或有偏差。")
        if meta["loop"] is None:
            warn("LOOP_METADATA_MISSING", "循环次数未知。")
    elif policy == SVG:
        if not meta.get("safe"):
            reject("VECTOR_MISSING")
    elif mime in ("image/gif", "image/svg+xml"):
        reject("ARTIFACT_FORMAT_UNSUPPORTED")
    elif policy == LAYERS:
        if mime != "image/png" or type(z) != int or background is not (index == 0):
            reject("LAYER_INCOMPLETE")
        meta.update(z_index=z, is_background=background)
        if meta["fully_transparent"]:
            reject("EMPTY_LAYER")
        if not background and not meta["has_transparency"]:
            reject("TRANSPARENCY_MISSING")
    elif opts.get("background") == "transparent" and not meta["has_transparency"]:
        reject("TRANSPARENCY_MISSING")
    elif opts.get("background") == "opaque" and meta["has_transparency"]:
        warn("UNEXPECTED_TRANSPARENCY", "原件含透明像素。")
    meta.update(warnings=[d["code"] for d in details], warning_details=details)
    return w, h, mime, meta


def preview(path, mime, renderer=None, edge=1024, budget=MIB):
    if mime == "image/svg+xml" and not renderer:
        return None
    with (
        renderer(path, edge)
        if mime == "image/svg+xml" and renderer
        else Image.open(path) as im
    ):
        im.thumbnail((edge, edge))
        alpha = (
            im.mode in ("RGBA", "LA", "P")
            or "transparency" in im.info
            or mime == "image/svg+xml"
        )
        with im.convert("RGBA" if alpha else "RGB") as thumb:
            while True:
                buf = BytesIO()
                thumb.save(buf, "PNG" if alpha else "JPEG", quality=85)
                if 4 * ((buf.tell() + 2) // 3) <= budget:
                    return ("image/png" if alpha else "image/jpeg", buf.getvalue())
                if max(thumb.size) < 128:
                    return None
                thumb.thumbnail((max(1, thumb.width // 2), max(1, thumb.height // 2)))
