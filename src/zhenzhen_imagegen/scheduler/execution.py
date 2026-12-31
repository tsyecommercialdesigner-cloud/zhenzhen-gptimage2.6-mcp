"""Leased work. The only entry that can emit a generation request is submit()."""

import asyncio
import json
import time
from dataclasses import replace
from typing import Literal

from ..artifacts.publication import promote
from ..domain.models import Invalid
from ..providers.contracts import QueryContext, ResultManifest, SubmissionContext
from ..providers.download_route import download_attempts
from ..providers.network import NetworkError
from ..repository import lifecycle as life
from ..repository import protected, receipts, results
from ..repository import queue as q


def kind(
    t,
) -> Literal[
    "single_image", "image_group", "layer_group", "animated_gif", "vector_svg"
]:
    if t["operation"] == "animated_gif":
        return "animated_gif"
    if t["operation"] == "vector_svg":
        return "vector_svg"
    if t["operation"] == "layer_decomposition":
        return "layer_group"
    return "image_group" if t["expected_count"] > 1 else "single_image"


def delay(failures, retry: int | None = 0, late=False):
    return max(60 if late else (5, 10, 20, 30)[min(3, failures)], retry or 0) * 1000


def lifetime(model):
    return (
        2
        if model in ("zhenzhen-image-nb-pro-lowprice", "zhenzhen-image-nb-2.1-lowprice")
        else 24
    ) * 3600000


async def submit(engine, t, prepared, quote, content):
    db = engine.db
    now = engine.now
    tid = t["task_id"]
    adapter = engine.bound(t)
    if not engine.open or now() >= t["deadline_at"]:
        return
    aid = await db.run(q.begin, t, now(), engine.instance)
    original = t["revision"] + 1
    head = body = None

    engine.trace(t, "generation_submission", aid)

    async def save(source, key):
        nonlocal head, body
        if source == "header":
            head = key
        else:
            body = key
        try:
            await db.run(q.evidence, t, aid, source, key, now())
        except q.DatabaseError:
            engine.mode = "maintenance_required"
            stamp = now()
            await asyncio.to_thread(
                receipts.store,
                engine.root,
                receipts.Receipt(
                    tid,
                    aid,
                    t["provider"],
                    t["credential_identity"],
                    key,
                    stamp,
                    stamp,
                    "header" if source == "header" else "body",
                ),
            )
            raise

    deadline = engine.end(t["deadline_at"])
    ctx = SubmissionContext(
        deadline,
        t["credential_identity"],
        t["upstream_idempotency_key"] or t["idempotency_key"],
        save,
        quote,
        bool(json.loads(prepared.request.options_json).get("enhance_prompt")),
        content,
        t["attempt_count"] + 1,
    )
    try:
        if not engine.open or deadline <= time.monotonic():
            await db.run(q.reject, t, aid, now(), "NOT_SENT", None)
            return
        async with asyncio.timeout_at(deadline):
            reply = await adapter.submit(prepared, ctx)
    except (TimeoutError, NetworkError, OSError, Invalid):
        await db.run(
            q.recover_submission,
            await db.run(q.read, tid),
            now(),
            int(engine.uniform(3000, 5000)),
        )
        return
    if reply.enhancement_quota is not None:
        await db.run(q.enhancement, t, reply.enhancement_quota)
    if reply.provider != t["provider"] or reply.outcome == "unknown":
        await db.run(
            life.mark_submission_unknown,
            tid,
            original,
            aid,
            now(),
            head,
            body,
            reply.http_status,
        )
    elif reply.outcome == "accepted":
        if not head and not body:
            await save("body", reply.remote_task_id)
        await db.run(
            q.recover_submission,
            await db.run(q.read, tid),
            now(),
            int(engine.uniform(3000, 5000)),
        )
    elif reply.outcome == "completed":
        await complete(engine, t, None, "completed", reply.result, aid)
    else:
        base = 2 ** t["attempt_count"]
        due = now() + int(
            1000 * max(engine.uniform(base, base * 2), reply.retry_after or 0)
        )
        if head or body:
            await db.run(
                life.mark_submission_unknown, tid, original, aid, now(), head, body
            )
        elif reply.safe_retry and ctx.attempt < 3 and due < t["deadline_at"]:
            await db.run(q.retry, t, aid, now(), due)
        else:
            await db.run(q.reject, t, aid, now(), reply.error, reply.http_status)


async def complete(engine, t, r, raw, result, aid=None, usage=()):
    if (
        not result
        or result.artifact_type != kind(t)
        or result.expected_count != t["expected_count"]
    ):
        result = ResultManifest(kind(t), t["expected_count"], ())
    stamp = engine.now()
    await engine.db.run(
        q.finalize,
        t,
        stamp,
        r,
        raw,
        result,
        stamp + lifetime(t["resolved_model"]),
        aid,
        usage,
    )
    engine.manifests[t["task_id"]] = result


async def query(engine, t, r, manual=False, refresh=False):
    now = engine.now
    tid = t["task_id"]
    late = now() >= t["deadline_at"]
    end = now() + 60000 if manual else t["deadline_at"] + (1800000 if late else 0)
    if not engine.open or now() >= end or not r or not r["credential_identity"]:
        return
    pause = problem = retry = None
    raw = r["remote_status"]
    state = "unknown"
    try:
        if (
            r["credential_identity"] != t["credential_identity"]
            or r["provider"] != t["provider"]
        ):
            raise Invalid("provider", (), "CREDENTIAL_IDENTITY_MISMATCH")
        context = QueryContext(
            engine.end(end),
            r["credential_identity"],
            kind(t),
            t["expected_count"],
            t["channel"] or "images",
            t["resolved_model"],
            t["provider_execution_mode"],
            r["normalized_status"],
        )
        engine.trace(t, "remote_polling", r["accepted_attempt_id"])
        async with asyncio.timeout_at(context.deadline):
            result = await engine.bound(t).query(r["remote_id"], context)
        if result.remote_task_id != r["remote_id"] or result.provider != t["provider"]:
            raise Invalid("remote_task_id")
        raw, state = result.provider_status, result.status
        if refresh:
            return result.result if state == "completed" else None
        if state == "completed":
            await complete(engine, t, r, raw, result.result, usage=result.usage)
            return
        if state == "failed":
            await engine.db.run(
                life.record_remote_terminal,
                tid,
                t["revision"],
                r["revision"],
                now(),
                raw,
                False,
                "remote_failed",
                result.error,
            )
            await engine.db.run(q.settlement, tid, now(), result.usage)
            return
        if state == "unknown":
            problem = "UNKNOWN_STATUS"
    except NetworkError as exc:
        problem, retry = exc.cause, exc.retry_after
        if exc.status in (401, 403) or (
            exc.status == 404
            and r["last_poll_error"] == problem
            and r["poll_failure_count"] >= 2
        ):
            pause = problem
    except Invalid as exc:
        if exc.code == "STATE_CONFLICT":
            raise
        problem = exc.code
        if problem == "CREDENTIAL_IDENTITY_MISMATCH":
            pause = problem
    except (TimeoutError, OSError):
        problem = "READ_TIMEOUT"
    if refresh:
        return None
    due = now() + delay(r["poll_failure_count"] if problem else 0, retry, late)
    if manual and now() >= t["deadline_at"] + 1800000:
        pause = "window_elapsed"
    await engine.db.run(q.defer_poll, t, r, now(), raw, state, due, problem, pause)
    engine.manual.pop(tid, None)


async def deliver(engine, t):
    from ..providers.contracts import Artifact

    db, root = engine.db, engine.root
    tid = t["task_id"]
    r = await db.run(q.remote, tid)
    end = engine.manual.get(
        tid,
        t["deadline_at"] + (1800000 if r and r["reconciliation_deadline_at"] else 0),
    )
    m = await db.fetchone("SELECT * FROM result_manifests WHERE task_id=?", (tid,))
    if not m:
        await db.run(q.missing, t, engine.now())
        return
    result = engine.manifests.get(tid)
    sources = {}
    valid = bool(m["expires_at"] and m["expires_at"] > engine.now())
    if valid or json.loads(m["manifest_json"]).get("contains_inline"):
        if result:
            sources = {a.image_index: a for a in result.artifacts}
        else:
            try:
                stored = await db.run(q.source_data, tid)
            except protected.Unavailable:
                stored = []
            for data in stored:
                sources[data["image_index"]] = Artifact(**data)
    if not valid:
        sources = {i: a for i, a in sources.items() if a.source_type == "inline"}
    files = []
    cause = None
    canvas = None
    mapping = {
        x["image_index"]: x.get("z_index")
        for x in json.loads(m["manifest_json"])["items"]
    }
    refreshed = False

    async def renew():
        nonlocal refreshed
        if refreshed or not r or not engine.open or engine.now() >= end:
            return
        refreshed = True
        async with engine.slot("query"):
            fresh = await query(engine, t, r, manual=True, refresh=True)
        if fresh and fresh.artifact_type == kind(t):
            if fresh.expected_count != t["expected_count"] or any(
                mapping.get(a.image_index, a.z_index) != a.z_index
                for a in fresh.artifacts
            ):
                raise Invalid("layers", (), "LAYER_INCOMPLETE")
            sources.update({a.image_index: a for a in fresh.artifacts})

    if kind(t) == "layer_group":
        prior = await db.fetchone(
            "SELECT width,height FROM image_artifacts WHERE task_id=? ORDER BY image_index LIMIT 1",
            (tid,),
        )
        if prior:
            canvas = (prior["width"], prior["height"])
    for i in range(t["expected_count"]):
        if await db.fetchone(
            "SELECT 1 FROM pending_image_artifacts WHERE task_id=? AND image_index=?",
            (tid, i),
        ):
            cause = "SIZE_MISMATCH"
            continue
        registered = await db.fetchone(
            "SELECT * FROM image_artifacts WHERE task_id=? AND image_index=?", (tid, i)
        )
        if registered:
            from ..artifacts.local import verify

            try:
                await asyncio.to_thread(verify, root, registered)
            except (OSError, ValueError):
                cause = "ARTIFACT_DIGEST_CONFLICT"
            if kind(t) == "layer_group":
                canvas = (registered["width"], registered["height"])
            continue
        f = await db.run(results.pending_file, tid, i)
        if f and not (root / f.path).exists():
            from ..artifacts.inspection import EXT

            if not (root / "images" / f"{tid}.{i}.{EXT[f.mime]}").exists():
                f = None
        try:
            if not f and hasattr(engine.fetch, "resume"):
                f = await engine.fetch.resume(t, i)
                if f:
                    await db.run(
                        results.checkpoint, root, tid, t["revision"], f, engine.now()
                    )
            if not f:
                if i not in sources:
                    await renew()
                if i not in sources:
                    if m["expires_at"] and m["expires_at"] <= engine.now():
                        cause = "RESULT_URL_EXPIRED"
                    continue

                async def download(index=i):
                    return await engine.fetch(t, sources[index], engine.end(end))

                with download_attempts():
                    try:
                        f = await engine.retry(t, "download", i, end, download)
                    except NetworkError as exc:
                        if exc.cause != "RESULT_URL_EXPIRED" or refreshed:
                            raise
                        expired = sources.pop(i)
                        await renew()
                        if i not in sources or sources[i] == expired:
                            raise
                        f = await engine.retry(t, "download", i, end, download)
                if f.index != i:
                    raise Invalid("index")
                await db.run(
                    results.checkpoint, root, tid, t["revision"], f, engine.now()
                )
            if kind(t) == "layer_group":
                if canvas and canvas != (f.width, f.height):
                    raise Invalid("layers", (), "LAYER_CANVAS_MISMATCH")
                canvas = (f.width, f.height)
            suffix = {"image/jpeg": "jpg", "image/svg+xml": "svg"}.get(
                f.mime, f.mime.split("/")[-1]
            )
            path = await asyncio.to_thread(
                promote, root, tid, i, f.path, f.digest, suffix or ""
            )
            published = replace(f, path=path)
            if json.loads(f.metadata).get("confirmation_required"):
                await db.run(
                    results.candidate,
                    root,
                    tid,
                    published,
                    "size_confirmation",
                    engine.now(),
                )
                cause = "SIZE_MISMATCH"
            else:
                files.append(published)
        except (Invalid, NetworkError, OSError, TimeoutError) as exc:
            if isinstance(exc, Invalid):
                cause = exc.code
            elif isinstance(exc, NetworkError):
                cause = {
                    "RESPONSE_TOO_LARGE": "ARTIFACT_TOO_LARGE",
                    "RESULT_URL_EXPIRED": "RESULT_URL_EXPIRED",
                    "DOWNLOAD_PROXY_INTERRUPTED": "DOWNLOAD_PROXY_INTERRUPTED",
                }.get(exc.cause, "ARTIFACT_DOWNLOAD_FAILED")
            else:
                cause = (
                    "DOWNLOAD_TIMEOUT"
                    if isinstance(exc, TimeoutError)
                    else "ARTIFACT_PERSIST_FAILED"
                )
            await db.run(
                q.record,
                t,
                "materialization_failure",
                engine.now(),
                dict(item=i, cause=cause, **getattr(exc, "details", {})),
            )
            continue
    await db.run(
        results.publish_artifacts, root, tid, t["revision"], files, engine.now(), cause
    )
    engine.manifests.pop(tid, None)
    engine.manual.pop(tid, None)
