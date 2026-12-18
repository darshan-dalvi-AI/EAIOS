"""A document deleted while it waits to be indexed is not an error.

Seen in the live server's error log: "Ingestion failed ... ObjectDeletedError"
and "Supabase Storage upload failed ... No such file or directory" each time
starter samples were cleared, or a file deleted, before its background jobs
ran. Nothing was wrong, but the error log filled with alarms that hid real
problems. Both jobs now notice the deletion, skip quietly and tidy up.
"""
import logging

from fastapi.testclient import TestClient

from _feature_helpers import signup
from app.core import storage
from app.core.database import SessionLocal
from app.main import app
from app.models import Chunk, DataTable, Document
from app.rag import pipeline


def test_indexing_skips_a_document_deleted_mid_way(monkeypatch, caplog):
    with TestClient(app) as c:
        _, h, j = signup(c)
        org = j["org"]["id"]

        real_parse = pipeline.parse_file

        def parse_then_owner_deletes(path, doc_type):
            blocks = real_parse(path, doc_type)
            with SessionLocal() as other:
                other.info["org_id"] = org
                other.query(Document).filter(Document.title == "Gone Soon").delete()
                other.commit()
            return blocks

        monkeypatch.setattr(pipeline, "parse_file", parse_then_owner_deletes)
        csv = b"name,amount\nA,1\nB,2\n"
        with caplog.at_level(logging.INFO, logger="eaios.pipeline"):
            r = c.post("/api/documents/upload", headers=h, files={"file": ("gone_soon.csv", csv, "text/csv")})
        assert r.status_code == 201
        doc_id = r.json()["id"]

    assert not [rec for rec in caplog.records if rec.levelno >= logging.ERROR]
    assert any("deleted while indexing" in rec.getMessage() for rec in caplog.records)
    with SessionLocal() as db:
        assert db.query(Chunk).filter(Chunk.document_id == doc_id).count() == 0
        assert db.query(DataTable).filter(DataTable.document_id == doc_id).count() == 0


def test_storage_mirror_skips_a_file_that_is_already_gone(monkeypatch, caplog, tmp_path):
    calls = []
    monkeypatch.setattr(storage, "enabled", lambda: True)
    monkeypatch.setattr(storage.httpx, "post", lambda *a, **k: calls.append(a))
    with caplog.at_level(logging.INFO, logger=storage.log.name):
        storage.put("abc.txt", str(tmp_path / "abc.txt"))
    assert calls == []
    assert not [rec for rec in caplog.records if rec.levelno >= logging.WARNING]


def test_storage_mirror_reports_a_refused_upload(monkeypatch, caplog, tmp_path):
    f = tmp_path / "abc.txt"
    f.write_text("hello")

    class Refused:
        status_code = 403

    monkeypatch.setattr(storage, "enabled", lambda: True)
    monkeypatch.setattr(storage, "_object_url", lambda key: "https://storage.example/" + key)
    monkeypatch.setattr(storage, "_headers", lambda: {})
    monkeypatch.setattr(storage.httpx, "post", lambda *a, **k: Refused())
    with caplog.at_level(logging.WARNING, logger=storage.log.name):
        storage.put("abc.txt", str(f))
    assert any("403" in rec.getMessage() for rec in caplog.records)


def test_digest_does_not_greet_a_job_title():
    """Seen in the live demo: the morning digest opened "Good morning, System."
    because the demo persona is called "System Administrator"."""
    from types import SimpleNamespace

    from app.services.demo import is_persona_name

    assert is_persona_name("System Administrator") and is_persona_name("Staff Member")
    assert not is_persona_name("Asha Rao")
