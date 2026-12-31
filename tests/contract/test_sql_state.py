"""P2 isolated transactions, using real SQLite connections and no external clients."""

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from decimal import Decimal
from uuid import uuid4

import pytest

from zhenzhen_imagegen.domain.models import (
    SEED,
    T8,
    CostEstimate,
    Invalid,
    Money,
    Route,
)
from zhenzhen_imagegen.repository import admission as a
from zhenzhen_imagegen.repository import lifecycle as l
from zhenzhen_imagegen.repository import migration as m
from zhenzhen_imagegen.repository import transactions as tx
from zhenzhen_imagegen.repository.authorization import AuthorizationRecord

X = a.Intent(
    "key",
    "a" * 64,
    "b" * 64,
    '{"version":1}',
    "profile",
    Route(SEED, "new-model"),
    "v3",
    width=800,
    height=1024,
)


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "state.sqlite3"
    m.upgrade_locked(path)
    with closing(m.connect(path)) as con:
        yield con


def grant(db, tid, action, deadline=999):
    t = db.execute("select * from tasks where task_id=?", (tid,)).fetchone()
    s = l.scope_for(t, action)
    plan = str(uuid4())
    tx.propose(db, AuthorizationRecord(plan, s, deadline))
    tx.decide(db, plan, 2, approved=True)
    return plan, s


def start(db, x=X):
    _, [tid] = a.accept_batch(db, [x], 1)
    return tid, l.begin_submission(db, tid, 0, 3, *grant(db, tid, "submit"))


def race(path, fn):
    def caller(i):
        with closing(m.connect(path)) as other:
            try:
                return fn(other)
            except Invalid:
                return None

    with ThreadPoolExecutor(4) as pool:
        return list(pool.map(caller, range(4)))


def test_concurrent(db, tmp_path):
    path = tmp_path / "state.sqlite3"
    ids = race(path, lambda d: a.accept_batch(d, [X, X], 1)[1][0])
    assert len(set(ids)) == 1
    tid = ids[0]
    assert db.execute("select sum(reused) from batch_items").fetchone()[0] == 7
    original = a.lookup(db, "key")
    assert a.accept_batch(db, [replace(X, default=Route(T8, "another"))], 2)[1] == [tid]
    assert a.lookup(db, "key") == original
    for change in ({"provider": T8}, {"model": "another"}, {"digest": "c" * 64}):
        with pytest.raises(Invalid, match="IDEMPOTENCY_CONFLICT") as err:
            a.accept_batch(db, [replace(X, **change)], 3)
        assert err.value.allowed == (tid,)
    plan, s = grant(db, tid, "submit")
    assert (
        race(path, lambda d: l.begin_submission(d, tid, 0, 3, plan, s)).count(None) == 3
    )
    assert db.execute("select count(*) from attempts").fetchone()[0] == 1
    assert db.execute("select consumed_at from authorization_plans").fetchone()[0] == 3


def test_budget(db, tmp_path):
    price = Money(Decimal("0.100000000000000000000000000001"), "CNY")
    x = replace(X, estimate=CostEstimate("available", price))
    y = replace(
        x, key="2", estimate=CostEstimate("available", Money(Decimal(2), "USD"))
    )
    z = replace(X, key="3")
    for items in ([x, y], [x, z]):
        with pytest.raises(Invalid):
            a.accept_batch(db, items, 1, price)
    assert not a.lookup(db, "key")
    b, ids = a.accept_batch(db, [x, y, z, x], 1)
    r = db.execute("select * from batch_budgets").fetchone()
    assert (
        r["estimated_count"],
        r["reused_count"],
        r["unavailable_count"],
        r["estimate_complete"],
    ) == (2, 1, 1, 0)
    assert json.loads(r["estimated_totals_json"]) == {
        "CNY": str(price.amount),
        "USD": "2",
    }
    assert all(c["actual_amount"] is None for c in a.costs(db, b))
    a.settle(db, ids[0], "not_charged", 10, Money(Decimal(0), "CNY"))
    a.settle(
        db,
        ids[1],
        "partially_refunded",
        10,
        Money(Decimal(2), "USD"),
        Money(Decimal(1), "USD"),
        price,
    )
    with closing(m.connect(tmp_path / "state.sqlite3")) as copy:
        c = a.costs(copy, b)
        assert [v["actual_amount"] for v in c] == ["0", "2", None, "0"]
        assert (
            c[1]["enhancement_amount"] == str(price.amount)
            and c[1]["refund_amount"] == "1"
        )
        assert c[2]["settlement_status"] == "unknown"


@pytest.mark.parametrize("combined", [False, True])
def test_release(db, tmp_path, combined):
    tid, aid = start(db)
    l.mark_submission_unknown(db, tid, 1, aid, 4)
    close, _ = grant(db, tid, "close_task")
    release, _ = grant(db, tid, "release_unresolved_slot")
    expired, _ = grant(db, tid, "close_task", 5)
    for bad in (expired, release):
        with pytest.raises(Invalid):
            l.close_task(db, tid, 2, 5, bad)
    l.close_task(db, tid, 2, 5, close, release if combined else None)
    assert a.lookup(db, "key")["generation_slot_held"] == int(not combined)
    with pytest.raises(Invalid):
        l.release_unresolved_slot(db, tid, 3, 6, release)
    if not combined:
        fresh, _ = grant(db, tid, "release_unresolved_slot")

        def free(d):
            l.release_unresolved_slot(d, tid, 3, 6, fresh)
            return True

        assert race(tmp_path / "state.sqlite3", free).count(True) == 1
    assert a.lookup(db, "key")["status"] == "closed"
    assert db.execute("select count(*) from slot_release_records").fetchone()[0] == 1
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("delete from closure_records")
    assert tx.history(db, tid, 1)[0][0]["event_type"] == "slot_released"


def test_remote(db, tmp_path):
    tid, aid = start(db)
    l.schedule_retry(db, tid, 1, aid, 4, 5, proven_not_sent=True, transient=True)
    second = l.begin_submission(db, tid, 2, 6, *grant(db, tid, "submit"))
    assert len({second, aid, tid, a.lookup(db, "key")["upstream_idempotency_key"]}) == 4
    with pytest.raises(Invalid):
        l.record_remote_acceptance(db, tid, 3, second, 7, "x", "y")
    l.record_remote_acceptance(db, tid, 3, second, 7, "x", "x")
    l.poll(db, tid, 0, 8, "in-progress", "running", 9, reconcile_until=888)
    events = tx.history(db, tid)
    l.poll(db, tid, 1, 9, "in-progress", "running", 10)
    assert tx.history(db, tid) == events
    with pytest.raises(Invalid):
        l.poll(db, tid, 1, 9, "late", "pending", 10)
    with closing(m.connect(tmp_path / "state.sqlite3")) as d:
        r = l.remote_row(d, tid)
        assert (
            r["revision"],
            r["next_poll_at"],
            r["reconciliation_deadline_at"],
            r["accepted_attempt_id"],
        ) == (2, 10, 888, second)
        assert tx.history(d, tid) == events and not events[1]
        assert (
            a.lookup(d, "key")["status"] == "running"
            and r["remote_status"] == "in-progress"
        )
        assert a.lookup(d, "key")["deadline_at"] == 600001
    for i, profile in enumerate(["profile", "other"]):
        other, attempt = start(db, replace(X, key=str(i), credential=profile))
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                "update remote_tasks set accepted_attempt_id=? where task_id=?",
                (attempt, tid),
            )
        if not i:
            with pytest.raises(sqlite3.IntegrityError):
                l.record_remote_acceptance(db, other, 1, attempt, 8, None, "x")
        else:
            l.record_remote_acceptance(db, other, 1, attempt, 8, None, "x")
    l.record_remote_terminal(db, tid, 4, 2, 11, "complete", True, "ref")
    assert a.lookup(db, "key")["generation_slot_held"] == 0
    with pytest.raises(Invalid):
        l.poll(db, tid, 3, 12, "late", "pending", None)


def test_batch_and_limits(db):
    items = [replace(X, key=str(n)) for n in range(20)]
    bid, ids = a.accept_batch(db, items, 1)
    assert a.batch_state(db, bid) == "pending"
    with pytest.raises(Invalid):
        a.accept_batch(db, [X], 2)
    for tid in ids[:6]:
        l.begin_submission(db, tid, 0, 3, *grant(db, tid, "submit"))
    with pytest.raises(Invalid):
        l.begin_submission(db, ids[6], 0, 3, *grant(db, ids[6], "submit"))
    assert a.batch_state(db, bid) == "running"
    for status, expected in [
        ("failed", "failed"),
        ("closed", "failed"),
        ("succeeded", "partial_success"),
        ("unknown", "attention_required"),
    ]:
        db.execute("update tasks set status='failed'")
        db.execute("update tasks set status=? where task_id=?", (status, ids[0]))
        assert a.batch_state(db, bid) == expected
        assert a.accept_batch(db, items[:1], 5)[1] == ids[:1]


def test_batch_scope(db):
    bid, [_tid] = a.accept_batch(db, [X], 1)
    scope = replace(l.scope_for(a.lookup(db, X.key), "generate_batch"), subject=bid)
    tx.propose(db, AuthorizationRecord("p", scope, 6), batch=True)
    tx.decide(db, "p", 2, approved=True)
    with pytest.raises(Invalid):
        tx.decide(db, "p", 3, approved=True)
    with pytest.raises(Invalid), tx.write(db):
        tx.consume(db, "p", scope, 4, sent=False, batch=True)
        tx.consume(db, "absent", scope, 4, sent=False, batch=True)
    assert (
        db.execute("select consumed_at from authorization_plans").fetchone()[0] is None
    )
    with tx.write(db):
        tx.consume(db, "p", scope, 4, sent=False, batch=True)
    with pytest.raises(Invalid), tx.write(db):
        tx.consume(db, "p", scope, 4, sent=False, batch=True)


def materialize(db):
    tid, aid = start(db)
    l.record_remote_acceptance(db, tid, 1, aid, 4, "remote", None)
    l.record_remote_terminal(db, tid, 2, 0, 5, "complete", True, "ref")
    return tid


def file(root, index=0, meta="{}"):
    from zhenzhen_imagegen.repository.results import VerifiedFile

    path = root / "images" / f"managed-{index}.png"
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(b"synthetic")
    return VerifiedFile(
        index,
        path.relative_to(root).as_posix(),
        m.file_hash(path),
        9,
        "image/png",
        796,
        1024,
        meta,
    )


@pytest.mark.parametrize("kind,count", [("layer_group", 6), ("image_group", 4)])
def test_publish(db, tmp_path, kind, count):
    from zhenzhen_imagegen.repository import results as r

    tid = materialize(db)
    refs = ["c" * 64] * count
    r.manifest(db, tid, kind, count, refs, 6, sources=b"private-url", expires=999)
    r.manifest(db, tid, kind, count, refs, 7, revision=0)
    with pytest.raises(Invalid):
        r.manifest(db, tid, kind, count, refs, 8, revision=0)
    files = [
        file(tmp_path, i, json.dumps({"z_index": i, "is_background": not i}))
        for i in range(count)
    ]
    r.publish_artifacts(db, tmp_path, tid, 3, files[:1], 8)
    assert a.lookup(db, "key")["status"] == "recovery_pending"
    r.publish_artifacts(db, tmp_path, tid, 4, files[1:], 9)
    assert all(
        json.loads(v[0])["warnings"] == ["SIZE_MISMATCH"]
        for v in db.execute("select metadata_json from image_format_metadata")
    )
    f = files[0]
    target = tmp_path / "images" / "managed-0.png"
    assert r.verified_path(tmp_path, str(target), f.digest, 9, True) == target
    dest = tmp_path / "moved"
    dest.mkdir()
    (tmp_path / "images").rename(dest / "images")
    assert r.verified_path(dest, f.path, f.digest, 9) == dest / f.path
    exported = dest / "export.png"
    exported.write_bytes(b"synthetic")
    for path in ("export.png", "images/../export.png", str(exported)):
        with pytest.raises(Invalid):
            r.verified_path(dest, path, f.digest, 9)
    (dest / f.path).write_bytes(b"tampering")
    with pytest.raises(Invalid):
        r.verified_path(dest, f.path, f.digest, 9)
    (dest / f.path).unlink()
    with pytest.raises(FileNotFoundError):
        r.verified_path(dest, f.path, f.digest, 9)
    assert (
        a.lookup(db, "key")["status"] == "succeeded"
        and exported.read_bytes() == b"synthetic"
    )


@pytest.mark.parametrize(
    "kind", ["vector_missing", "animation_missing", "quarantined", "format_mismatch"]
)
def test_candidate(db, tmp_path, kind):
    from zhenzhen_imagegen.repository import results as r

    tid = materialize(db)
    f = file(tmp_path)
    r.manifest(db, tid, "single_image", 1, ["f" * 64], 6)
    with pytest.raises(FileNotFoundError):
        r.candidate(db, tmp_path, tid, replace(f, path="images/missing"), kind, 7)
    assert not db.execute("select * from pending_image_artifacts").fetchone()
    r.candidate(db, tmp_path, tid, f, kind, 7)
    with pytest.raises(Invalid):
        r.publish_artifacts(db, tmp_path, tid, 3, [f], 8)
    assert (
        db.execute("select candidate_kind from pending_image_artifacts").fetchone()[0]
        == kind
    )


@pytest.mark.parametrize(
    "operation",
    [
        "admit",
        "submit",
        "accept",
        "terminal",
        "retry",
        "unknown",
        "publish",
        "close",
        "release",
    ],
)
def test_failure_rollback(db, tmp_path, operation):
    from zhenzhen_imagegen.repository import results as r

    if operation == "admit":

        def act():
            a.accept_batch(db, [X], 1)
    elif operation == "submit":
        _, [tid] = a.accept_batch(db, [X], 1)
        auth = grant(db, tid, "submit")

        def act():
            l.begin_submission(db, tid, 0, 3, *auth)
    elif operation == "publish":
        tid = materialize(db)
        r.manifest(db, tid, "single_image", 1, ["d" * 64], 6)
        f = file(tmp_path)

        def act():
            r.publish_artifacts(db, tmp_path, tid, 3, [f], 7)
    else:
        tid, aid = start(db)
        if operation == "accept":

            def act():
                l.record_remote_acceptance(db, tid, 1, aid, 4, "r", "r")
        elif operation == "terminal":
            l.record_remote_acceptance(db, tid, 1, aid, 4, "r", "r")

            def act():
                l.record_remote_terminal(db, tid, 2, 0, 5, "done", True, "ref")
        elif operation == "retry":

            def act():
                l.schedule_retry(
                    db, tid, 1, aid, 4, 6, proven_not_sent=True, transient=True
                )
        elif operation == "unknown":

            def act():
                l.mark_submission_unknown(db, tid, 1, aid, 4)
        else:
            l.mark_submission_unknown(db, tid, 1, aid, 4)
            plan, _ = grant(db, tid, "close_task")
            if operation == "close":

                def act():
                    l.close_task(db, tid, 2, 6, plan)
            else:
                l.close_task(db, tid, 2, 6, plan)
                release, _ = grant(db, tid, "release_unresolved_slot")

                def act():
                    l.release_unresolved_slot(db, tid, 3, 7, release)

    before = m.capture(db)
    db.execute(
        "create temp trigger fail before insert on task_events begin select raise(abort,'fault'); end"
    )
    with pytest.raises(sqlite3.IntegrityError):
        act()
    assert not db.in_transaction and m.capture(db) == before
    db.execute("drop trigger fail")
    act()
    with pytest.raises(Invalid):
        if operation == "admit":
            a.accept_batch(db, [replace(X, digest="e" * 64)], 2)
        else:
            act()


def test_plan(db):
    for i in range(10):
        a.accept_batch(db, [replace(X, key=str(i))], i)
    for idx, query in [
        (
            "tasks_history",
            "select task_id from tasks order by created_at desc,task_id desc limit 20",
        ),
        (
            "tasks_provider_history",
            "select * from tasks where provider='p' order by created_at desc,task_id desc limit 20",
        ),
        ("batch_items_task", "select * from batch_items where task_id='t'"),
        ("tasks_held_slots", "select count(*) from tasks where generation_slot_held=1"),
        (
            "remote_tasks_poll_due",
            "select task_id from remote_tasks where next_poll_at<=5 order by next_poll_at,task_id",
        ),
        (
            "task_events_timeline",
            "select * from task_events where task_id='a' order by created_at desc,event_id desc",
        ),
        (
            "upload_cache_lookup",
            "select * from upload_cache where provider='p' and credential_identity='c' and asset_sha256='h' and reusable_until>1 order by reusable_until desc",
        ),
    ]:
        assert idx in str([v[3] for v in db.execute("EXPLAIN QUERY PLAN " + query)])


@pytest.mark.asyncio
async def test_upload(db, tmp_path, monkeypatch):
    import asyncio
    import sys
    from hashlib import sha256

    from zhenzhen_imagegen.repository import protected as p

    key = (SEED, "profile", "c" * 64)
    url = "https://test.invalid/?signature=example"
    tid = a.accept_batch(db, [X], 1)[1][0]
    db.execute(
        """insert into reference_assets(asset_id,task_id,asset_kind,input_index,created_at,source_kind,local_path,sha256,mime_type,bytes,width,height)
        values('asset',?,'reference',0,1,'local_file','ref.png',?,'image/png',7,1,1)""",
        (tid, key[2]),
    )
    if sys.platform != "win32":
        fake = {}

        def seal(data, ctx):
            token = sha256(data + ctx).digest()
            fake[token, ctx] = data
            return token

        def open_sealed(data, ctx):
            if (data, ctx) not in fake:
                raise p.Unavailable
            return fake[data, ctx]

        monkeypatch.setattr(p, "protect", seal)
        monkeypatch.setattr(p, "unprotect", open_sealed)
    locks = p.UploadLocks()
    uploads = []

    async def send():
        async with locks.serial(key):
            old = p.cached(db, key, 3)
            if old:
                return old
            assert not db.in_transaction
            await asyncio.sleep(0.01)
            uploads.append(1)
            return p.save_upload(db, key, 3, url, 3600, "image/png", 7)

    results = await asyncio.gather(*(send() for _ in range(6)))
    assert len(uploads) == 1 and len(set(results)) == 1 and results[0]
    uid = results[0][0]
    p.link(db, tid, "asset", uid, "generation", 4, False)
    with closing(m.connect(tmp_path / "state.sqlite3")) as other:
        assert p.cached(other, key, 1800002) == (uid, url) and not p.cached(
            other, key, 1800003
        )
        for alt in [
            (T8, key[1], key[2]),
            (SEED, "rotated", key[2]),
            (SEED, key[1], "d" * 64),
        ]:
            assert not p.cached(other, alt, 4)
        newer = p.save_upload(other, key, 1800003, url, 3600, "image/png", 7)
        assert newer and newer[0] != uid
        other.execute(
            "create temp trigger fail before insert on task_uploads begin select raise(abort,'fault'); end"
        )
        with pytest.raises(sqlite3.IntegrityError):
            p.link(other, tid, "asset", newer[0], "generation", 1800004, False)
        assert (
            other.execute("select superseded_at from task_uploads").fetchone()[0]
            is None
        )
        other.execute("drop trigger fail")
        p.link(other, tid, "asset", newer[0], "generation", 1800004, False)
        p.expire(other, 3600003)
        assert (
            other.execute(
                "select url_encrypted from upload_cache where upload_id=?", (uid,)
            ).fetchone()[0]
            is None
        )
        assert other.execute("select count(*) from task_uploads").fetchone()[0] == 2
        other.execute("update upload_cache set url_encrypted=x'1234'")
        assert not p.cached(other, key, 3600004)

    def unavailable(*args):
        raise p.Unavailable

    monkeypatch.setattr(p, "protect", unavailable)
    monkeypatch.setattr(p, "unprotect", unavailable)
    assert not p.save_upload(db, key, 4, url, 3600, "image/png", 7)
    assert not p.cached(db, key, 3600005)
    assert a.lookup(db, "key")["attempt_count"] == 0
    for f in tmp_path.glob("state.sqlite3*"):
        assert b"signature=example" not in f.read_bytes()


def test_assets(db, tmp_path):
    from zhenzhen_imagegen.repository import results as r

    tid = materialize(db)
    r.manifest(db, tid, "single_image", 1, ["a" * 64], 6)
    r.publish_artifacts(db, tmp_path, tid, 3, [file(tmp_path)], 7)
    target = a.accept_batch(db, [replace(X, key="other")], 8)[1][0]
    sql = """insert into reference_assets(asset_id,task_id,asset_kind,input_index,created_at,source_kind,source_task_id,source_image_index,sha256,mime_type,bytes,width,height)
        values(?,?,?,?,1,'task_artifact',?,?,?,'image/png',9,796,1024)"""
    for i in range(16):
        db.execute(sql, (str(i), target, "reference", i, tid, 0, X.digest))
    db.execute(sql, ("m", target, "mask", None, tid, 0, X.digest))
    for kind, index, source in [
        ("reference", 16, 0),
        ("markup", None, 0),
        ("mask", None, 1),
    ]:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(sql, ("bad", target, kind, index, tid, source, X.digest))
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("update reference_assets set local_path='bad'")
    db.execute(
        """insert into reference_assets(asset_id,task_id,asset_kind,input_index,created_at,source_kind,source_url_digest,source_url_encrypted)
        values('url',?,'reference',0,2,'public_url',?,x'1234')""",
        (tid, X.digest),
    )
    assert not db.execute("select * from task_uploads").fetchone()
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("delete from image_artifacts")


@pytest.mark.parametrize(
    "failure", ["busy", "uncertain", "full", "no_disk", "no_protection"]
)
def test_receipt(db, tmp_path, monkeypatch, failure):
    import sys
    from unittest.mock import Mock

    from zhenzhen_imagegen.repository import protected
    from zhenzhen_imagegen.repository import receipts as rr

    if sys.platform != "win32":
        data = {}

        def seal(payload, context):
            token = uuid4().bytes
            data[token, context] = payload
            return token

        def reveal(token, context):
            if (token, context) not in data:
                raise protected.Unavailable
            return data[token, context]

        monkeypatch.setattr(protected, "protect", seal)
        monkeypatch.setattr(protected, "unprotect", reveal)
    tid, aid = start(db)
    receipt = rr.Receipt(tid, aid, SEED, "profile", "identifier", 4, 5, "header")
    original = rr.bind

    def fault(d, r):
        if failure == "uncertain":
            original(d, r)
        err = sqlite3.OperationalError()
        err.sqlite_errorcode = (
            sqlite3.SQLITE_BUSY if failure == "busy" else sqlite3.SQLITE_FULL
        )
        raise err

    fn = Mock(side_effect=fault)
    monkeypatch.setattr(rr, "bind", fn)
    if failure == "no_disk":
        (tmp_path / "responses").touch()
    if failure == "no_protection":
        monkeypatch.setattr(
            protected, "protect", Mock(side_effect=protected.Unavailable)
        )
    guard = rr.ReceiptGuard()
    if failure == "uncertain":
        guard.persist(db, tmp_path, receipt)
        assert not guard.paused and fn.call_count == 1 and rr.bound(db, receipt)
        return
    with pytest.raises(RuntimeError, match="Pause"):
        guard.persist(db, tmp_path, receipt)
    assert fn.call_count == (3 if failure == "busy" else 1) and guard.paused
    assert db.execute("pragma busy_timeout").fetchone()[0] == 5000
    path = tmp_path / "responses" / receipt.name()
    if failure.startswith("no_"):
        assert not path.exists()
        return
    monkeypatch.setattr(rr, "bind", original)
    assert b"identifier" not in path.read_bytes()
    with closing(m.connect(tmp_path / "state.sqlite3")) as d:
        with pytest.raises(Invalid):
            rr.bind(d, replace(receipt, credential="other"))
        assert rr.restore(d, path) and not rr.restore(d, path)
        assert l.remote_row(d, tid)["accepted_at"] == 4
        with pytest.raises(Invalid):
            rr.bind(d, replace(receipt, remote_id="other"))
        path.write_bytes(b"tampered")
        with pytest.raises(protected.Unavailable):
            rr.restore(d, path)


def test_windows_env(tmp_path, monkeypatch):
    import sys

    if sys.platform != "win32":
        pytest.skip("Windows COM")
    from unittest.mock import MagicMock

    import win32com.client

    from zhenzhen_gptimage.mcp_api.shared_launch import _start_windows_detached

    service = MagicMock()
    monkeypatch.setattr(win32com.client, "GetObject", lambda name: service)
    for key in (
        "IMAGE_API_KEY",
        "GPTIMAGEGEN_API_KEY",
        "DEFAULT_PROVIDER",
        "SEEDANCE_DEFAULT_MODEL",
        "T8STAR_DEFAULT_MODEL",
        "UNRELATED",
    ):
        monkeypatch.setenv("ZHENZHEN_" + key, "private-marker")
    service.ExecMethod.side_effect = RuntimeError("private-marker")
    with pytest.raises(RuntimeError) as err:
        _start_windows_detached(["test", "--mock"], tmp_path)
    params = service.ExecMethod.call_args.args[2]
    passed = params.ProcessStartupInformation.EnvironmentVariables
    assert len([v for v in passed if v.endswith("=private-marker")]) == 5
    assert "private-marker" not in str(err.value) + params.CommandLine


@pytest.mark.parametrize(
    "stage",
    ["download", "checkpoint", "published", "registered", "response", "conflict"],
)
def test_crash(db, tmp_path, stage):
    from zhenzhen_imagegen.artifacts.publication import promote
    from zhenzhen_imagegen.repository import results as r

    tid = materialize(db)
    r.manifest(db, tid, "single_image", 1, [X.digest], 6)
    (tmp_path / "staging").mkdir()
    f = file(tmp_path)
    staged = f"staging/{tid}.0.{uuid4()}.partial"
    (tmp_path / f.path).rename(tmp_path / staged)
    f = replace(f, path=staged)
    if stage != "download":
        r.checkpoint(db, tmp_path, tid, 3, f, 7)
    if stage in ("published", "registered", "response", "conflict"):
        dest = promote(tmp_path, tid, 0, staged, f.digest, "png")
        if stage == "conflict":
            (tmp_path / dest).write_bytes(b"conflict")
        if stage in ("registered", "response"):
            r.publish_artifacts(db, tmp_path, tid, 3, [replace(f, path=dest)], 8)
        if stage == "response":
            (tmp_path / dest).unlink()
    with closing(m.connect(tmp_path / "state.sqlite3")) as other:
        saved = r.pending_file(other, tid, 0)
        if stage == "download":
            assert not saved
            r.checkpoint(other, tmp_path, tid, 3, f, 9)
            saved = r.pending_file(other, tid, 0)
        if stage == "conflict":
            with pytest.raises(Invalid):
                promote(tmp_path, tid, 0, staged, f.digest, "png")
            assert not other.execute("select * from image_artifacts").fetchone()
            return
        if saved:
            path = promote(tmp_path, tid, 0, saved.path, saved.digest, "png")
            r.publish_artifacts(
                other, tmp_path, tid, 3, [replace(saved, path=path)], 10
            )
        assert (
            a.lookup(other, "key")["status"] == "succeeded"
            and a.lookup(other, "key")["attempt_count"] == 1
        )
        assert not r.pending_file(other, tid, 0)


def test_planner_roundtrip(db, tmp_path):
    from test_planning import G, P, R

    from zhenzhen_imagegen.application.persistence import freeze, previous
    from zhenzhen_imagegen.application.planning import Planner
    from zhenzhen_imagegen.mcp_api.requests import command

    raw = {
        "model": G,
        "prompt": "cup",
        "references": [
            {"url": f"https://example.org/{i}.png?sig=signed-marker"} for i in (1, 2)
        ],
    }
    command(P, "estimate_image_cost", {"request": raw})
    assert not db.execute("select * from tasks").fetchone()
    raw["idempotency_key"] = "unchanged"
    item = command(P, "generate_image", {"request": raw}).items[0]
    x = freeze(item, "identity", "v7")
    assert "signed-marker" not in x.snapshot
    assert (
        freeze(
            P.plan({**raw, "references": raw["references"][::-1]}), "identity", "v7"
        ).resolved_digest
        != x.resolved_digest
    )
    _, [tid] = a.accept_batch(db, [x], 1234567890123)
    with closing(m.connect(tmp_path / "state.sqlite3")) as d:
        replay = Planner(R, lookup=lambda key: previous(d, key))
        restored = replay.plan(raw)
        assert restored.reused_id == tid and restored.request == item.request
        assert not restored.direct_links
        assert a.lookup(d, x.key)["created_at"] == 1234567890123
        assert a.accept_batch(d, [replace(x, contract="new-release")], 1234567890124)[
            1
        ] == [tid]
        with pytest.raises(Invalid):
            replay.plan({**raw, "prompt": "other"})
        assert a.lookup(d, x.key)["contract_version"] == "v7"


def test_summary(db):
    usd = Money(Decimal("0.5"), "USD")
    _, [tid] = a.accept_batch(db, [X], 1)
    a.settle(db, tid, "refunded", 2, usd, usd, Money(Decimal(1), "CNY"))
    bid, _ = a.accept_batch(db, [X, X, replace(X, key="z")], 3)
    totals, missing = a.cost_summary(db, bid, new_only=False)
    assert missing == 1 and totals == {
        "actual": {"USD": usd.amount},
        "refund": {"USD": usd.amount},
        "enhancement": {"CNY": 1},
    }
    assert not a.cost_summary(db, bid, new_only=True)[0]["actual"]


def test_protected_scope(db, tmp_path):
    import sys

    from test_planning import G, P

    from zhenzhen_imagegen.application.persistence import freeze, previous
    from zhenzhen_imagegen.mcp_api.requests import command
    from zhenzhen_imagegen.repository import protected as p

    raw = {
        "model": G,
        "prompt": "cup",
        "references": [{"url": "https://example.org/a.png?private=demo"}],
        "idempotency_key": "one",
    }
    item = command(P, "generate_image", {"request": raw}).items[0]
    maximum = Money(Decimal("2.101"), "USD")
    item = replace(item, request=replace(item.request, max_cost=maximum))
    x = freeze(item, "profile", "v1", estimate=CostEstimate("available", maximum))
    _, [tid] = a.accept_batch(db, [x], 1)
    with closing(m.connect(tmp_path / "state.sqlite3")) as other:
        restored = previous(other, x.key)
        assert restored and restored.snapshot == item.request
        scope = l.submission_scope(other, a.lookup(other, x.key))
        assert scope.maximum == maximum and scope.assets == (
            item.request.references[0].identity,
        )
        if sys.platform == "win32":
            cipher = other.execute(
                "select source_url_encrypted from reference_assets"
            ).fetchone()[0]
            assert (
                b"private" not in cipher
                and p.unprotect(cipher, p.entropy(("one", 0, scope.assets[0]))).decode()
                == raw["references"][0]["url"]
            )
            with pytest.raises(p.Unavailable):
                p.unprotect(cipher, b"other context")
        for wrong in (
            replace(scope, assets=()),
            replace(scope, maximum=None),
            replace(scope, credential_identity="rotated"),
        ):
            plan = str(uuid4())
            tx.propose(other, AuthorizationRecord(plan, wrong, 100))
            tx.decide(other, plan, 2, approved=True)
            with pytest.raises(Invalid):
                l.begin_submission(other, tid, 0, 3, plan, wrong)
        assert not other.execute("select * from attempts").fetchone()
        tx.propose(other, AuthorizationRecord("correct", scope, 100))
        tx.decide(other, "correct", 2, approved=True)
        l.begin_submission(other, tid, 0, 3, "correct", scope)


@pytest.mark.parametrize("cause", ["different-user", "new-device", "missing-keystore"])
def test_lost_protection(db, tmp_path, monkeypatch, cause):
    from zhenzhen_imagegen.repository import protected as p

    tid, aid = start(db)
    l.record_remote_acceptance(db, tid, 1, aid, 4, None, "r")
    key = (SEED, "profile", X.digest)
    monkeypatch.setattr(p, "protect", lambda data, ctx: b"sealed")
    assert p.save_upload(db, key, 5, "private-link", 86400, "image/png", 123)

    def unavailable(*args):
        raise p.Unavailable(cause)

    monkeypatch.setattr(p, "unprotect", unavailable)
    monkeypatch.setattr(p, "protect", unavailable)
    with closing(m.connect(tmp_path / "state.sqlite3")) as other:
        assert p.cached(other, key, 6) is None
        assert not p.save_upload(other, key, 7, "private-link", 86400, "image/png", 123)
        assert l.remote_row(other, tid)["remote_id"] == "r"
        assert a.lookup(other, "key")["attempt_count"] == 1
        assert (
            db.execute("select url_encrypted from upload_cache").fetchone()[0]
            == b"sealed"
        )


@pytest.mark.parametrize(
    "status",
    [
        "queued",
        "uploading",
        "submitting",
        "running",
        "materializing",
        "retry_wait",
        "unknown",
        "recovery_pending",
        "failed",
        "expired",
        "succeeded",
        "closed",
    ],
)
def test_replay_all_states(db, tmp_path, status):
    _, [tid] = a.accept_batch(db, [X], 1)
    db.execute("update tasks set status=?,next_attempt_at=5", (status,))
    with closing(m.connect(tmp_path / "state.sqlite3")) as d:
        assert a.accept_batch(d, [X], 8)[1] == [tid]
        with pytest.raises(Invalid, match="IDEMPOTENCY_CONFLICT"):
            a.accept_batch(d, [replace(X, resolved_digest="c" * 64)], 9)
        assert a.lookup(d, "key")["status"] == status
        assert not d.execute("select 1 from attempts").fetchone()


@pytest.mark.parametrize("success", [True, False])
def test_terminal_poll_clears_transient_errors(db, success):
    from zhenzhen_imagegen.providers.contracts import Artifact, ResultManifest
    from zhenzhen_imagegen.repository import queue

    tid, aid = start(db)
    l.record_remote_acceptance(db, tid, 1, aid, 4, None, "remote")
    for i in range(2):
        l.poll(
            db, tid, i, 5 + i, "unrecognized", "unknown", 6 + i, error="UNKNOWN_STATUS"
        )
    r = l.remote_row(db, tid)
    assert r["poll_failure_count"] == 2 and r["last_poll_error"] == "UNKNOWN_STATUS"
    task = a.lookup(db, "key")
    if success:
        result = ResultManifest(
            "single_image", 1, (Artifact(0, "url", "https://example.org/a.png"),)
        )
        queue.finalize(db, task, 7, r, "SUCCESS", result, 1000)
    else:
        l.record_remote_terminal(
            db, tid, 2, 2, 7, "FAILURE", False, "ref", "REMOTE_GENERATION_TIMEOUT"
        )
        assert a.lookup(db, "key")["error_category"] == "REMOTE_GENERATION_TIMEOUT"
    with pytest.raises(Invalid):
        l.poll(db, tid, 2, 8, "late", "unknown", 9, error="UNKNOWN_STATUS")
    final = l.remote_row(db, tid)
    assert final["last_poll_error"] is None and final["poll_failure_count"] == 0
    assert final["next_poll_at"] is None and final["poll_count"] == 3
    assert final["normalized_status"] == ("completed" if success else "failed")
    assert any(e["event_type"] == "poll_failure" for e in tx.history(db, tid)[0])
