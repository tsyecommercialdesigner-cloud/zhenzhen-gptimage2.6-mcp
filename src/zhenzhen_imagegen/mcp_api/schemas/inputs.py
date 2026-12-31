"""Strict public JSON shapes. Preserve omitted controls via model_fields_set."""

from pathlib import PurePosixPath, PureWindowsPath
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ...domain.models import TaskStatus

Text = Annotated[str, Field(min_length=1, pattern=r"\S")]
Key = Annotated[Text, Field(max_length=128)]
Index = Annotated[int, Field(ge=0, le=5)]
Timeout = Annotated[int, Field(ge=1, le=120)]
Code = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
Effort = Literal["none", "minimal", "low", "medium", "high", "xhigh", "max"]


class Input(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class Budget(Input):
    amount: str = Field(
        pattern=r"^[0-9]+(\.[0-9]+)?$",
        description="Non-negative decimal string, no rounding.",
    )
    currency: Text


class Reference(Input):
    local_path: Text | None = None
    url: Text | None = None
    task_id: Text | None = None
    image_index: Index | None = None
    role: str | None = None

    @model_validator(mode="after")
    def source(self):
        if sum(bool(v) for v in (self.local_path, self.url, self.task_id)) != 1 or bool(
            self.task_id
        ) != (self.image_index is not None):
            raise ValueError("choose local_path, url or task_id with image_index")
        if self.local_path and not (
            PureWindowsPath(self.local_path).is_absolute()
            or PurePosixPath(self.local_path).is_absolute()
        ):
            raise ValueError("absolute local path required")
        return self


class Reasoning(Input):
    effort: Effort


class Svg(Input):
    model: Text
    reasoning: Reasoning | None = None


class ImageRequestFields(Input):
    provider: Text | None = Field(
        None, description="apiSeedanceNz or aiT8starOrg. Omit to infer from model."
    )
    model: Text | None = Field(
        None,
        description="Full model ID. Omit only with a configured default or legacy family.",
    )
    prompt: Text | None = Field(
        None, description="Prompt or template_code. Optional for layer decomposition."
    )
    template_code: Code | None = None
    template_variables: dict[Code, str] | None = None
    references: list[Reference] | None = Field(
        None,
        max_length=16,
        description="Ordered assets. GIF and SVG are text only. See get_model_info for model limits.",
    )
    mask: Reference | None = None
    markup: Reference | None = None
    size: Text | None = Field(
        None,
        description="Supported ratio, auto, or width x height in pixels such as 1536x1024. Omit to preserve native behavior.",
    )
    resolution: Text | None = Field(
        None, description="Model-specific tier from 0.5k to 8k, case insensitive."
    )
    output_format: Literal["png", "jpeg", "webp", "gif", "svg"] | None = None
    output_compression: int | None = Field(
        None, ge=0, le=100, description="JPEG or WebP compression only."
    )
    quality: Literal["auto", "low", "medium", "high", "xhigh", "max"] | None = None
    background: Literal["auto", "transparent", "opaque"] | None = None
    moderation: Literal["low", "auto"] | None = None
    complexity: Literal["low", "medium", "high"] | None = None
    n: int | None = Field(
        None,
        ge=1,
        le=2,
        description=(
            "Default 1. For 2 follow get_model_info.double_example exactly. Text only, "
            "1k, no enhancement or extra options. G 2.5/2.6 flare and sunburst: "
            "1:1 PNG, low for 2.5, medium for 2.6. NB 2 Lite: 16:9, omit format and quality."
        ),
    )
    frame_count: int | None = Field(None, ge=2, le=16)
    frame_duration_ms: int | None = Field(None, ge=20, multiple_of=10)
    svg: Svg | None = None
    num_layers: int | None = Field(None, ge=3, le=6)
    layers: list[Text] | None = Field(
        None,
        min_length=3,
        max_length=6,
        description="Background first. Do not combine with num_layers.",
    )
    nsfw_check: bool | None = None
    enhance_prompt: bool | None = Field(
        None, description="Paid enhancement needs separate authorization."
    )
    enhance_style: Text | None = None
    max_cost: Budget | None = None
    family: Literal["flare", "sunburst"] | None = None
    channel: Literal["images", "flux", "chat"] | None = None
    width: int | None = Field(None, ge=1, le=4096)
    height: int | None = Field(None, ge=1, le=4096)
    explicit_model: Text | None = None
    execution_mode: Literal["sync", "async"] | None = None
    size_policy: Literal["strict", "accept_actual"] | None = None
    svg_model: Text | None = None
    svg_reasoning_effort: Effort | None = None


class ImageEstimateRequest(ImageRequestFields):
    idempotency_key: Key | None = Field(
        None,
        description="Optional lookup for a previous intent. Never rotate to retry unknown delivery.",
    )


class GenerationRequestInput(ImageRequestFields):
    idempotency_key: Key = Field(
        description="1–128 characters per intent. Reuse the same key for replay."
    )


class Estimate(Input):
    request: ImageEstimateRequest


class Estimates(Input):
    requests: list[ImageEstimateRequest] = Field(min_length=1, max_length=20)


class Controls(Input):
    wait: bool = Field(
        False, description="Wait locally. Omission retains legacy waiting behavior."
    )
    timeout_seconds: Timeout = 60


class Generate(Controls):
    request: GenerationRequestInput


class Batch(Controls):
    requests: list[GenerationRequestInput] = Field(min_length=1, max_length=20)
    max_total_cost: Budget | None = None


class Task(Input):
    task_id: Text


class Lookup(Input):
    task_id: Text | None = None
    idempotency_key: Key | None = None
    include_events: bool = False
    event_limit: int = Field(20, ge=1, le=100)

    @model_validator(mode="after")
    def one(self):
        if bool(self.task_id) == bool(self.idempotency_key):
            raise ValueError("exactly one task identity")
        return self


class Wait(Input):
    task_ids: list[Text] | None = Field(None, min_length=1, max_length=20)
    batch_id: Text | None = None
    timeout_seconds: Timeout = 60
    return_when: Literal["all", "any"] = "all"

    @model_validator(mode="after")
    def one(self):
        if bool(self.task_ids) == bool(self.batch_id):
            raise ValueError("exactly one target")
        return self


class Page(Input):
    limit: int = Field(20, ge=1, le=100)
    cursor: Text | None = None


class ListTasks(Page):
    status: Annotated[str, Field(pattern="^(" + "|".join(TaskStatus) + ")$")] | None = (
        None
    )
    batch_id: Text | None = None
    provider: Literal["apiSeedanceNz", "aiT8starOrg", "t8-star"] | None = None
    model: Text | None = None
    created_from: Text | None = None
    created_to: Text | None = None


class Capabilities(Input):
    provider: Text | None = None


class ModelInfo(Capabilities):
    model: Text
