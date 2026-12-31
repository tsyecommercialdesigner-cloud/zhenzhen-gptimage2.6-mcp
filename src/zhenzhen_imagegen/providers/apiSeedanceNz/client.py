"""Seedance contract adapter. The transport is injected, never created here."""

import asyncio
import io
from collections.abc import Awaitable, Callable
from dataclasses import replace
from hashlib import sha256

from PIL import Image

from ...domain.models import SEED, Invalid, Model
from ..contracts import (
    Context,
    PreparedGenerationRequest,
    QueryContext,
    RemoteTaskSnapshot,
    SubmissionContext,
    SubmissionReceipt,
    UploadedAsset,
)
from ..errors import rejected, unknown
from ..network import API, NetworkError, Reply
from .encoding import encode
from .responses import accepted, price, snapshot, url

Transport = Callable[[str, dict, Context], Awaitable[tuple[int, dict]]]


def receipt(model: Model, status: int, body: dict):
    return (
        accepted(model, Reply(status, body))
        if isinstance(body, dict)
        else unknown(SEED)
    )


class Client:
    def __init__(self, model: Model, send: Transport):
        if model.route.provider != SEED:
            raise Invalid("provider")
        self.model, self.send = model, send

    async def submit(
        self, request: PreparedGenerationRequest, context: SubmissionContext
    ) -> SubmissionReceipt:
        body = encode(self.model, request)
        try:
            status, response = await self.send("submit", body, context)
        except (TimeoutError, OSError):
            return unknown(SEED)
        return receipt(self.model, status, response)

    async def query(
        self, remote_task_id: str, context: QueryContext
    ) -> RemoteTaskSnapshot:
        status, body = await self.send("query", {"id": remote_task_id}, context)
        if status != 200:
            raise Invalid("response", (), "RESPONSE_INVALID")
        return snapshot(self.model, remote_task_id, body)


class Adapter:
    def __init__(self, model: Model, api: API):
        if model.route.provider != SEED or api.account.provider != SEED:
            raise Invalid("provider")
        self.model, self.api = model, api

    def check_wire_size(self, request):
        import json

        from ...domain.resources import MIB, Limit

        length = len(
            json.dumps(
                encode(self.model, request),
                ensure_ascii=False,
                separators=(",", ":"),
                allow_nan=False,
            ).encode()
        )
        if length > MIB:
            raise Limit("RESOURCE_LIMIT_EXCEEDED", length, MIB)

    async def submit(
        self, request: PreparedGenerationRequest, context: SubmissionContext
    ):
        body = encode(self.model, request)
        maximum = request.request.max_cost
        if maximum and (
            not context.quote
            or context.quote.currency != maximum.currency
            or context.quote.amount > maximum.amount
        ):
            raise Invalid("max_cost")
        if body.get("enhance_prompt") and not context.enhancement_authorized:
            raise Invalid("enhance_prompt", (), "AUTHORIZATION_REQUIRED")
        try:
            return accepted(
                self.model,
                await self.api.request("submit", context, body, maximum=maximum),
            )
        except NetworkError as exc:
            if exc.header and exc.cause not in (
                "EVIDENCE_WRITE_FAILED",
                "CONFLICTING_TASK_ID",
            ):
                return SubmissionReceipt("accepted", SEED, exc.header, cause=exc.cause)
            if exc.safe:
                return replace(
                    rejected(SEED, exc.cause),
                    cause=exc.cause,
                    safe_retry=context.attempt < 3,
                )
            return replace(unknown(SEED), cause=exc.cause)

    async def query(self, remote_task_id: str, context: QueryContext):
        if context.model and context.model != self.model.route.model:
            raise Invalid("model")
        reply = await self.api.request("query", context, remote=remote_task_id)
        check(reply, "query")
        return snapshot(
            self.model,
            remote_task_id,
            reply.body,
            context.artifact_type,
            context.expected_count,
            context.prior_status,
        )

    async def estimate(self, request, context):
        reply = await self.api.request("estimate", context, encode(self.model, request))
        check(reply, "estimate")
        return price(reply.body)

    def upload_limit(self, context):
        return min(
            10000000 if self.model.encoder == "nano_banana_3" else 50000000,
            context.model_limit,
            context.local_limit,
        )

    async def upload(self, asset, context):
        self.api.check(context)
        data = context.content
        if (
            not context.authorized_digest
            or context.authorized_digest != asset.identity
            or sha256(data).hexdigest() != asset.identity
        ):
            raise Invalid("references", (), "AUTHORIZATION_REQUIRED")
        if not 0 < len(data) <= self.upload_limit(context):
            raise Invalid("bytes")
        mime = asset.mime_type
        ext = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}.get(mime)
        if not ext:
            raise Invalid("mime_type")
        await getattr(self.api, "decode", asyncio.to_thread)(validate_file, data, mime)
        async with self.api.upload_slots:
            reply = await self.api.request(
                "upload", context, upload=("asset." + ext, data, mime)
            )
        check(reply, "upload")
        doc = reply.body
        link = url(doc.get("url"))
        seconds = doc.get("expires_in")
        if (
            not link
            or doc.get("file_type") != "image"
            or type(doc.get("size")) is not int
            or doc["size"] != len(data)
            or type(seconds) is not int
            or not 1800 < seconds <= 86400
        ):
            raise NetworkError("upload", "INVALID_PROVIDER_RESPONSE")
        return UploadedAsset(link, self.api.wall_clock() + seconds)


def validate_file(data, mime):
    try:
        with Image.open(io.BytesIO(data), formats=("PNG", "JPEG", "WEBP")) as im:
            if (
                Image.MIME.get(im.format or "") != mime
                or im.width * im.height > 67108864
                or getattr(im, "is_animated", False)
            ):
                raise Invalid("references")
            im.load()
    except (Image.DecompressionBombError, OSError, ValueError, SyntaxError):
        raise Invalid("references") from None


def check(reply, op):
    if reply.status != 200:
        raise NetworkError(
            op,
            {
                401: "AUTHENTICATION_FAILED",
                403: "ACCESS_DENIED",
                404: "REMOTE_NOT_FOUND",
                429: "RATE_LIMITED",
            }.get(reply.status, "PROVIDER_ERROR"),
            status=reply.status,
            retry_after=reply.retry_after,
        )
