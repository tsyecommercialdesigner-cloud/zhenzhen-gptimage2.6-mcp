"""Separate optional ports. Implementations are supplied at composition time."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Literal, Protocol, runtime_checkable

from ..domain.models import T8, CostEstimate, Invalid, Money, VerifiedAsset
from ..generation.snapshot import NormalizedGenerationRequest


@dataclass(frozen=True, slots=True)
class PreparedGenerationRequest:
    request: NormalizedGenerationRequest
    links: tuple[str, ...] = field(default=(), repr=False)
    overlay_url: str | None = field(default=None, repr=False)

    def __post_init__(self):
        if self.request.route.provider == T8:
            if self.links or self.overlay_url or self.request.overlay:
                raise Invalid("references")
            return
        if len(self.links) != len(self.request.references) or bool(
            self.overlay_url
        ) != bool(self.request.overlay):
            raise Invalid("references")


@dataclass(frozen=True, slots=True)
class Context:
    deadline: float
    credential_identity: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class SubmissionContext(Context):
    idempotency_key: str
    save_id: Callable[[str, str], Awaitable[None]] | None = field(
        default=None, repr=False
    )
    quote: Money | None = None
    enhancement_authorized: bool = False
    reference_bytes: tuple[bytes, ...] = field(default=(), repr=False)
    attempt: int = 1


class EstimateContext(Context):
    __slots__ = ()


@dataclass(frozen=True, slots=True)
class QueryContext(Context):
    artifact_type: str = "single_image"
    expected_count: int = 1
    channel: str = "images"
    model: str | None = None
    execution_mode: str = "async"
    prior_status: str | None = None


@dataclass(frozen=True, slots=True)
class UploadContext(Context):
    content: bytes = field(default=b"", repr=False)
    authorized_digest: str | None = None
    model_limit: int = 50000000
    local_limit: int = 50000000


@dataclass(frozen=True, slots=True)
class UploadedAsset:
    url: str = field(repr=False)
    expires_at: float


@dataclass(frozen=True, slots=True)
class Artifact:
    image_index: int
    source_type: Literal["url", "inline"]
    source: str = field(repr=False)
    z_index: int | None = None
    is_background: bool | None = None


@dataclass(frozen=True, slots=True)
class ResultManifest:
    artifact_type: Literal[
        "single_image", "image_group", "layer_group", "animated_gif", "vector_svg"
    ]
    expected_count: int
    artifacts: tuple[Artifact, ...]
    warnings: tuple[str, ...] = ()

    @property
    def complete(self) -> bool:
        return (
            self.expected_count > 0
            and tuple(a.image_index for a in self.artifacts)
            == tuple(range(self.expected_count))
            and all(a.source for a in self.artifacts)
        )


@dataclass(frozen=True, slots=True)
class SubmissionReceipt:
    outcome: Literal["accepted", "completed", "rejected", "unknown"]
    provider: str
    remote_task_id: str | None = field(default=None, repr=False)
    provider_status: str | None = field(default=None, repr=False)
    result: ResultManifest | None = None
    error: str | None = None
    safe_retry: bool = False
    cause: str | None = None
    retry_after: int | None = None
    phase: str = "generation_submission"
    http_status: int | None = None
    enhancement_quota: str | None = None

    def __post_init__(self):
        if (
            (self.outcome == "accepted" and not (self.remote_task_id or "").strip())
            or (self.outcome == "completed") != (self.result is not None)
            or (self.outcome == "rejected" and not self.error)
            or (self.safe_retry and self.outcome != "rejected")
        ):
            raise Invalid("receipt")


State = Literal["pending", "running", "completed", "failed", "unknown"]


@dataclass(frozen=True, slots=True)
class RemoteTaskSnapshot:
    provider: str
    remote_task_id: str = field(repr=False)
    status: Literal["pending", "running", "completed", "failed", "unknown"]
    provider_status: str = field(repr=False)
    result: ResultManifest | None = None
    usage: tuple[tuple[str, str], ...] = ()
    error: str | None = None


@runtime_checkable
class GenerationProvider(Protocol):
    async def submit(
        self, request: PreparedGenerationRequest, context: SubmissionContext
    ) -> SubmissionReceipt: ...


@runtime_checkable
class QueryableProvider(Protocol):
    async def query(
        self, remote_task_id: str, context: QueryContext
    ) -> RemoteTaskSnapshot: ...


@runtime_checkable
class PricingProvider(Protocol):
    async def estimate(
        self, request: PreparedGenerationRequest, context: EstimateContext
    ) -> CostEstimate: ...


@runtime_checkable
class UploadProvider(Protocol):
    async def upload(
        self, asset: VerifiedAsset, context: UploadContext
    ) -> UploadedAsset: ...
