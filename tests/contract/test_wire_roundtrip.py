"""Replay the independent 27 documented examples through the public boundary."""

import pytest
import yaml
from test_planning import BASE, ROOT, SCHEMAS, SEED, P, R

from zhenzhen_imagegen.domain.models import Invalid
from zhenzhen_imagegen.mcp_api.requests import command
from zhenzhen_imagegen.providers.apiSeedanceNz.encoding import encode


def examples():
    for series in BASE[SEED]:
        doc = yaml.safe_load(
            (ROOT / "refs/api-contracts" / series / "openapi.yaml").read_text("utf8")
        )
        for name, example in doc["components"]["requestBodies"]["ImageTask"]["content"][
            "application/json"
        ]["examples"].items():
            yield pytest.param(example["value"], id=series + "-" + name)


@pytest.mark.parametrize("original", list(examples()))
def test_wire(original):
    raw = original.copy()
    raw.update(raw.pop("metadata", {}))
    if "images" in raw:
        raw["references"] = [{"url": v} for v in raw.pop("images")]
    if "aspect_ratio" in raw:
        raw["size"] = raw.pop("aspect_ratio")
    SCHEMAS[raw["model"]].validate(original)
    if raw.get("output_format") == "gif" and raw.get("references"):
        # A6: the documented example passes Schema validation but fails submission.
        with pytest.raises(Invalid, match="request.references"):
            command(P, "estimate_image_cost", {"request": raw})
        return
    if raw.get("n", 1) > 1 and raw["model"] != "zhenzhen-image-nb-2-lite":
        with pytest.raises(Invalid, match="request.n"):
            command(P, "estimate_image_cost", {"request": raw})
        return
    price = command(P, "estimate_image_cost", {"request": raw}).items[0]
    generation = command(
        P, "generate_image", {"request": dict(raw, idempotency_key="example")}
    ).items[0]
    assert price.request.fingerprint == generation.request.fingerprint
    for item in (generation, price):
        body = encode(R.resolve(model=raw["model"]), item.prepared({}))
        SCHEMAS[raw["model"]].validate(body)
        assert body == original
