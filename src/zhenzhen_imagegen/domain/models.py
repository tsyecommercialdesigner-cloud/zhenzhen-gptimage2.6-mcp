"""Immutable business identities and side-effect-free evidence."""

from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from typing import Literal

SEED = "apiSeedanceNz"
T8 = "aiT8starOrg"


class TaskStatus(StrEnum):
    QUEUED = "queued"
    SUBMITTING = "submitting"
    UPLOADING = "uploading"
    RETRY_WAIT = "retry_wait"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
    RUNNING = "running"
    MATERIALIZING = "materializing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    UNKNOWN = "unknown"
    RECOVERY_PENDING = "recovery_pending"
    CLOSED = "closed"


class Invalid(ValueError):
    """Expose only trusted field names and codes, never input values."""

    def __init__(
        self, field: str, allowed: tuple[str, ...] = (), code: str = "INVALID_ARGUMENT"
    ):
        self.field, self.allowed, self.code = field, allowed, code
        super().__init__(f"{code}: {field}")


@dataclass(frozen=True, slots=True)
class Money:
    amount: Decimal
    currency: str

    def __post_init__(self):
        if not self.amount.is_finite() or self.amount < 0 or not self.currency.strip():
            raise Invalid("amount")


@dataclass(frozen=True, slots=True)
class CostEstimate:
    estimate_status: Literal[
        "available", "unavailable", "unsupported", "failed", "not_requested"
    ]
    price: Money | None = None
    approximate: bool | None = None
    confidence: str | None = None
    basis: str | None = None
    price_range: tuple[str, str] | None = None

    def __post_init__(self):
        if (self.estimate_status == "available") != (self.price is not None):
            raise Invalid("estimate_status")


@dataclass(frozen=True, slots=True)
class VerifiedAsset:
    identity: str = field(repr=False)
    mime_type: str | None = None
    width: int | None = None
    height: int | None = None
    byte_size: int | None = None


@dataclass(frozen=True, slots=True)
class Route:
    provider: str
    model: str


@dataclass(frozen=True, slots=True)
class WarningDetail:
    code: str
    field: str
    requested: tuple[int, int] | None = None
    actual: tuple[int, int] | None = None


@dataclass(frozen=True, slots=True)
class Model:
    route: Route
    model_family: str
    encoder: str
    max_refs: int
    prompt_limit: int | None
    sizes: tuple[str, ...]
    resolutions: tuple[str, ...]
    formats: tuple[str, ...]
    supported_operations: tuple[str, ...]
    execution_modes: tuple[str, ...]
    pricing_capabilities: bool
    verification_status: str

    @property
    def display_name(self) -> str:
        return self.route.model
