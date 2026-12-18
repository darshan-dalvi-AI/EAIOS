"""A full connection pool is "busy, try again", not a database error.

Found on the live site: uploading many files at once exhausted the pool
(5 + 5 overflow) and some uploads came back 500 "Something went wrong" - the
pool timeout surfaced inside response serialisation. The upload reply is now
built while the request still holds its connection, and a pool timeout
anywhere is answered 503 with Retry-After, which the app's upload retries.
"""
from fastapi.testclient import TestClient
from sqlalchemy.exc import TimeoutError as PoolTimeout

from _feature_helpers import signup
from app.api.routes import documents
from app.main import app


def test_a_busy_pool_answers_503_with_retry_after(monkeypatch):
    with TestClient(app) as c:
        _, h, _ = signup(c)

        def busy(*_a, **_k):
            raise PoolTimeout("QueuePool limit of size 5 overflow 5 reached, connection timed out, timeout 10.00")

        monkeypatch.setattr(documents.uploads, "stream_to_disk", busy)
        r = c.post("/api/documents/upload", headers=h, files={"file": ("a.txt", b"hello world", "text/plain")})
        assert r.status_code == 503, r.text
        assert r.headers.get("retry-after") == "3"
        assert r.json()["retry"] is True and "busy" in r.json()["detail"]


def test_upload_reply_is_complete():
    with TestClient(app) as c:
        _, h, _ = signup(c)
        r = c.post("/api/documents/upload", headers=h, files={"file": ("notes_q4.txt", b"Quarterly notes.", "text/plain")})
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["id"] and body["title"] == "Notes Q4" and body["size_bytes"] == len(b"Quarterly notes.")


def test_upload_holds_no_connection_while_its_document_waits_to_index(monkeypatch):
    """The real cause on the live site: the reply was built after the last
    commit, so serialising it reopened a transaction - and the request's
    session stays open until its background indexing finishes. Each queued
    upload kept a pooled connection, and the tenth one exhausted the pool."""
    from app.core.database import engine

    seen = []
    monkeypatch.setattr(documents.pipeline, "ingest_document",
                        lambda *_a, **_k: seen.append(engine.pool.checkedout()))
    with TestClient(app) as c:
        _, h, _ = signup(c)
        r = c.post("/api/documents/upload", headers=h, files={"file": ("b.txt", b"some text", "text/plain")})
        assert r.status_code == 201, r.text
    assert seen == [0], f"connections held while indexing waited: {seen}"
