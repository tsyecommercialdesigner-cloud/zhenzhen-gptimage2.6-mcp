"""Prepare only the explicitly authorized local inputs. No generation or implicit fetching."""

import asyncio
import time
from dataclasses import replace

from ..domain.models import Invalid
from ..providers.contracts import UploadContext
from ..repository import protected
from .planning import prepare


async def prepare_links(
    item,
    adapter,
    worker,
    locks,
    context: UploadContext,
    authorize,
    read,
    *,
    now=time.time,
    upload=None,
    validity=None,
):
    req = item.request
    assets = (*req.references, *((req.overlay[1],) if req.overlay else ()))
    direct = dict(item.direct_links)
    if (
        context.credential_identity != adapter.api.account.identity
        or adapter.model.route != req.route
    ):
        raise Invalid("provider", (), "CREDENTIAL_IDENTITY_MISMATCH")

    for index, asset in enumerate(assets):
        if not await authorize(req, index, asset):
            raise Invalid("references", (), "AUTHORIZATION_REQUIRED")

    async def transfer(index, asset):
        if asset.identity in direct:
            return asset.identity, direct[asset.identity]
        key = (req.route.provider, context.credential_identity, asset.identity)
        async with locks.serial(key):
            if not await authorize(req, index, asset):
                raise Invalid("references", (), "AUTHORIZATION_REQUIRED")
            old = await worker.run(
                protected.cached, key, int(now() * 1000), adapter.upload_limit(context)
            )
            if old:
                if validity is not None:
                    cached = await worker.fetchone(
                        "SELECT reusable_until FROM upload_cache WHERE upload_id=? AND invalidated_at IS NULL",
                        (old[0],),
                    )
                    if not cached:
                        raise Invalid("references", (), "REFERENCE_URL_EXPIRED")
                    validity.append(cached[0])
                return asset.identity, old[1]
            size = 0

            async def send():
                nonlocal size
                payload = await read(asset)
                size = len(payload)
                return await adapter.upload(
                    asset,
                    replace(context, content=payload, authorized_digest=asset.identity),
                )

            result = await upload(index, send) if upload else await send()
            stamp = int(now() * 1000)
            saved = await worker.run(
                protected.save_upload,
                key,
                stamp,
                result.url,
                int(result.expires_at - stamp / 1000),
                asset.mime_type,
                size,
            )
            if validity is not None:
                validity.append(int(result.expires_at * 1000) - 1800000)
            return asset.identity, saved[1] if saved else result.url

    async with asyncio.timeout_at(context.deadline):
        results = await asyncio.gather(
            *(transfer(i, a) for i, a in enumerate(assets)), return_exceptions=True
        )
    links = {}
    for result in results:
        if isinstance(result, BaseException):
            raise result
        links[result[0]] = result[1]
    return prepare(req, links)
