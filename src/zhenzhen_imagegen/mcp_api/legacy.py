"""Classify old requests at the user boundary, before applying defaults."""

from ..domain.models import T8, Invalid


class LegacyRequestAdapter:
    fields = (
        "family",
        "explicit_model",
        "width",
        "height",
        "size_policy",
        "svg_model",
        "svg_reasoning_effort",
        "execution_mode",
        "channel",
    )

    @classmethod
    def matches(cls, data: dict) -> bool:
        for name in cls.fields:
            if name not in data:
                continue
            if data.get("provider") not in (None, T8, "t8-star"):
                raise Invalid(name, (T8,))
            if "model" in data:
                raise Invalid(name)
            return True
        return data.get("provider") == "t8-star" and "model" not in data
