"""Exercise drift classification against isolated snapshots."""

from copy import deepcopy
from pathlib import Path

import pytest
import yaml
from contract_diff import report

SOURCE = (
    Path(__file__).parents[2] / "refs/api-contracts/gpt-image-2.5-series/openapi.yaml"
)


@pytest.mark.parametrize(
    ("path", "value", "kind"),
    [
        (
            "components/schemas/OfficialImage/properties/extra",
            {"type": "boolean"},
            "added",
        ),
        ("components/schemas/OfficialImage/properties/prompt", None, "removed"),
        ("components/schemas/OfficialImage/properties/model", None, "removed"),
        ("components/schemas/OfficialImage", None, "removed"),
        (
            "components/schemas/OfficialImage/properties/prompt/type",
            "integer",
            "changed",
        ),
        (
            "components/schemas/OfficialImage/properties/resolution/default",
            "2k",
            "changed",
        ),
        (
            "components/schemas/OfficialImage/properties/model/enum",
            ["new-id"],
            "changed",
        ),
        ("paths", {}, "removed"),
        ("components/schemas/TaskResponse/properties/new_result", {}, "added"),
    ],
)
def test_field_changes(path, value, kind):
    base = yaml.safe_load(SOURCE.read_text("utf8"))
    candidate = deepcopy(base)
    node = candidate
    *steps, key = path.split("/")
    for step in steps:
        node = node[step]
    if value is None:
        del node[key]
    else:
        node[key] = value
    result = list(report(base, candidate))
    assert result and all(
        row["path"].startswith(path) and row["change"] == kind for row in result
    )
    expected = set(base["components"]["schemas"]["ModelId"]["enum"])
    if "/OfficialImage" in path:
        expected.remove("zhenzhen-image-g-v2.5-lowprice")
    if key == "enum":
        expected.add("new-id")
    assert all(set(row["models"]) == expected for row in result)
