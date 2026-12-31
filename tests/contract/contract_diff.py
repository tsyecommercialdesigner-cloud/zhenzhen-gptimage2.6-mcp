"""Compare two local series files without exposing example data in the report."""

import json
import sys
from pathlib import Path
from typing import Any

import yaml


def changes(old: Any, new: Any, path: tuple[str, ...] = ()):
    if isinstance(old, dict) and isinstance(new, dict):
        for k in sorted(old.keys() | new.keys(), key=str):
            child = (*path, str(k))
            if k not in old or k not in new:
                yield child, "added" if k in new else "removed"
            else:
                yield from changes(old[k], new[k], child)
    elif type(old) is not type(new) or old != new:
        yield path, "changed"


def impact(doc: dict) -> dict[str, set[str]]:
    schemas = doc.get("components", {}).get("schemas", {})
    out: dict[str, set[str]] = {}
    for item in schemas.get("ImageRequest", {}).get("oneOf", []):
        if "$ref" not in item:
            continue
        key = item["$ref"].split("/")[-1]
        properties = schemas.get(key, {}).get("properties", {})
        ids = properties.get("model", {}).get("enum", [])
        if ids:
            out[key] = set(ids)
    return out


def report(old: dict, new: dict):
    """Shared responses and indirect references conservatively affect the series."""
    a, b = impact(old), impact(new)
    all_ids = set().union(*a.values(), *b.values())
    for path, kind in changes(old, new):
        ids = all_ids
        if (
            path[:2] == ("components", "schemas")
            and len(path) > 2
            and path[2] in a.keys() | b.keys()
        ):
            ids = a.get(path[2], set()) | b.get(path[2], set())
        yield {"path": "/".join(path), "change": kind, "models": sorted(ids)}


if __name__ == "__main__":
    before, after = (
        yaml.safe_load(Path(arg).read_text("utf8")) for arg in sys.argv[1:]
    )
    print(json.dumps(list(report(before, after)), indent=2))
