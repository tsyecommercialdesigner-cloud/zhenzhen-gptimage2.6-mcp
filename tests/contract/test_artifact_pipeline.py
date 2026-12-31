"""Offline original lifecycle. Only synthetic images and isolated databases."""

import asyncio
import hashlib
import json
import os
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from PIL import Image
from test_scheduling import cmd, lab

from zhenzhen_imagegen.application.materialization import Originals
from zhenzhen_imagegen.artifacts import inspection as ins
from zhenzhen_imagegen.artifacts import local
from zhenzhen_imagegen.artifacts.space import Space
from zhenzhen_imagegen.domain.models import SEED, T8, Invalid, Route, VerifiedAsset
from zhenzhen_imagegen.domain.resources import (
    GIF,
    LARGE,
    LAYERS,
    MIB,
    STANDARD,
    SVG,
    Limit,
    reference_size,
    select,
    validate_inputs,
)
from zhenzhen_imagegen.mcp_api.views import failure
from zhenzhen_imagegen.providers.contracts import Artifact
from zhenzhen_imagegen.providers.download import Downloader
from zhenzhen_imagegen.repository import queue as q


def row(fmt="png", opts=None, **kw):
    data = {
        "task_id": str(uuid4()),
        "operation": "text_to_image",
        "expected_count": 1,
        "output_format": fmt,
        "width": None,
        "height": None,
        "resolution": None,
        "requested_size": None,
        "resolved_model": "zhenzhen-image-nb-3",
        "snapshot_json": json.dumps(
            {"request": {"options_json": json.dumps(opts or {})}}
        ),
        "status": "queued",
    }
    return {**data, **kw}


def image(size=(20, 20), fmt="PNG", alpha=255):
    buf = BytesIO()
    with Image.new("RGBA", size, (1, 2, 3, alpha)) as im:
        if fmt == "JPEG":
            im = im.convert("RGB")
        im.save(buf, fmt)
    return buf.getvalue()


@pytest.mark.parametrize("p", [STANDARD, LARGE, LAYERS, GIF, SVG])
def test_limits(p):
    p.dimensions(p.edge, 1)
    p.dimensions(4096, p.pixels // 4096)
    p.budget(p.count, p.single, p.total - p.single)
    for fn, args in [
        (p.dimensions, (1, p.edge + 1)),
        (p.dimensions, (p.edge, p.pixels // p.edge + 1)),
        (p.budget, (p.count + 1,)),
        (p.budget, (p.count, p.single + 1)),
        (p.budget, (p.count, p.single, p.total - p.single + 1)),
    ]:
        with pytest.raises(Limit):
            fn(*args)
    for model in ("zhenzhen-image-nb-3", "zhenzhen-image-nb-3-lowprice"):
        assert select(row(resolution="8K", resolved_model=model)) == LARGE
    for args in (
        {"operation": "layer_decomposition", "expected_count": 6},
        {"expected_count": 2},
        {"resolved_model": "other"},
    ):
        with pytest.raises(Limit):
            select({**row(resolution="8k"), **args})


def test_refs(tmp_path):
    assert reference_size(SEED, "", 50000000, 0, 8192, 8192) == 50000000
    for n in (50000001,):
        with pytest.raises(Limit, match="REFERENCE_TOO_LARGE"):
            reference_size(SEED, "", n, 0, 1, 1)
    with pytest.raises(Limit):
        reference_size(T8, "", 20 * MIB + 1, 0, 1, 1)
    with pytest.raises(Limit):
        reference_size(SEED, "zhenzhen-image-nb-3", 10000001, 0, 1, 1)
    with pytest.raises(Limit):
        reference_size(SEED, "", 1, 0, 8193, 8192)
    a = VerifiedAsset("a", "image/png", 1, 1, 16 * MIB)
    request = SimpleNamespace(
        route=Route(SEED, ""), prompt="🦋" * 32000, references=[a] * 16, overlay=None
    )
    assert validate_inputs(request) == 256 * MIB
    request.overlay = ("mask", a)
    with pytest.raises(Limit, match="REFERENCE_TOTAL_TOO_LARGE"):
        validate_inputs(request)
    request.references = [VerifiedAsset("link")]
    assert validate_inputs(request) == a.byte_size
    request.prompt += "字"
    with pytest.raises(Limit):
        validate_inputs(request)


@pytest.mark.parametrize(
    "code",
    [
        "RESOURCE_LIMIT_EXCEEDED",
        "INSUFFICIENT_DISK_SPACE",
        "REFERENCE_TOO_LARGE",
        "REFERENCE_TOTAL_TOO_LARGE",
        "ARTIFACT_TOO_LARGE",
        "PIXEL_LIMIT_EXCEEDED",
    ],
)
def test_codes(code):
    e = failure(Limit(code, 3, 2))["error"]
    assert (
        e["code"] == code
        and not e["generation_submitted"]
        and not e["retryable"]
        and e["details"]["available_bytes"] == 2
    )
    e = failure(
        Invalid("artifact", (), "ARTIFACT_UNAVAILABLE"), "artifact_download", cause=code
    )["error"]
    assert (
        e["cause"] == code
        and e["generation_submitted"]
        and not e["resubmit_allowed"]
        and e["phase"] == "materialization"
    )


def test_space(tmp_path):
    s = Space(tmp_path, lambda: (2048 + 192) * MIB)
    t = row()
    s.admit([(t, {}, True)] * 2)
    with pytest.raises(Limit):
        s.admit([(t, {}, True)] * 3)
    s.admit([(t, {0: 100}, False), (t, {}, True), (t, {}, True)])
    (tmp_path / "staging").mkdir()
    (tmp_path / "staging" / f"{t['task_id']}.0.{uuid4()}.partial").write_bytes(b"123")
    assert s.outstanding(t, {}) == 96 * MIB - 3


@pytest.mark.asyncio
async def test_atomic(tmp_path):
    async with lab(tmp_path) as h:
        h.s.space_check = Space(tmp_path, lambda: 2144 * MIB).admit
        with pytest.raises(Limit):
            await h.accept(cmd(2))
        assert not h.count
        ids = await h.accept(cmd())
        assert await h.accept(cmd()) == ids
        with pytest.raises(Limit):
            await h.accept(cmd(start=3))


@pytest.mark.parametrize("fmt", ["PNG", "JPEG", "WEBP"])
def test_bits(tmp_path, fmt):
    path = tmp_path / "test"
    path.write_bytes(image((796, 1024), fmt))
    meta = ins.inspect(path, row(width=800, height=1024), 0, "image/gif", ".gif")[3]
    assert set(meta["warnings"]) == {
        "MIME_MISMATCH",
        "SIZE_MISMATCH",
        "FORMAT_MISMATCH",
    }
    assert meta["warning_details"][-1]["delta"] == {"width": -4, "height": 0}
    for w in (1010, 1024):
        path.write_bytes(image((w, 1000)))
        for size in ("auto", "1:1", "1k"):
            assert bool(
                ins.inspect(path, row(requested_size=size), 0)[3]["warnings"]
            ) == (w == 1024 and size == "1:1")
    path.write_bytes(b"<html>not an image</html>")
    with pytest.raises(Invalid):
        ins.inspect(path, row(), 0)


def test_alpha(tmp_path):
    path = tmp_path / "a.png"
    path.write_bytes(image())
    with pytest.raises(Invalid, match="TRANSPARENCY_MISSING"):
        ins.inspect(path, row(opts={"background": "transparent"}), 0)
    for count in range(3, 7):
        t = row(operation="layer_decomposition", expected_count=count)
        for i, alpha in enumerate((255, 128, 0)):
            path.write_bytes(image(alpha=alpha))
            if not alpha:
                with pytest.raises(Invalid, match="EMPTY_LAYER"):
                    ins.inspect(path, t, i, z=10 + i, background=False)
            else:
                meta = ins.inspect(path, t, i, z=10 + i, background=i == 0)[3]
                assert meta["has_alpha_channel"] and meta["has_transparency"] == bool(i)
    im = Image.new("P", (2, 2), 0)
    im.putpalette([255, 0, 0, 0, 255, 0])
    im.putpixel((0, 0), 1)
    im.save(path, transparency=0)
    assert ins.inspect(path, row(opts={"background": "opaque"}), 0)[3]["warnings"] == [
        "UNEXPECTED_TRANSPARENCY"
    ]
    preview = ins.preview(path, "image/png")
    assert preview and preview[0] == "image/png"


def test_svg(tmp_path):
    path = tmp_path / "file"
    for body, code in [
        ("<script/>", "SVG_UNSAFE"),
        ('<path onclick="x"/>', "SVG_UNSAFE"),
        ('<image href="http://a"/>', "SVG_UNSAFE"),
        ("<text/>", "SVG_UNSUPPORTED"),
        ("<g>" * 128 + "</g>" * 128, "RESOURCE_LIMIT_EXCEEDED"),
        ("<g/>" * 100000, "RESOURCE_LIMIT_EXCEEDED"),
        ('<path d="' + "x" * (2 * MIB + 1) + '"/>', "RESOURCE_LIMIT_EXCEEDED"),
        ("<path", "IMAGE_DECODE_FAILED"),
    ]:
        path.write_text('<svg viewBox="0 0 24 12">' + body + "</svg>")
        with pytest.raises(Invalid, match=code):
            ins.inspect(path, row("svg"), 0)
    path.write_text('<svg viewBox="0 0 24 12"><path d="M1 1"/></svg>')
    assert ins.inspect(path, row("svg"), 0)[:2] == (24, 12)
    assert ins.preview(path, "image/svg+xml") is None
    preview = ins.preview(path, "image/svg+xml", lambda *_: Image.new("RGBA", (24, 12)))
    assert preview and preview[0] == "image/png"
    path.write_bytes(image())
    with pytest.raises(Invalid, match="VECTOR_MISSING"):
        ins.inspect(path, row("svg"), 0)


def test_gif(tmp_path):
    p = tmp_path / "a.gif"
    frames = [Image.new("RGB", (12, 12), (n, 0, 0)) for n in range(17)]
    frames[0].save(p)
    with pytest.raises(Invalid, match="ANIMATION_MISSING"):
        ins.inspect(p, row("gif"), 0)
    frames[0].save(
        p, save_all=True, append_images=frames[1:], duration=[0, 120] + [200] * 15
    )
    meta = ins.inspect(p, row("gif", width=14, height=14), 0)[3]
    assert (
        meta["confirmation_required"]
        and meta["frame_count"] == 17
        and meta["total_duration_ms"] is None
    )
    assert set(meta["warnings"]) == {
        "FRAME_DURATION_MISMATCH",
        "FRAME_COUNT_MISMATCH",
        "SIZE_MISMATCH",
        "LOOP_METADATA_MISSING",
    }
    p.write_bytes(p.read_bytes()[:-1])
    with pytest.raises(Invalid, match="IMAGE_TRUNCATED"):
        ins.inspect(p, row("gif"), 0)


from contextlib import asynccontextmanager

from test_scheduling import yes

from zhenzhen_imagegen.application.library import Library


@asynccontextmanager
async def delivered(root, data=None, *, content_type="image/jpeg", **opts):
    headers = {"content-length": "1"}
    if content_type is not None:
        headers["content-type"] = content_type
    payload = data or image((796, 1024))
    async with (
        lab(root) as h,
        httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(
                    200,
                    content=payload,
                    headers=headers,
                )
            )
        ) as client,
    ):
        files = Originals(h.db, root, Downloader(client))
        h.s.fetch = files
        try:
            tid = (await h.accept(cmd(**opts)))[0]
            await h.step()
            await h.step(5)
            await h.step()
            yield h, Library(files, yes, h.s.now), tid
        finally:
            files.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "header, recorded, mismatch",
    [
        (None, None, False),
        ("", None, False),
        ("  ; charset=utf-8", None, False),
        (" Image/PNG ; charset=UTF-8", "image/png", False),
        ("image/jpeg", "image/jpeg", True),
        ("application/octet-stream", "other", True),
    ],
)
async def test_download_mime(tmp_path, header, recorded, mismatch):
    async with delivered(tmp_path / "root", content_type=header, size="800x1024") as (
        h,
        lib,
        tid,
    ):
        event = await h.db.fetchone(
            "SELECT details_json FROM task_events WHERE event_type='received_file'"
        )
        assert json.loads(event[0])["mime"] == recorded
        data, _ = await lib.get_image(tid)
        assert data["complete"] and data["mime_type"] == "image/png"
        assert ("MIME_MISMATCH" in data["warnings"]) is mismatch
        assert "SIZE_MISMATCH" in data["warnings"]


@pytest.mark.asyncio
async def test_d05(tmp_path):
    async with delivered(tmp_path / "root", size="800x1024") as (h, lib, tid):
        data, preview = await lib.get_image(tid)
        assert data["complete"] and "SIZE_MISMATCH" in data["warnings"]
        assert preview and data["width"] == 796
        assert not (await lib.get_image(tid, 0, False))[1]
        target = tmp_path / "工作区" / "蓝杯"
        result = await lib.export_image(tid, target)
        p = target.with_suffix(".png")
        assert result["file_verified"] and result["host_access_verified"] is None
        assert hashlib.sha256(p.read_bytes()).hexdigest() == data["sha256"]
        assert (await lib.export_image(tid, p))["reused"]
        p.write_bytes(b"other")
        with pytest.raises(Invalid, match="DESTINATION_CONFLICT"):
            await lib.export_image(tid, p)
        assert p.read_bytes() == b"other"
        assert (await lib.export_images(tid, p.parent))["complete"]
        assert (p.parent / f"{tid}_00.png").read_bytes() == Path(
            data["local_path"]
        ).read_bytes()
        assert h.count == {"submit": 1, "query": 1}
        assert not await h.db.run(q.source_data, tid)


@pytest.mark.asyncio
async def test_preflight(tmp_path, monkeypatch):
    async with delivered(tmp_path / "root") as (h, lib, tid):
        entries = [
            {"task_id": tid, "image_index": 0, "filename": str(i)} for i in range(121)
        ]
        dest = tmp_path / "files"
        for bad in (
            [],
            entries,
            [entries[0], dict(entries[1], filename="0.PNG")],
            [entries[0], dict(entries[1], filename="..")],
        ):
            with pytest.raises(Invalid):
                await lib.export_artifacts(bad, dest)
        assert not dest.exists()
        for name in ("CON", "AUX.jpg", "com1", "../one", "a:b", "a.", "a ", "a/b"):
            with pytest.raises(Invalid):
                local.filename(name)
        for folder in (
            tmp_path / "root",
            "relative",
            "//host/share",
            tmp_path / "a" / "..",
        ):
            with pytest.raises(Invalid):
                await lib.export_artifacts(entries[:1], folder)
        entries[1]["filename"] = "test.jpg"
        saved = local.copy

        def fail(root, row, target):
            if target.stem == "2":
                raise Invalid("destination", (), "INSUFFICIENT_DISK_SPACE")
            return saved(root, row, target)

        monkeypatch.setattr(local, "copy", fail)
        out = await lib.export_artifacts(entries[:120], dest)
        assert (
            out["status"],
            out["exported_count"],
            out["failed_count"],
            out["not_executed_count"],
        ) == ("partial_success", 1, 2, 117)
        assert out["items"][1]["error"] == "EXTENSION_MISMATCH"
        assert h.count["submit"] == 1


@pytest.mark.asyncio
async def test_isolated(tmp_path):
    async with delivered(tmp_path / "root", b"<svg><script/></svg>") as (h, lib, tid):
        out = await h.query.get_task(tid)
        assert out["cause"] == "SVG_UNSAFE" and out["status"] == "recovery_pending"
        assert len(list((lib.root / "quarantine").glob("*.blocked"))) == 1
        with pytest.raises(Invalid):
            await lib.get_image(tid)
        with pytest.raises(Invalid):
            await lib.export_image(tid, tmp_path / "x.png")
        assert h.count["submit"] == 1


from base64 import b64encode

from zhenzhen_imagegen.application.retention import Retention
from zhenzhen_imagegen.providers.contracts import ResultManifest
from zhenzhen_imagegen.repository import results
from zhenzhen_imagegen.repository import retention as rules
from zhenzhen_imagegen.scheduler import execution


@asynccontextmanager
async def staged(
    root, kind, payloads, *, missing=(), model="zhenzhen-image-nb-3-layer-decomposition"
):
    async with lab(root) as h:
        tid = (await h.accept(cmd(), auth=False))[0]
        op, fmt = {
            "layer_group": ("layer_decomposition", "png"),
            "animated_gif": ("animated_gif", "gif"),
            "image_group": ("text_to_image", "png"),
            "vector_svg": ("vector_svg", "svg"),
            "single_image": ("text_to_image", "png"),
        }[kind]

        def seed(db):
            db.execute(
                "UPDATE tasks SET status='materializing',attempt_count=1,expected_count=?,operation=?,output_format=?,resolved_model=?,width=20,height=20,requested_size=NULL WHERE task_id=?",
                (len(payloads), op, fmt, model, tid),
            )
            db.commit()
            results.manifest(
                db,
                tid,
                kind,
                len(payloads),
                ["0" * 64] * len(payloads),
                h.s.now(),
                expires=h.s.now() + 30000,
            )

        await h.db.run(seed)
        files = Originals(h.db, root, None)
        h.s.fetch = files

        def supply(skip=()):
            artifacts = tuple(
                Artifact(
                    i,
                    "inline",
                    b64encode(data).decode(),
                    10 + 2 * i if kind == "layer_group" else None,
                    i == 0 if kind == "layer_group" else None,
                )
                for i, data in enumerate(payloads)
                if i not in skip
            )
            h.s.manifests[tid] = ResultManifest(kind, len(payloads), artifacts)

        async def run(skip=()):
            supply(skip)
            await execution.deliver(h.s, await h.db.run(q.read, tid))
            return await h.query.get_task(tid)

        try:
            out = await run(missing)
            yield h, Library(files, yes, h.s.now), tid, out, run
        finally:
            files.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("n", [3, 4, 5, 6])
@pytest.mark.parametrize(
    "model",
    [
        "zhenzhen-image-nb-3-layer-decomposition",
        "zhenzhen-image-nb-3-layer-decomposition-lowprice",
    ],
)
async def test_layers(tmp_path, n, model):
    payloads = [image(alpha=255 if not i else 100 + i) for i in range(n)]
    async with staged(
        tmp_path / "root",
        "layer_group",
        payloads,
        model=model,
        missing=(2, 4) if n == 6 else (),
    ) as (h, lib, tid, out, run):
        if n == 6:
            assert (
                out["missing_indices"] == [2, 4] and out["status"] == "recovery_pending"
            )
            partial = await lib.export_images(tid, tmp_path / "first", "图")
            assert (
                not partial["complete"] and (tmp_path / "first" / "图_05.png").exists()
            )
            with pytest.raises(Invalid):
                await lib.get_image(tid, 2)
            out = await run()
            assert (
                await h.db.fetchone(
                    "SELECT count(*) FROM task_events WHERE event_type='received_file'"
                )
            )[0] == 6
        assert out["complete"] and not h.count
        result = await lib.export_images(tid, tmp_path / "layers")
        assert result["complete"] and result["exported_count"] == n
        for i, r in enumerate(result["items"]):
            meta, block = await lib.get_image(tid, i)
            assert block and meta["is_background"] == (i == 0)
            assert (
                meta["z_index"] == 10 + 2 * i
                and Path(r["local_path"]).read_bytes() == payloads[i]
            )
        manager = Retention(lib)
        plan = await manager.preview(single=(tid, 1))
        assert plan["layer_exception"]
        calls = []

        async def confirm(action, *_):
            calls.append(action)
            return len(calls) == 1

        lib.confirmation = confirm
        with pytest.raises(Invalid):
            await manager.authorize(plan["plan_id"])
        assert calls == ["authorize_cleanup", "confirm_layer_loss"]
        assert (await manager.preview(keep=1))["retained_count"] == n


@pytest.mark.asyncio
async def test_partial(tmp_path):
    async with staged(
        tmp_path / "root",
        "layer_group",
        [image(), image((21, 20), alpha=128), image(alpha=120)],
    ) as (_, lib, tid, out, _):
        assert out["cause"] == "LAYER_CANVAS_MISMATCH" and out["available_indices"] == [
            0,
            2,
        ]
    async with staged(
        tmp_path / "more", "image_group", [image(), image(fmt="JPEG")], missing=(0,)
    ) as (_h, lib, tid, out, run):
        assert (await lib.get_image(tid))[0]["image_index"] == 1
        assert (await run())["complete"]
        assert (await lib.export_images(tid, tmp_path / "out"))["complete"]
        assert (tmp_path / "out" / f"{tid}_01.jpg").exists()
        assert (await Retention(lib).preview(keep=1))["count"] == 1


@pytest.mark.asyncio
async def test_confirm(tmp_path):
    buf = BytesIO()
    Image.new("RGB", (10, 10)).save(
        buf,
        "GIF",
        save_all=True,
        append_images=[Image.new("RGB", (10, 10), "blue")],
        duration=[100, 200],
        loop=0,
    )
    async with staged(tmp_path / "root", "animated_gif", [buf.getvalue()]) as (
        h,
        lib,
        tid,
        out,
        _,
    ):
        assert out["cause"] == "SIZE_MISMATCH" and not out["complete"]
        with pytest.raises(Invalid):
            await lib.export_image(tid, tmp_path / "x.gif")
        await lib.accept_gif_size(
            tid, hashlib.sha256(buf.getvalue()).hexdigest(), 10, 10
        )
        meta, block = await lib.get_image(tid)
        assert block and "首帧" in meta["preview_note"]
        await lib.export_image(tid, tmp_path / "x.gif")
        assert (tmp_path / "x.gif").read_bytes() == buf.getvalue() and not h.count
        with pytest.raises(Invalid):
            await lib.accept_gif_size(
                tid, hashlib.sha256(buf.getvalue()).hexdigest(), 10, 10
            )


@pytest.mark.asyncio
async def test_svg_export(tmp_path):
    raw = b'<svg width="24" height="24"></svg>'
    async with staged(tmp_path / "root", "vector_svg", [raw]) as (
        _h,
        lib,
        tid,
        _out,
        _,
    ):
        data, block = await lib.get_image(tid)
        assert not block and "PREVIEW_UNAVAILABLE" in data["warnings"]
        await lib.export_image(tid, tmp_path / "out.svg")
        assert (tmp_path / "out.svg").read_bytes() == raw


@pytest.mark.asyncio
async def test_retention(tmp_path):
    async with delivered(tmp_path / "root") as (h, lib, tid):
        m = Retention(lib)
        assert not await m.enabled()
        await lib.export_image(tid, tmp_path / "a.png")
        plan = await m.preview(keep=0)
        with pytest.raises(Invalid):
            await m.execute(plan["plan_id"])
        await m.configure(True)
        stamp = plan["items"][0]["created_at"]
        m.now = lambda: stamp + rules.AGE
        assert not await m.sweep()
        m.now = lambda: stamp + rules.AGE + 1
        await m.configure(False)
        assert not await m.sweep()
        await m.configure(True)
        assert await m.sweep() == 1
        assert not await m.sweep()
        assert (tmp_path / "a.png").is_file()
        assert (await h.query.get_task(tid))["images"][0]["cleaned"]
        with pytest.raises(Invalid):
            await lib.get_image(tid)


def test_boundary():
    rows = [
        {
            "task_id": t,
            "image_index": i,
            "artifact_type": "layer_group",
            "created_at": 0,
            "bytes": 1,
            "completed_at": t,
        }
        for t in range(3)
        for i in range(6)
    ]
    assert rules.select(rows, keep=10)["retained_count"] == 12
    assert rules.select(rows, before=1)["count"] == 6


@pytest.mark.asyncio
async def test_closed(tmp_path):
    async with staged(tmp_path / "root", "single_image", [image()], missing=(0,)) as (
        h,
        lib,
        tid,
        _out,
        _,
    ):
        p = lib.root / "images" / (tid + ".0.png")
        p.parent.mkdir(exist_ok=True)
        p.write_bytes(image())
        sha = hashlib.sha256(image()).hexdigest()
        f = results.VerifiedFile(
            0,
            p.relative_to(lib.root).as_posix(),
            sha,
            len(image()),
            "image/png",
            20,
            20,
        )
        await h.db.run(
            results.candidate, lib.root, tid, f, "format_mismatch", h.s.now()
        )
        assert await h.recovery.close(tid, "recovery_pending")
        original = await h.db.run(q.read, tid)
        dest = tmp_path / "closed.png"
        with pytest.raises(Invalid):
            await lib.export_image(tid, dest)
        with pytest.raises(Invalid):
            await lib.export_closed_artifact(tid, "a" * 64, dest)

        async def deny(*args):
            return False

        lib.confirmation = deny
        with pytest.raises(Invalid):
            await lib.export_closed_artifact(tid, sha, dest)
        assert not dest.exists()
        lib.confirmation = yes
        assert (await lib.inspect_closed_artifact(tid))["sha256"] == sha
        assert (await lib.export_closed_artifact(tid, sha, dest))["file_verified"]
        assert original["status"] == "closed" and original == await h.db.run(
            q.read, tid
        )
        assert p.read_bytes() == dest.read_bytes() and not h.count


@pytest.mark.asyncio
async def test_8k(tmp_path):
    import sys

    from PIL import ImageDraw

    if sys.platform == "win32":
        import win32api
        import win32process

        def peak():
            return win32process.GetProcessMemoryInfo(win32api.GetCurrentProcess())[
                "PeakWorkingSetSize"
            ]
    else:
        import resource

        def peak():
            return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024

    baseline = peak()
    root = tmp_path / "root"
    (root / "images").mkdir(parents=True)
    files = Originals(None, root, None)
    try:
        for dims in [(8192, 8192), (16384, 2048), (2048, 16384)]:
            p = root / "images" / "large.png"
            with Image.new("RGBA", dims, (1, 2, 3, 255)) as im:
                ImageDraw.Draw(im).point((0, 0), fill=(0, 0, 0, 100))
                im.save(p)
            job = asyncio.create_task(
                files.decode(ins.inspect, p, row(resolution="8k"), 0)
            )
            ticks = 0
            while not job.done():
                await asyncio.sleep(0.01)
                ticks += 1
            assert (await job)[:2] == dims and ticks > 0
            block = await files.thumbnail(p, "image/png")
            assert block and len(b64encode(block[1])) <= MIB
            with Image.open(BytesIO(block[1])) as thumb:
                assert max(thumb.size) <= 1024
            target = tmp_path / f"{dims[0]}.png"
            local.copy(
                root,
                {
                    "task_id": "a",
                    "image_index": 0,
                    "bytes": p.stat().st_size,
                    "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                    "mime_type": "image/png",
                    "local_path": str(p),
                },
                target,
            )
            with Image.open(target) as out:
                out.load()
                assert out.size == dims
            print(dims, baseline, peak(), peak() - baseline, ticks)
    finally:
        files.close()


@pytest.mark.asyncio
async def test_local(tmp_path):
    ref = local.References(tmp_path / "managed")
    p = tmp_path / "参考.png"
    p.write_bytes(image())
    asset = ref.resolve({"local_path": str(p)})
    assert await ref.read(asset) == image()
    p.write_bytes(image(fmt="JPEG"))
    with pytest.raises(Invalid):
        await ref.read(asset)
    with pytest.raises(Invalid):
        ref.resolve({"local_path": str(p)})
    for name in (".env", "a.txt:picture", "a*", "../a"):
        with pytest.raises(Invalid):
            ref.resolve({"local_path": str(tmp_path / name)})
    with pytest.raises(Invalid):
        local.local(tmp_path / "managed" / "state.sqlite3", ref.root)
    link = tmp_path / "alias.png"
    os.link(p, link)
    with pytest.raises(Invalid):
        ref.resolve({"local_path": str(link)})


@pytest.mark.asyncio
async def test_multi(tmp_path):
    async with (
        lab(tmp_path / "data") as h,
        httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(200, content=image())
            )
        ) as client,
    ):
        files = Originals(h.db, h.s.root, Downloader(client))
        h.s.fetch = files
        try:
            ids = await h.accept(cmd(2))
            for delay in (0, 5, 0):
                await h.step(delay)
            lib = Library(files, yes)
            items = [
                {"task_id": tid, "filename": str(i), "image_index": 0}
                for i, tid in enumerate(ids)
            ]
            assert (await lib.export_artifacts(items, tmp_path / "export"))[
                "exported_count"
            ] == 2
            x, y = await asyncio.gather(
                *[lib.export_image(ids[0], tmp_path / "one.png") for _ in range(2)]
            )
            assert x["reused"] != y["reused"]
            assert h.count["submit"] == 2
        finally:
            files.close()


@pytest.mark.asyncio
async def test_snapshot_cache(tmp_path):
    from zhenzhen_imagegen.artifacts import snapshots

    t = row()
    data = image()
    key = hashlib.sha256(data).hexdigest()
    t["snapshot_json"] = json.dumps(
        {"request": {"references": [{"identity": key, "byte_size": len(data)}]}}
    )
    s = Space(tmp_path)
    assert s.outstanding(t, {}) == 96 * MIB + len(data)
    snapshots.store(tmp_path, t["task_id"], key, data)
    assert Space(tmp_path).outstanding(t, {}) == 96 * MIB
    snapshots.reclaim(tmp_path, [t])
    assert snapshots.read(tmp_path, t["task_id"], key) == data
    t["status"] = "succeeded"
    snapshots.reclaim(tmp_path, [t])
    assert not snapshots.read(tmp_path, t["task_id"], key)


@pytest.mark.asyncio
async def test_disk_and_resume(tmp_path):
    async with lab(tmp_path) as h:
        tid = (await h.accept(cmd()))[0]
        await h.step()
        await h.step(5)
        files = Originals(h.db, tmp_path, None, Space(tmp_path, lambda: 0))
        h.s.fetch = files
        data = image()

        def link():
            h.s.manifests[tid] = ResultManifest(
                "single_image", 1, (Artifact(0, "inline", b64encode(data).decode()),)
            )

        try:
            link()
            await h.step()
            result = await h.query.get_task(tid)
            assert (
                result["cause"] == "INSUFFICIENT_DISK_SPACE"
                and not result["resubmit_allowed"]
            )
            assert not list((tmp_path / "staging").iterdir())
            files.space = Space(tmp_path)
            await h.recovery.recover_task(tid)
            link()
            await h.step()
            assert (await h.query.get_task(tid))["complete"] and h.count["submit"] == 1
        finally:
            files.close()


@pytest.mark.asyncio
async def test_interrupted(tmp_path):
    async with lab(tmp_path) as h:
        tid = (await h.accept(cmd(), auth=False))[0]
        t = await h.db.run(q.read, tid)
        files = Originals(h.db, tmp_path, None, quarantine_limit=1)
        path = files.directory("staging") / f"{tid}.0.{uuid4()}.partial"
        data = image()
        path.write_bytes(data)
        facts = {
            "name": path.name,
            "item": 0,
            "sha256": hashlib.sha256(data).hexdigest(),
            "mime": None,
            "suffix": None,
            "z": None,
            "background": None,
        }
        try:
            await h.db.run(q.record, t, "received_file", h.s.now(), facts)
            f = await files.resume(t, 0)
            assert f and f.digest == facts["sha256"]
            path.write_bytes(b"corrupt")
            with pytest.raises(Invalid, match="ARTIFACT_DIGEST_CONFLICT"):
                await files.resume(t, 0)
            assert not path.exists()
            assert json.loads(
                (
                    await h.db.fetchone(
                        "SELECT details_json FROM task_events WHERE event_type='isolated'"
                    )
                )[0]
            )["capacity_exhausted"]
            assert not h.count
        finally:
            files.close()


@pytest.mark.asyncio
async def test_refresh_once(tmp_path):
    requests = []

    async def handler(req):
        requests.append(req.url.path)
        return (
            httpx.Response(403)
            if len(requests) == 1
            else httpx.Response(200, content=image())
        )

    async def fresh(op, n, req):
        if op == "query" and n == 2:
            return httpx.Response(
                200,
                json={
                    "data": {
                        "task_id": "id1",
                        "status": "SUCCESS",
                        "result_url": "https://example.org/refreshed",
                    }
                },
            )

    async with (
        lab(tmp_path) as h,
        httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client,
    ):
        files = Originals(h.db, tmp_path, Downloader(client))
        h.s.fetch = files
        h.hook = fresh
        try:
            tid = (await h.accept(cmd()))[0]
            for seconds in (0, 5, 0):
                await h.step(seconds)
            assert requests == ["/test", "/refreshed"]
            assert (await h.query.get_task(tid))["complete"]
            assert h.count == {"query": 2, "submit": 1}
        finally:
            files.close()


@pytest.mark.asyncio
async def test_limits_under_load(tmp_path):
    import time

    peak = active = 0
    barrier = asyncio.Event()

    async def handler(req):
        nonlocal peak, active
        active += 1
        peak = max(peak, active)
        if active == 3:
            barrier.set()
        await asyncio.wait_for(barrier.wait(), 5)
        active -= 1
        return httpx.Response(200, content=image())

    async with (
        lab(tmp_path) as h,
        httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client,
    ):
        files = Originals(h.db, tmp_path, Downloader(client))
        h.s.fetch = files
        try:
            ids = await h.accept(cmd(20))
            for _ in range(15):
                await h.step(5)
                if all(x["complete"] for x in await h.query.read(ids)):
                    break
            assert all(x["complete"] for x in await h.query.read(ids))
            assert peak == 3 and h.s.peak["download"] == 3 and h.count["submit"] == 20

            def slow():
                nonlocal peak, active
                active += 1
                peak = max(peak, active)
                time.sleep(0.005)
                active -= 1

            peak = 0
            await asyncio.gather(*(files.decode(slow) for _ in range(6)))
            assert peak == 1
        finally:
            files.close()


@pytest.mark.asyncio
async def test_race_and_redaction(tmp_path, monkeypatch):
    async with delivered(tmp_path / "root") as (h, lib, tid):
        target = tmp_path / "private-title.png"

        def collide(*args, **kw):
            target.write_bytes(b"other")
            raise FileExistsError

        with monkeypatch.context() as patch:
            patch.setattr(local, "export_original", collide)
            with pytest.raises(Invalid, match="DESTINATION_CONFLICT"):
                await lib.export_image(tid, target)
        assert target.read_bytes() == b"other"
        await lib.export_image(tid, tmp_path / "private-copy.png")
        log = await h.db.fetchone(
            "SELECT details_json FROM task_events WHERE event_type='export_image'"
        )
        assert "private" not in log[0] and str(tmp_path) not in log[0]
        async with lib.locks.serial((tid, 0)):
            manager = Retention(lib)
            plan = await manager.preview(keep=0)
            await manager.authorize(plan["plan_id"])
            job = asyncio.create_task(manager.execute(plan["plan_id"]))
            await asyncio.sleep(0.01)
            assert not job.done()
        assert await job == 1
        assert target.read_bytes() == b"other"


def test_escaped(monkeypatch):
    from test_planning import G, R

    from zhenzhen_imagegen.application.planning import Planner
    from zhenzhen_imagegen.providers.apiSeedanceNz import client

    planner = Planner(R, render=lambda *_: ("字" * 32001, 1))
    with pytest.raises(Invalid):
        planner.plan({"template_code": "x", "model": G})
    adapter = object.__new__(client.Adapter)
    monkeypatch.setattr(adapter, "model", None, raising=False)
    monkeypatch.setattr(client, "encode", lambda _, x: {"prompt": x})
    adapter.check_wire_size("💡" * 32000)
    with pytest.raises(Limit):
        adapter.check_wire_size(chr(1) * 200000)


@pytest.mark.parametrize(
    "old,new",
    [
        ("MIME_TYPE_MISMATCH", "MIME_MISMATCH"),
        ("ARTIFACT_DECODE_FAILED", "IMAGE_DECODE_FAILED"),
        ("ARTIFACT_HASH_MISMATCH", "ARTIFACT_DIGEST_CONFLICT"),
        ("VECTOR_OUTPUT_MISSING", "VECTOR_MISSING"),
        ("LAYER_GROUP_INCOMPLETE", "LAYER_INCOMPLETE"),
        ("SVG_UNSAFE_CONTENT", "SVG_UNSAFE"),
    ],
)
def test_alias(old, new):
    from zhenzhen_imagegen.domain.resources import ALIASES

    assert ALIASES[old] == new


@pytest.mark.asyncio
async def test_copy_faults(tmp_path, monkeypatch):
    async with delivered(tmp_path / "root") as (h, lib, tid):
        from zhenzhen_imagegen.mcp_api.views import preview_content

        info, block = await lib.get_image(tid)
        assert len(preview_content(block)) == 1 and info["preview_available"]
        assert preview_content(None) == []
        with pytest.raises(Invalid):
            preview_content(("image/svg+xml", b"<svg/>"))
        with pytest.raises(Invalid):
            preview_content(("image/png", bytes(MIB)))
        for failure_type, expected in [
            (PermissionError, "EXPORT_PERMISSION_DENIED"),
            (OSError, "EXPORT_INTERRUPTED"),
            (ValueError, "EXPORT_VERIFY_FAILED"),
        ]:

            def fault(*_, error=failure_type, **kwargs):
                raise error

            with monkeypatch.context() as patch:
                patch.setattr(local, "export_original", fault)
                with pytest.raises(Invalid, match=expected):
                    await lib.export_image(tid, tmp_path / "a.png")
            assert not (tmp_path / "a.png").exists()
        dest = tmp_path / "a.png"
        await lib.export_image(tid, dest)
        assert dest.read_bytes() == Path(info["local_path"]).read_bytes()
        assert h.count["submit"] == 1


@pytest.mark.asyncio
async def test_revoke_and_shared_lock(tmp_path, monkeypatch):
    import threading

    async with staged(tmp_path / "root", "image_group", [image(), image()]) as (
        h,
        lib,
        tid,
        _out,
        _,
    ):
        barrier = threading.Barrier(2, timeout=3)
        saved = local.copy

        def gated(*args):
            barrier.wait()
            return saved(*args)

        with monkeypatch.context() as patch:
            patch.setattr(local, "copy", gated)
            await asyncio.gather(
                lib.export_image(tid, tmp_path / "a.png"),
                lib.export_image(tid, tmp_path / "b.png", 1),
            )
        m = Retention(lib)
        m.now = lambda: h.s.now() + rules.AGE + 1
        await m.configure(True)
        async with lib.locks.serial((tid, 0)), lib.locks.serial((tid, 1)):
            job = asyncio.create_task(m.sweep())
            await asyncio.sleep(0.05)
            await m.configure(False)
        assert not await job
        assert (await m.preview(keep_latest=0))["count"] == 2


def test_junction(tmp_path, monkeypatch):
    from zhenzhen_imagegen.artifacts import export_paths

    unsafe = tmp_path / "junction"
    unsafe.mkdir()
    original = Path.lstat

    def lstat(path):
        if path == unsafe:
            return SimpleNamespace(st_file_attributes=0x400, st_mode=0)
        return original(path)

    monkeypatch.setattr(Path, "lstat", lstat)
    with pytest.raises(ValueError):
        export_paths.validate_export_destination(None, unsafe / "x.png")
    with pytest.raises(Invalid):
        local.local(unsafe / "x.png", tmp_path / "root")


@pytest.mark.asyncio
async def test_stream_limits(tmp_path):
    import time

    payload = image() + b"x" * (800 * 1024)

    class Stream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield payload

    def handler(req):
        return httpx.Response(200, stream=Stream())

    pieces = []

    async def write(b):
        pieces.append(len(b))

    from zhenzhen_imagegen.providers.network import NetworkError

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        downloader = Downloader(client)
        await downloader.fetch(
            "https://example.org/a", time.monotonic() + 2, write, MIB
        )
        assert max(pieces) == 262144 and sum(pieces) == len(payload)
        with pytest.raises(NetworkError, match="RESPONSE_TOO_LARGE"):
            await downloader.fetch(
                "https://example.org/a", time.monotonic() + 2, write, 10000
            )


@pytest.mark.asyncio
async def test_untrusted_group(tmp_path):
    from zhenzhen_imagegen.providers.apiSeedanceNz.responses import result

    links = [f"https://example.org/{n}" for n in range(4)]
    layers = [{"url": u, "zindex": 5 + 2 * i} for i, u in enumerate(links)]
    data = {
        "result_url": links[0],
        "data": {"content": {"image_urls": links, "layers": layers}},
    }
    assert len(result(data, "layer_group", 4).artifacts) == 4
    layers[2]["zindex"] = 4
    assert not result(data, "layer_group", 4).complete
    async with staged(
        tmp_path / "root",
        "layer_group",
        [image(), image(alpha=120), image(alpha=121)],
        missing=(2,),
    ) as (h, lib, tid, _, _):

        def unknown(db):
            db.execute(
                "UPDATE result_manifests SET reported_count=2 WHERE task_id=?", (tid,)
            )
            db.commit()

        await h.db.run(unknown)
        assert (await h.query.get_task(tid))["missing_indices"] is None
        assert (await Retention(lib).preview(keep=0))["count"] == 0


@pytest.mark.asyncio
async def test_protection_expiry(tmp_path):
    from zhenzhen_imagegen.repository import protected

    async with lab(tmp_path) as h:
        a, b = await h.accept(cmd(2), auth=False)

        def write(db):
            for tid, inline in ((a, True), (b, False)):
                results.manifest(db, tid, "single_image", 1, ["0" * 64], 2, expires=3)
                db.execute(
                    "UPDATE result_manifests SET manifest_json=?,sources_encrypted=? WHERE task_id=?",
                    (json.dumps({"contains_inline": inline}), b"sealed", tid),
                )
                db.commit()
            protected.expire(db, 4)
            return dict(
                db.execute("SELECT task_id,sources_encrypted FROM result_manifests")
            )

        assert await h.db.run(write) == {a: b"sealed", b: None}


@pytest.mark.asyncio
async def test_admission_race(tmp_path):
    async with lab(tmp_path) as h:
        guard = Space(tmp_path, lambda: 2144 * MIB)
        h.s.space_check = guard.admit
        answers = await asyncio.gather(
            h.accept(cmd()), h.accept(cmd(start=1)), return_exceptions=True
        )
        assert len([a for a in answers if isinstance(a, Limit)]) == 1
        await h.restart()
        h.s.space_check = Space(tmp_path, lambda: 2144 * MIB).admit
        with pytest.raises(Limit):
            await h.accept(cmd(start=2))
        for delay in (0, 5, 0):
            await h.step(delay)
        await h.accept(cmd(start=2))


@pytest.mark.asyncio
async def test_replay_order(tmp_path):
    from zhenzhen_imagegen.artifacts.publication import promote

    data = [image(alpha=i + 10) for i in range(6)]
    async with staged(tmp_path / "root", "layer_group", data, missing=(2, 4)) as (
        h,
        lib,
        tid,
        out,
        run,
    ):
        files = lib.originals
        t = await h.db.run(q.read, tid)
        assert (
            out["delivery"]["missing_indices"] == [2, 4]
            and "export_images" in out["artifact_actions"]
        )
        for i in (2, 4):
            f = await files(
                t,
                Artifact(i, "inline", b64encode(data[i]).decode(), 10 + 2 * i, False),
                0,
            )
            if i == 2:
                await h.db.run(
                    results.checkpoint, lib.root, tid, t["revision"], f, h.s.now()
                )
                promote(lib.root, tid, i, f.path, f.digest, "png")
        orphan = lib.root / "staging" / "unknown.partial"
        orphan.write_bytes(b"unowned")
        await Retention(lib).sweep()
        assert orphan.read_bytes() == b"unowned"
        result = await run(range(6))
        assert result["complete"] and not h.count
        assert (
            await h.db.fetchone(
                "SELECT count(*) FROM task_events WHERE event_type='received_file'"
            )
        )[0] == 6
        assert not list((lib.root / "staging").glob(tid + "*"))
        plan = Retention(lib)
        preview = await plan.preview(keep_latest=0)
        await plan.authorize(preview["plan_id"])
        assert await plan.execute(preview["plan_id"]) == 6
        assert not await h.recovery.recover_task(tid)
        assert not (await h.query.get_task(tid))["available_indices"]
        assert not h.count


@pytest.mark.asyncio
async def test_transfer_cut(tmp_path):
    import time

    class Interrupted(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b"x" * 262144
            raise httpx.ReadTimeout("cut")

    calls = []

    def handler(req):
        assert "Range" not in req.headers
        calls.append(req.url.path)
        return (
            httpx.Response(200, stream=Interrupted())
            if len(calls) == 1
            else httpx.Response(200, content=image())
        )

    from zhenzhen_imagegen.providers.network import NetworkError

    async with (
        lab(tmp_path) as h,
        httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client,
    ):
        tid = (await h.accept(cmd(), auth=False))[0]
        t = await h.db.run(q.read, tid)
        files = Originals(h.db, tmp_path, Downloader(client))
        link = Artifact(0, "url", "https://example.org/download")
        try:
            with pytest.raises(NetworkError):
                await files(t, link, time.monotonic() + 5)
            assert not list(
                (tmp_path / "staging").iterdir()
            ) and not await files.resume(t, 0)
            f = await files(t, link, time.monotonic() + 5)
            assert f.digest == hashlib.sha256(image()).hexdigest() and len(calls) == 2
        finally:
            files.close()


@pytest.mark.asyncio
async def test_sixteen(tmp_path):
    from test_planning import G, R

    from zhenzhen_imagegen.application.planning import Planner
    from zhenzhen_imagegen.mcp_api.requests import command

    refs = local.References(tmp_path / "db")
    paths = []
    for n in range(16):
        p = tmp_path / f"ref{n}.png"
        p.write_bytes(image((256, 256), alpha=100 + n))
        paths.append({"local_path": str(p)})
    async with lab(tmp_path / "db") as h:
        from zhenzhen_imagegen.application.preparation import Preparation

        h.s.prepare = Preparation(refs.read)

        async def reply(op, n, req):
            if op == "upload":
                h.uploads += 1
                h.max_upload = max(h.uploads, h.max_upload)
                await asyncio.sleep(0.01)
                h.uploads -= 1
                data = req.content.split(b"\r\n\r\n", 1)[1].rsplit(b"\r\n--", 1)[0]
                return httpx.Response(
                    200,
                    json={
                        "file_type": "image",
                        "url": f"https://example.org/{n}",
                        "expires_in": 86400,
                        "size": len(data),
                    },
                )

        h.hook = reply
        planner = Planner(R, resolve_asset=refs.resolve)
        plan = command(
            planner,
            "generate_batch",
            {
                "requests": [
                    {
                        "model": G,
                        "prompt": "杯",
                        "references": paths,
                        "idempotency_key": "mixed1",
                    },
                    {"model": G, "prompt": "图", "idempotency_key": "mixed2"},
                ]
            },
        )
        await h.accept(plan)
        await h.step()
        assert h.count["upload"] == 16 and h.count["submit"] == 2 and h.max_upload <= 3
        assert len(list((h.s.root / "reference-staging").glob("*.snapshot"))) == 16


@pytest.mark.asyncio
async def test_proxy_failure_diagnostic_and_recovery(tmp_path):
    from zhenzhen_imagegen.mcp_api.views import task_view
    from zhenzhen_imagegen.providers.download import Pinned

    attempts = []

    async def resolve(host, port):
        return ["2606:4700:4700::1111", "8.8.8.8", "1.1.1.1"]

    def factory(**kwargs):
        async def handle(req):
            attempts.append(req.url.host)
            if len(attempts) <= 3:
                raise httpx.RemoteProtocolError("secret-signed-url")
            return httpx.Response(200, content=image())

        return httpx.MockTransport(handle)

    env = {"HTTPS_PROXY": "http://secret-user:secret-pass@proxy.invalid"}
    async with (
        lab(tmp_path) as h,
        httpx.AsyncClient(transport=Pinned(env, resolve, factory)) as client,
    ):
        files = Originals(h.db, tmp_path, Downloader(client))
        h.s.fetch = files
        try:
            tid = (await h.accept(cmd()))[0]
            await h.step()
            await h.step(5)
            await h.step()
            assert attempts == ["8.8.8.8", "1.1.1.1", "2606:4700:4700::1111"]
            row = await h.query.get_task(tid)
            data = task_view(row)
            assert (
                data["status"] == "recovery_pending"
                and data["cause"] == "DOWNLOAD_PROXY_INTERRUPTED"
            )
            assert data["phase"] == "materialization" and not data["resubmit_allowed"]
            assert data["download_diagnostic"] == {
                "phase": "proxy_connect",
                "address_family": "IPv6",
                "proxy_used": True,
                "download_attempts": 3,
            }
            assert "secret" not in json.dumps(data)
            row["download_diagnostic"]["phase"] = "secret"
            assert "download_diagnostic" not in task_view(row)
            assert await h.recovery.recover_task(tid)
            await h.step()
            result = task_view(await h.query.get_task(tid))
            assert (
                result["status"] == "succeeded" and "download_diagnostic" not in result
            )
            assert attempts[-1] == "8.8.8.8" and h.count["submit"] == 1
        finally:
            files.close()
