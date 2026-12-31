"""Audit the last shipped schema and the independent authorization facts."""

import hashlib
import json
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image

from zhenzhen_gptimage.artifacts.export import export_original
from zhenzhen_gptimage.repository.database import connect, initialize
from zhenzhen_imagegen.domain.models import Invalid
from zhenzhen_imagegen.repository.authorization import AuthorizationRecord

F = json.loads(
    (Path(__file__).parents[1] / "fixtures/contracts/resume.json").read_text("utf8")
)


def test_legacy_scope(tmp_path, monkeypatch):
    for name in ("ZHENZHEN_IMAGE_API_KEY", "ZHENZHEN_GPTIMAGEGEN_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    path = tmp_path / "state.sqlite3"
    folder = tmp_path / "images"
    folder.mkdir()
    image = folder / "legacy.0.png"
    Image.new("RGB", (2, 2)).save(image)
    payload = image.read_bytes()
    sha = hashlib.sha256(payload).hexdigest()
    with closing(connect(path)) as db:
        initialize(db)
        assert db.execute("pragma user_version").fetchone()[0] == 4
        columns = {
            r[0]
            for r in db.execute(
                "select p.name from sqlite_schema s,pragma_table_info(s.name) p where s.type='table'"
            )
        }
        assert not columns.intersection(
            {"credential_identity", "consumed_at", "approved_at"}
        )
        assert {
            r[0]
            for r in db.execute(
                "select s.name from sqlite_schema s, pragma_table_info(s.name) p where p.name='plan_id'"
            )
        } == {"artifact_cleanup_events", "auxiliary_cleanup_events"}
        db.execute(
            """insert into tasks(task_id,idempotency_key,channel,family,width,height,resolved_model,input_digest,resolved_digest,snapshot_json,status,created_at,updated_at,deadline_at)
            values('legacy','old','images','flare',2,2,'gpt-image-2.6-flare',?,?,'{}','succeeded',1,1,600001)""",
            (sha, sha),
        )
        db.execute(
            "insert into image_artifacts values('legacy',0,?,?,'image/png',?,2,2,null,1)",
            (str(image), sha, len(payload)),
        )
    active = AuthorizationRecord.decode(F["pending"] | F["approved"])
    approved = active.grant()
    now = F["consumed"]["consumed_at"]
    for identity in ("", F["rotated"]["credential_identity"]):
        with pytest.raises(Invalid, match="CREDENTIAL_IDENTITY_MISMATCH"):
            approved.verify(
                replace(active.scope, credential_identity=identity), now, sent=False
            )
    approved.verify(active.scope, now, sent=False)
    assert active.encode() == F["pending"] | F["approved"]
    with closing(connect(path)) as db:
        row = dict(db.execute("select * from image_artifacts").fetchone())
        dest = tmp_path / "copy.png"
        assert (
            export_original(row, None, dest, managed_data_dir=tmp_path)["sha256"] == sha
        )
        assert dest.read_bytes() == payload
