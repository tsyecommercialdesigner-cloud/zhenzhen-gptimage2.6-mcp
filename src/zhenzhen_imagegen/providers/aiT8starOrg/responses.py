"""Shared T8 encoding and fixed-path result parser, independent of transport."""

import base64
import binascii
import json
import re
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import urlparse

from ...generation.legacy import MODELS

MAX_BODY = 64 * 1024 * 1024
MAX_IMAGES = 4
MAX_REFERENCE_BYTES = 20 * 1024 * 1024
MAX_REFERENCES_TOTAL = 40 * 1024 * 1024
_PNG = b"\x89PNG\r\n\x1a\n"


@dataclass(frozen=True)
class ImageSource:
    url: str | None = field(default=None, repr=False)
    data: bytes | None = field(default=None, repr=False)
    revised_prompt: str | None = field(default=None, repr=False)
    base64_invalid: bool = False


@dataclass(frozen=True)
class ParsedResponse:
    images: tuple[ImageSource, ...]
    metadata: dict = field(repr=False)


class ProviderError(Exception):
    """Never store upstream message, request bodies, URLs or credentials here."""

    def __init__(
        self, category: str, *, safe_retry: bool = False, status: int | None = None
    ):
        super().__init__(category)
        self.category = category
        self.safe_retry = safe_retry
        self.status = status


def _url(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    parsed = urlparse(value)
    return value if parsed.scheme in ("http", "https") and parsed.netloc else None


def _reference_url(data: bytes) -> str:
    if not isinstance(data, bytes) or not data.startswith(_PNG):
        raise ValueError("only frozen PNG reference bytes are supported")
    if len(data) > MAX_REFERENCE_BYTES:
        raise ValueError("reference image exceeds 20 MiB")
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def build_request(snapshot, references: tuple[bytes, ...] = ()) -> tuple[str, dict]:
    """Build the endpoint and a strict whitelist of provider fields from a frozen snapshot."""
    if (
        snapshot.provider != "t8-star"
        or snapshot.channel not in ("images", "flux", "chat")
        or snapshot.resolved_model not in MODELS
    ):
        raise ValueError("invalid channel or model")
    if (
        snapshot.output_format == "svg"
        and snapshot.resolved_model != "gpt-image-2.6-flare"
    ):
        raise ValueError("SVG is currently limited to the verified base flare model")
    if not snapshot.prompt or len(snapshot.prompt.encode("utf-8")) > 32768:
        raise ValueError("invalid prompt")
    if len(references) != len(snapshot.reference_hashes) or len(references) > 4:
        raise ValueError("references do not match snapshot")
    if any(not isinstance(data, bytes) for data in references):
        raise ValueError("reference data must be bytes")
    if sum(len(data) for data in references) > MAX_REFERENCES_TOTAL:
        raise ValueError("reference images exceed 40 MiB")
    if references and snapshot.channel == "flux":
        raise ValueError("flux does not support reference images")
    # Refuse changed files: snapshot hashes identify the frozen bytes, not paths.
    import hashlib

    if any(
        hashlib.sha256(data).hexdigest() != digest
        for data, digest in zip(references, snapshot.reference_hashes, strict=True)
    ):
        raise ValueError("reference bytes do not match frozen snapshot")
    urls = [_reference_url(data) for data in references]
    if snapshot.channel == "chat":
        if snapshot.width is not None or snapshot.height is not None:
            raise ValueError("chat does not accept dimensions")
        content = (
            snapshot.prompt
            if not urls
            else [
                {"type": "text", "text": snapshot.prompt},
                *({"type": "image_url", "image_url": {"url": url}} for url in urls),
            ]
        )
        return "/v1/chat/completions", {
            "model": snapshot.resolved_model,
            "messages": [{"role": "user", "content": content}],
            "stream": False,
        }
    if snapshot.size is not None and snapshot.output_format in ("gif", "svg"):
        size = None
    elif (
        snapshot.width is not None
        and snapshot.height is not None
        and 1 <= snapshot.width <= 4096
        and 1 <= snapshot.height <= 4096
    ):
        size = f"{snapshot.width}x{snapshot.height}"
    else:
        raise ValueError("images and flux require valid dimensions")
    edge = max(snapshot.width or 0, snapshot.height or 0)
    suffix = "" if edge <= 1024 else "-2k" if edge <= 2048 else "-4k"
    if not snapshot.resolved_model.endswith(suffix) or (
        not suffix and snapshot.resolved_model.endswith(("-2k", "-4k"))
    ):
        raise ValueError("snapshot model and dimensions disagree")
    # T8 Star's image endpoint appends the flare 4k suffix based on size.
    # Sending the suffix again produces the unavailable "-4k-4k" route.
    # Keep the internal model unchanged for routing, history and retries.
    wire_model = (
        "gpt-image-2.6-flare"
        if snapshot.resolved_model == "gpt-image-2.6-flare-4k"
        else snapshot.resolved_model
    )
    body = {"model": wire_model, "prompt": snapshot.prompt}
    if size is not None:
        body["size"] = size
    elif snapshot.size != "auto":
        body["aspect_ratio"] = snapshot.size
    if snapshot.output_format in ("gif", "svg"):
        if references:
            raise ValueError("reference images are not supported for SVG/GIF")
        body["output_format"] = snapshot.output_format
        if snapshot.output_format == "svg":
            body["n"] = 1
            body["svg"] = {"model": snapshot.svg_model or "gpt-6-luna"}
            if snapshot.svg_reasoning_effort is not None:
                body["svg"]["reasoning"] = {"effort": snapshot.svg_reasoning_effort}
        else:
            if snapshot.frame_count is not None:
                body["frame_count"] = snapshot.frame_count
            if snapshot.frame_duration_ms is not None:
                body["frame_duration_ms"] = snapshot.frame_duration_ms
    if urls:
        body["image"] = urls
    return "/v1/images/generations", body


def parse_response(
    channel: Literal["images", "flux", "chat"], raw: bytes
) -> ParsedResponse:
    try:
        obj = json.loads(raw)
        if not isinstance(obj, dict):
            raise TypeError("expected object")
        images: list[ImageSource] = []
        if channel in ("images", "flux"):
            entries = obj.get("data")
            if (
                not isinstance(entries, list)
                or not entries
                or len(entries) > MAX_IMAGES
            ):
                raise ValueError("invalid image list")
            for entry in entries:
                if not isinstance(entry, dict):
                    raise TypeError("invalid image entry")
                url = _url(entry.get("url"))
                encoded = entry.get("b64_json")
                content = None
                invalid = False
                if isinstance(encoded, str) and encoded:
                    try:
                        content = base64.b64decode(encoded, validate=True)
                        if not content:
                            raise ValueError("empty image")
                    except (binascii.Error, ValueError):
                        invalid = True
                if content is None and url is None:
                    raise ValueError("no usable image")
                revised = entry.get("revised_prompt")
                images.append(
                    ImageSource(
                        url=url,
                        data=content,
                        revised_prompt=revised if isinstance(revised, str) else None,
                        base64_invalid=invalid,
                    )
                )
        elif channel == "chat":
            choices = obj.get("choices")
            if not isinstance(choices, list):
                raise ValueError("invalid choices")
            seen: set[str] = set()
            for choice in choices:
                message = choice.get("message") if isinstance(choice, dict) else None
                content = message.get("content") if isinstance(message, dict) else None
                if not isinstance(content, str):
                    continue
                for match in re.finditer(r"!\[[^\]]*\]\((https?://[^\s)]+)\)", content):
                    url = _url(match.group(1))
                    if url and url not in seen:
                        images.append(ImageSource(url=url))
                        seen.add(url)
            if not images or len(images) > MAX_IMAGES:
                raise ValueError("invalid image list")
        else:
            raise ValueError("invalid channel")
        metadata = {
            key: obj[key] for key in ("id", "model", "created", "usage") if key in obj
        }
        return ParsedResponse(tuple(images), metadata)
    except (ValueError, TypeError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProviderError("RESPONSE_INVALID") from exc
