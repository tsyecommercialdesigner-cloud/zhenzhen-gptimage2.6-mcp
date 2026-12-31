"""Stable business input. Ephemeral transfer links live outside this type."""

import hashlib
import json
from dataclasses import dataclass, field

from ..domain.models import Money, Route, VerifiedAsset, WarningDetail


def digest(data: object) -> str:
    raw = json.dumps(
        data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(raw.encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class NormalizedGenerationRequest:
    route: Route
    operation: str
    prompt: str | None = field(repr=False)
    options_json: str = field(repr=False)
    references: tuple[VerifiedAsset, ...]
    overlay: tuple[str, VerifiedAsset] | None
    template: tuple[str, int] | None
    max_cost: Money | None
    warnings: tuple[WarningDetail, ...]
    legacy_digest: str | None = None

    @property
    def digest_version(self) -> int:
        return 1 if self.legacy_digest else 2

    @property
    def fingerprint(self) -> str:
        if self.legacy_digest:
            return self.legacy_digest
        return digest(
            [
                self.digest_version,
                self.route.provider,
                self.route.model,
                self.operation,
                self.prompt,
                self.options_json,
                [a.identity for a in self.references],
                (self.overlay[0], self.overlay[1].identity) if self.overlay else None,
                self.template,
                (str(self.max_cost.amount), self.max_cost.currency)
                if self.max_cost
                else None,
            ]
        )
