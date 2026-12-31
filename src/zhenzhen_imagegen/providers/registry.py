"""Static capabilities. No YAML, credentials or network are read at import."""

from collections.abc import Iterable
from types import MappingProxyType

from ..domain.models import SEED, T8, Model, Route

STANDARD = (
    "auto",
    "1:1",
    "2:3",
    "3:2",
    "3:4",
    "4:3",
    "4:5",
    "5:4",
    "9:16",
    "16:9",
    "21:9",
)
EXTENDED = STANDARD + ("1:4", "4:1", "1:8", "8:1")
LOW = STANDARD + ("9:21", "1:2", "2:1")
FULL = LOW + ("3:1", "1:3", "WxH")
RES = ("1k", "2k", "4k")
STATIC = ("png", "jpeg", "webp")


def catalogue() -> Iterable[Model]:
    for version, encoder in (("2.5", "gpt_image_25"), ("2.6", "gpt_image_26")):
        for kind in ("flare", "sunburst", "lowprice"):
            low = kind == "lowprice"
            modern = version == "2.6"
            formats = (
                (("png", "gif") if modern else ())
                if low
                else STATIC + (("gif", "svg") if modern else ())
            )
            sizes = (LOW if modern else FULL[:-1]) if low else FULL
            yield Model(
                Route(SEED, f"zhenzhen-image-g-v{version}-{kind}"),
                f"G {version}",
                encoder,
                15 if low and not modern else 16,
                32000 if modern else 5000 if low else None,
                sizes,
                RES,
                formats,
                ("generate", "edit"),
                ("async",),
                True,
                "contract",
            )
    for suffix, limit in (
        ("2.1", None),
        ("2.1-lowprice", 5000),
        ("pro-lowprice", 5000),
        ("2", None),
        ("2-lite", None),
        ("flash", 1000),
        ("pro", None),
    ):
        yield Model(
            Route(SEED, "zhenzhen-image-nb-" + suffix),
            "NB2",
            "nano_banana_2",
            14,
            limit,
            EXTENDED if suffix in ("2", "2.1-lowprice") else STANDARD,
            ("1k",)
            if suffix in ("2-lite", "flash")
            else ("0.5k", *RES)
            if suffix == "2"
            else RES,
            (),
            ("generate", "edit"),
            ("async",),
            True,
            "contract",
        )
    for layer in (True, False):
        for low in (True, False):
            name = (
                "zhenzhen-image-nb-3"
                + ("-layer-decomposition" if layer else "")
                + ("-lowprice" if low else "")
            )
            yield Model(
                Route(SEED, name),
                "NB3",
                "nano_banana_3",
                1 if layer else 14,
                5000 if low and not layer else 10000,
                () if layer else EXTENDED if low else EXTENDED[1:],
                RES if layer else (*RES, "8k"),
                (),
                ("decompose",) if layer else ("generate", "edit"),
                ("async",),
                True,
                "contract",
            )
    for family in ("flare", "sunburst"):
        for suffix in ("", "-2k", "-4k"):
            base = family == "flare" and not suffix
            yield Model(
                Route(T8, "gpt-image-2.6-" + family + suffix),
                family,
                "t8",
                4,
                None,
                FULL,
                (),
                ("gif", "svg") if base else ("gif",),
                ("generate", "edit"),
                ("sync", "async") if base else ("sync",),
                False,
                "legacy",
            )


class Registry:
    def __init__(self, models: Iterable[Model]):
        records = {}
        for item in models:
            if item.route in records:
                raise ValueError("duplicate model")
            records[item.route] = item
        self.models = MappingProxyType(records)


REGISTRY = Registry(catalogue())
