"""Project validated options to the four independent wire contracts."""

import json

from ...domain.models import SEED, Invalid, Model
from ...generation.rules import controls, validate
from ..contracts import PreparedGenerationRequest
from ..links import public_link


def _project(model: Model, prepared: PreparedGenerationRequest) -> dict:
    req = prepared.request
    if model.route != req.route or req.route.provider != SEED:
        raise Invalid("model")
    values = json.loads(req.options_json)
    validate(model, req.prompt, len(prepared.links), values)
    fields = controls(model, values.get("output_format"))
    body: dict = {"model": model.route.model}
    if req.prompt is not None:
        body["prompt"] = req.prompt
    if prepared.links:
        body["images"] = [public_link(link) for link in prepared.links]
    if req.overlay:
        if req.overlay[0] not in fields:
            raise Invalid("mask")
        body[req.overlay[0] + "_url"] = public_link(prepared.overlay_url or "")
    for name, value in values.items():
        if name not in fields or name in ("mask", "markup"):
            raise Invalid("request")
        body[name] = value
    return body


def gpt_image_25(model, prepared):
    return _project(model, prepared)


def _move_resolution(body):
    if "resolution" in body:
        body.setdefault("metadata", {})["resolution"] = body.pop("resolution")
    return body


def gpt_image_26(model, prepared):
    body = _project(model, prepared)
    return body if "jpeg" in model.formats else _move_resolution(body)


def nano_banana_2(model, prepared):
    return _move_resolution(_project(model, prepared))


def nano_banana_3(model, prepared):
    body = _project(model, prepared)
    if "size" in body:
        body["aspect_ratio"] = body.pop("size")
    if "resolution" in body:
        body["resolution"] = body["resolution"].upper()
    if prepared.request.operation == "decompose":
        _move_resolution(body)
        for key in ("num_layers", "layers"):
            if key in body:
                body.setdefault("metadata", {})[key] = body.pop(key)
    return body


ENCODERS = {
    f.__name__: f for f in (gpt_image_25, gpt_image_26, nano_banana_2, nano_banana_3)
}


def encode(model: Model, prepared: PreparedGenerationRequest) -> dict:
    if model.encoder not in ENCODERS:
        raise Invalid("model")
    return ENCODERS[model.encoder](model, prepared)
