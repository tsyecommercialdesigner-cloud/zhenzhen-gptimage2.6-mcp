"""Current-user protection. A missing protector is never an identity transform."""

import asyncio
import json
from contextlib import asynccontextmanager
from uuid import uuid4
from weakref import WeakValueDictionary

from .transactions import require, write


class Unavailable(RuntimeError):
    pass


def protect(data: bytes, context: bytes) -> bytes:
    try:
        import win32crypt

        return win32crypt.CryptProtectData(data, None, context, None, None, 1)
    except Exception:  # noqa: BLE001 - platform errors may contain sensitive payloads
        raise Unavailable("Protected storage unavailable") from None


def unprotect(data: bytes, context: bytes) -> bytes:
    try:
        import win32crypt

        return win32crypt.CryptUnprotectData(data, context, None, None, 1)[1]
    except Exception:  # noqa: BLE001 - platform errors may contain sensitive payloads
        raise Unavailable("Protected data unavailable") from None


def entropy(key):
    return json.dumps(["imagegen", 1, *key], separators=(",", ":")).encode()


class UploadLocks:
    """One per backend. Recheck cache inside the lock, never hold SQLite over upload."""

    def __init__(self):
        self._locks = WeakValueDictionary()

    @asynccontextmanager
    async def serial(self, key):
        async with self._locks.setdefault(key, asyncio.Lock()):
            yield


LOOKUP = """SELECT * FROM upload_cache WHERE provider=? AND credential_identity=? AND asset_sha256=?
 AND reusable_until>? AND invalidated_at IS NULL ORDER BY reusable_until DESC LIMIT 1"""


def cached(db, key, now, max_bytes=None):
    row = db.execute(LOOKUP, (*key, now)).fetchone()
    if not row:
        return None
    try:
        if max_bytes is not None and row["bytes"] > max_bytes:
            from ..domain.models import Invalid

            raise Invalid("bytes")
        return row["upload_id"], unprotect(row["url_encrypted"], entropy(key)).decode()
    except Unavailable:
        return None


def save_upload(db, key, now, url, expires_seconds, mime, size):
    uid = str(uuid4())
    expires = now + expires_seconds * 1000
    require(expires > now + 1800000)
    try:
        cipher = protect(url.encode(), entropy(key))
    except Unavailable:
        return None
    with write(db):
        old = cached(db, key, now)
        if old:
            return old
        db.execute(
            """INSERT INTO upload_cache(upload_id,provider,credential_identity,asset_sha256,file_type,mime_type,bytes,url_encrypted,uploaded_at,expires_at,reusable_until)
            VALUES(?,?,?,?,'image',?,?,?,?,?,?)""",
            (uid, *key, mime, size, cipher, now, expires, expires - 1800000),
        )
    return uid, url


def link(db, tid, asset, uid, purpose, now, reused):
    with write(db):
        require(
            db.execute(
                """SELECT 1 FROM tasks t JOIN reference_assets a USING(task_id) JOIN upload_cache u
          ON u.provider=t.provider AND u.credential_identity=t.credential_identity AND u.asset_sha256=a.sha256
          WHERE t.task_id=? AND a.asset_id=? AND a.source_kind!='public_url' AND u.upload_id=?
          AND u.invalidated_at IS NULL AND u.reusable_until>?""",
                (tid, asset, uid, now),
            ).fetchone()
        )
        db.execute(
            """UPDATE task_uploads SET superseded_at=? WHERE task_id=? AND asset_id=? AND purpose=? AND superseded_at IS NULL""",
            (now, tid, asset, purpose),
        )
        db.execute(
            "INSERT INTO task_uploads VALUES(?,?,?,?,?,?,?,NULL)",
            (str(uuid4()), tid, asset, uid, purpose, int(reused), now),
        )
        db.execute(
            "UPDATE upload_cache SET last_used_at=? WHERE upload_id=?", (now, uid)
        )


def expire(db, now):
    with write(db):
        db.execute(
            "UPDATE upload_cache SET url_encrypted=NULL,invalidated_at=?,invalid_reason='expired' WHERE expires_at<=? AND invalidated_at IS NULL",
            (now, now),
        )
        db.execute(
            "UPDATE result_manifests SET sources_encrypted=NULL,revision=revision+1,updated_at=? WHERE expires_at<=? AND sources_encrypted IS NOT NULL AND coalesce(json_extract(manifest_json,'$.contains_inline'),0)=0",
            (now, now),
        )
