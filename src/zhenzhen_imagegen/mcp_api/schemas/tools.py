"""Tool input inventory independent of FastMCP registration."""

from typing import Literal

from pydantic import Field, model_validator

from ...domain.models import Invalid
from .examples import EXAMPLES
from .inputs import (
    Batch,
    Capabilities,
    Code,
    Estimate,
    Estimates,
    Generate,
    Index,
    Input,
    ListTasks,
    Lookup,
    ModelInfo,
    Page,
    Task,
    Text,
    Wait,
)


class Indexed(Task):
    image_index: Index = 0


class Image(Indexed):
    include_preview: bool = True


class Export(Indexed):
    destination: Text = Field(max_length=4096)


class Group(Task):
    destination_dir: Text
    filename_prefix: Text | None = None


class ExportItem(Task):
    image_index: Index
    filename: Text


class Items(Input):
    items: list[ExportItem] = Field(min_length=1, max_length=120)
    destination_dir: Text


class Gif(Task):
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    width: int = Field(ge=1)
    height: int = Field(ge=1)


class Static(Task):
    candidate_digest: str = Field(pattern=r"^[0-9a-f]{64}$")


class Closed(Export):
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class Close(Task):
    expected_status: Literal["unknown", "recovery_pending", "closed"]
    reason: Text = Field(max_length=1024)
    release_unresolved_slot: bool = False


class Template(Input):
    code: Code


class Variable(Input):
    name: Code
    required: bool
    default: str | None = None

    @model_validator(mode="after")
    def check_default(self):
        if self.required and self.default is not None:
            raise ValueError("required variable with default")
        return self


class Save(Template):
    content: Text
    variables: list[Variable]
    expected_version: int | None = Field(None, ge=1)

    @model_validator(mode="after")
    def check_content(self):
        if len(self.content.encode()) > 32768 or len(
            {v.name for v in self.variables}
        ) != len(self.variables):
            raise ValueError("invalid template")
        return self


class Render(Template):
    variables: dict[Code, str]


class Templates(Page):
    query: str | None = None


class Cleanup(Input):
    before: Text | None = None
    keep_latest: int | None = Field(None, ge=0, le=1000000)

    @model_validator(mode="after")
    def one(self):
        if (self.before is None) == (self.keep_latest is None):
            raise ValueError("exactly one filter")
        return self


class Plan(Input):
    plan_id: str = Field(pattern=r"^[0-9a-f]{32}$")


class Policy(Input):
    enabled: bool


TOOLS: dict[str, type[Input]] = {
    "list_providers": Input,
    "get_capabilities": Capabilities,
    "get_model_info": ModelInfo,
    "estimate_image_cost": Estimate,
    "estimate_batch_cost": Estimates,
    "generate_image": Generate,
    "generate_batch": Batch,
    "wait_image_tasks": Wait,
    "get_task": Lookup,
    "list_tasks": ListTasks,
    "get_image": Image,
    "export_image": Export,
    "export_images": Group,
    "export_artifacts": Items,
    "recover_task": Task,
    "accept_gif_size": Gif,
    "accept_static_size": Static,
    "close_task": Close,
    "inspect_closed_artifact": Indexed,
    "export_closed_artifact": Closed,
    "save_prompt_template": Save,
    "get_prompt_template": Template,
    "list_prompt_templates": Templates,
    "render_prompt_template": Render,
    "get_runtime_status": Input,
    "preview_cleanup": Cleanup,
    "authorize_cleanup": Plan,
    "execute_cleanup": Plan,
    "get_retention_policy": Input,
    "set_retention_policy": Policy,
}

DESCRIPTIONS = {
    "background": "Model-specific background. JPEG excludes transparent.",
    "batch_id": "Local batch identity. For wait, omit task_ids when supplied.",
    "before": "Creation time cutoff. Do not combine with keep_latest.",
    "candidate_digest": "Digest from the current legacy recovery candidate.",
    "channel": "Legacy T8 only. Defaults to images. Flux rejects references. Chat cannot set size.",
    "code": "Template short code. Letters, digits, underscore or hyphen.",
    "complexity": "Official G 2.6 static composition detail, independent of quality.",
    "content": "Template text, at most 32 KiB UTF-8.",
    "created_from": "Start of the local task creation time filter.",
    "created_to": "End of the local task creation time filter.",
    "currency": "Quote currency. Currency conversion is not supported.",
    "cursor": "Opaque continuation token returned by the previous page.",
    "default": "Optional template variable fallback. Omit for required variables.",
    "destination": "Full local file path for a verified original.",
    "destination_dir": "Local destination directory for all selected files.",
    "effort": "SVG drawing model reasoning setting.",
    "enabled": "True requires separate retention approval. False stops new automatic deletions.",
    "execution_mode": "Legacy T8 protocol, independent of local wait. Async only for base flare images GIF.",
    "expected_status": "Last observed unresolved status. Recheck before closing.",
    "expected_version": "Template revision required for an optimistic update.",
    "explicit_model": "Legacy T8 model matching family and long-edge tier.",
    "filename": "One destination filename for this original, not a directory.",
    "filename_prefix": "Optional group prefix. Defaults to the full task ID.",
    "height": "Pixel height. Match the candidate when accepting a GIF.",
    "width": "Pixel width. Match the candidate when accepting a GIF.",
    "idempotency_key": "Original local intent key. Supply instead of task_id.",
    "include_preview": "Return a preview when available. Never regenerate.",
    "items": "1–120 explicit task, index and filename mappings.",
    "keep_latest": "Keep this many newest eligible originals. Omit before.",
    "limit": "Page size, 1–100.",
    "local_path": "Absolute local image path. Seedance upload requires authorization.",
    "model": "Full registered model ID. For nested SVG use the drawing model.",
    "moderation": "Moderation level for supported official static branches.",
    "name": "Template variable identifier, unique within a template.",
    "nsfw_check": "G 2.5 lowprice safety check switch.",
    "plan_id": "Exact cleanup plan returned by preview_cleanup.",
    "provider": "Registered service ID, such as apiSeedanceNz or aiT8starOrg.",
    "quality": "Independent image quality option. Does not change resolution.",
    "query": "Search text for local prompt templates.",
    "reason": "User-confirmed reason to close this unresolved task.",
    "reasoning": "Optional nested SVG drawing options.",
    "required": "Whether rendering must supply this variable.",
    "return_when": "Stop waiting when all or any selected tasks reach the return condition.",
    "sha256": "SHA-256 of the inspected candidate, in lowercase hex.",
    "size_policy": "Legacy T8 GIF dimension acceptance policy.",
    "status": "Local task status filter, independent of remote provider status.",
    "svg": "SVG options only. Seedance requires model gpt-5.4-mini.",
    "svg_model": "Legacy T8 SVG drawing model, not the generation route.",
    "svg_reasoning_effort": "Legacy T8 SVG reasoning effort.",
    "task_ids": "1–20 local task IDs, mutually exclusive with batch_id.",
    "template_code": "Use a saved prompt instead of prompt.",
    "template_variables": "String substitutions for template_code only.",
    "url": "Public HTTP(S) file link, no login, share page or base64.",
    "variables": "Declared variables when saving, string substitutions when rendering.",
    "task_id": "Local task ID, not a remote ID or idempotency key.",
    "image_index": "Zero-based index, 0–5 for layers. Must exist.",
    "event_limit": "Maximum recent sanitized events, 1–100. Only used with include_events.",
    "include_events": "Opt in to safe task events. Default false.",
    "timeout_seconds": "Local wait in seconds, 1–120. Does not cancel work.",
    "references": "Ordered local originals or public URLs. No base64. Omit for GIF and SVG.",
    "role": "Local hint only, never sent.",
    "request": "One generation intent. See get_model_info for model-specific constraints.",
    "requests": "1–20 intents. Distinct keys for new tasks.",
    "frame_count": "Official GIF frame count, 2–16.",
    "frame_duration_ms": "Official GIF duration per frame, at least 20 ms, step 10.",
    "mask": "Aligned PNG for official 2.6 static edits. Excludes markup.",
    "markup": "Aligned PNG for official 2.6 static edits. Excludes mask.",
    "family": "Legacy T8 routing only. Do not mix with model.",
    "max_cost": "Per-image task estimate ceiling, excludes enhancement.",
    "max_total_cost": "Single currency batch estimate ceiling. Excludes enhancement.",
    "output_format": "Only if advertised by get_model_info. SVG requires svg.model.",
    "enhance_style": "Style ID requires enhance_prompt=true.",
    "num_layers": "3–6 including background, mutually exclusive with layers.",
    "release_unresolved_slot": "Separate confirmation required to release unresolved capacity.",
}


def schema(tool: str) -> dict:
    result = TOOLS[tool].model_json_schema()
    result["examples"] = [EXAMPLES[tool]]
    for obj in (result, *result.get("$defs", {}).values()):
        for name, prop in obj.get("properties", {}).items():
            prop.setdefault(
                "description",
                DESCRIPTIONS.get(name, prop.get("description")),
            )
    return result


def action(tool: str, **arguments) -> dict:
    if tool not in TOOLS:
        raise Invalid("tool")
    TOOLS[tool].model_validate(arguments)
    return {"tool": tool, "arguments": arguments}
