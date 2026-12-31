"""T8 contract bridge. Existing transport owns encoding and channel parsing."""

import json
import re
from base64 import b64encode
from collections.abc import Awaitable, Callable
from dataclasses import replace
from types import SimpleNamespace

from ...domain.models import T8, Invalid
from ..contracts import (
    Artifact,
    PreparedGenerationRequest,
    QueryContext,
    RemoteTaskSnapshot,
    ResultManifest,
    State,
    SubmissionContext,
    SubmissionReceipt,
)
from ..errors import rejected, unknown
from ..network import API, NetworkError
from .responses import ProviderError, build_request, parse_response

LegacySend = Callable[
    [dict, SubmissionContext], Awaitable[tuple[int, dict | ResultManifest]]
]


class Client:
    def __init__(self, send: LegacySend):
        self.send = send

    async def submit(
        self, request: PreparedGenerationRequest, context: SubmissionContext
    ) -> SubmissionReceipt:
        req = request.request
        if req.route.provider != T8 or request.links or req.overlay:
            raise Invalid("request")
        options = json.loads(req.options_json)
        fields = [
            "channel",
            "execution_mode",
            "width",
            "height",
            "size",
            "size_policy",
            "output_format",
            "frame_count",
            "frame_duration_ms",
            "svg_model",
            "svg_reasoning_effort",
        ]
        if set(options) - set(fields):
            raise Invalid("request")
        snapshot = {
            **options,
            "provider": "t8-star",
            "resolved_model": req.route.model,
            "prompt": req.prompt,
            "reference_hashes": tuple(asset.identity for asset in req.references),
        }
        try:
            status, body = await self.send(snapshot, context)
        except (TimeoutError, OSError):
            return unknown(T8)
        if (
            status == 400
            and options.get("channel") == "chat"
            and isinstance(body, dict)
        ):
            error = body.get("error")
            if (
                isinstance(error, dict)
                and error.get("message")
                == "This model is not supported on the Chat Completions endpoint"
            ):
                return rejected(T8, "CHAT_MODEL_UNSUPPORTED")
        if status in (400, 401, 403, 422):
            return rejected(T8)
        if status != 200:
            return unknown(T8)
        if options.get("execution_mode") == "async":
            key = body.get("task_id") if isinstance(body, dict) else None
            if isinstance(key, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", key):
                return SubmissionReceipt("accepted", T8, key)
        elif isinstance(body, ResultManifest) and body.artifacts:
            return SubmissionReceipt("completed", T8, result=body)
        return unknown(T8)


def manifest(channel, doc, kind):
    try:
        parsed = parse_response(channel, json.dumps(doc, default=str).encode())
    except ProviderError:
        return None
    items = tuple(
        Artifact(
            i,
            "inline" if img.data else "url",
            b64encode(img.data).decode() if img.data else img.url or "",
        )
        for i, img in enumerate(parsed.images)
    )
    return ResultManifest("image_group" if len(items) > 1 else kind, len(items), items)


class Adapter:
    def __init__(self, model, api: API):
        if model.route.provider != T8 or api.account.provider != T8:
            raise Invalid("provider")
        self.model, self.api = model, api

    async def submit(
        self, request: PreparedGenerationRequest, context: SubmissionContext
    ):
        if self.model.route != request.request.route:
            raise Invalid("model")

        async def send(snapshot, ctx):
            source = SimpleNamespace(
                **{
                    "channel": "images",
                    "width": None,
                    "height": None,
                    "size": None,
                    "output_format": None,
                    "svg_model": None,
                    "svg_reasoning_effort": None,
                    "frame_count": None,
                    "frame_duration_ms": None,
                    **snapshot,
                }
            )
            _, payload = build_request(source, ctx.reference_bytes)
            asynchronous = snapshot.get("execution_mode") == "async"
            if asynchronous and (
                source.channel != "images"
                or source.output_format != "gif"
                or source.resolved_model != "gpt-image-2.6-flare"
            ):
                raise Invalid("execution_mode")
            reply = await self.api.request(
                "submit" if asynchronous else source.channel, ctx, payload
            )
            if reply.status != 200 or asynchronous:
                return reply.status, reply.body
            kind = {"gif": "animated_gif", "svg": "vector_svg"}.get(
                source.output_format, "single_image"
            )
            return reply.status, manifest(source.channel, reply.body, kind) or {}

        try:
            return await Client(send).submit(request, context)
        except NetworkError as exc:
            if exc.safe:
                return replace(
                    rejected(T8, exc.cause),
                    cause=exc.cause,
                    safe_retry=context.attempt < 3,
                )
            return replace(unknown(T8), cause=exc.cause)

    async def query(self, remote_task_id: str, context: QueryContext):
        if (
            self.model.route.model != "gpt-image-2.6-flare"
            or context.model not in (None, self.model.route.model)
            or context.channel != "images"
            or context.execution_mode != "async"
            or context.artifact_type != "animated_gif"
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", remote_task_id)
        ):
            raise Invalid("remote_task_id")
        reply = await self.api.request("query", context, remote=remote_task_id)
        if reply.status != 200:
            raise NetworkError(
                "query",
                "PROVIDER_ERROR",
                status=reply.status,
                retry_after=reply.retry_after,
            )
        data = reply.body.get("data")
        if (
            not isinstance(data, dict)
            or data.get("task_id") != remote_task_id
            or not isinstance(data.get("status"), str)
        ):
            raise Invalid("response", (), "RESPONSE_INVALID")
        raw = data["status"]
        states: dict[str, State] = {
            "NOT_START": "pending",
            "SUBMITTED": "pending",
            "IN_PROGRESS": "running",
            "SUCCESS": "completed",
            "FAILURE": "failed",
        }
        state = states.get(raw, "unknown")
        if (
            context.prior_status in ("completed", "failed")
            and context.prior_status != state
        ):
            raise Invalid("status", (), "STALE_RESPONSE")
        result = (
            manifest("images", data.get("data"), "animated_gif")
            if state == "completed"
            else None
        )
        return RemoteTaskSnapshot(
            T8,
            remote_task_id,
            state,
            raw,
            result,
            error="RESPONSE_INVALID" if state == "unknown" else None,
        )
