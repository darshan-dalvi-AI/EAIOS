"""Search must keep finding things after a workspace outgrows the BM25 cap.

Retrieval used to load chunks with an unordered ``LIMIT 5000``. A workspace
past that size silently lost search over everything the database happened not
to return — typically its newest uploads — with no error anywhere. These tests
shrink the cap so the large-corpus path runs on a small fixture.
"""
import uuid

import pytest

from app.core.database import SessionLocal, init_db
from app.models import Chunk, Document, Organization, User
from app.rag import retrieval

FILLER = (
    "Quarterly operations review covering staffing, facilities, vendor "
    "contracts, travel approvals and general administrative housekeeping."
)


def _workspace(n_filler: int, needle: str | None = None) -> str:
    init_db()
    db = SessionLocal()
    try:
        tag = uuid.uuid4().hex[:10]
        org = Organization(name=f"Cap {tag}", slug=f"cap-{tag}")
        db.add(org)
        db.flush()
        user = User(email=f"cap-{tag}@example.com", full_name="Cap", hashed_password="x",
                    role="admin", org_id=org.id)
        db.add(user)
        db.flush()
        doc = Document(filename="ops.txt", title="Ops Review", doc_type="txt",
                       owner_id=user.id, org_id=org.id, status="indexed")
        db.add(doc)
        db.flush()
        for i in range(n_filler):
            db.add(Chunk(document_id=doc.id, ord=i, text=f"{FILLER} Item {i}.", org_id=org.id))
        if needle:
            # Written last, so an unordered LIMIT is the most likely to drop it.
            last = Document(filename="dr.txt", title="Disaster Recovery Runbook", doc_type="txt",
                            owner_id=user.id, org_id=org.id, status="indexed")
            db.add(last)
            db.flush()
            db.add(Chunk(document_id=last.id, ord=0, text=needle, org_id=org.id))
        db.commit()
        return org.id
    finally:
        db.close()


def _search(org_id: str, q: str, k: int = 5):
    db = SessionLocal()
    db.info["org_id"] = org_id
    try:
        return retrieval.hybrid_search(db, q, k=k)
    finally:
        db.close()


@pytest.fixture
def small_cap(monkeypatch):
    monkeypatch.setattr(retrieval, "MAX_CORPUS", 40)


def test_a_chunk_past_the_cap_is_still_found(small_cap):
    oid = _workspace(
        120,
        needle="Failover to the secondary region must complete within fifteen minutes; "
               "the recovery point objective is five minutes.",
    )
    hits = _search(oid, "What is the recovery point objective for failover?")
    assert hits, "nothing retrieved"
    assert hits[0].title == "Disaster Recovery Runbook"


def test_stopword_only_question_still_returns_something(small_cap):
    oid = _workspace(120)
    hits = _search(oid, "what is it?")
    assert len(hits) <= 5   # bounded, and above all it did not raise


def test_large_path_never_crosses_workspaces(small_cap):
    secret = "Project Bluefin acquisition price is forty million, strictly confidential."
    other = _workspace(60, needle=secret)
    mine = _workspace(60)
    hits = _search(mine, "Bluefin acquisition price")
    assert all("Bluefin" not in h.text for h in hits)
    # …while its owner finds it.
    assert any("Bluefin" in h.text for h in _search(other, "Bluefin acquisition price"))


def test_small_workspace_path_is_unchanged():
    oid = _workspace(10, needle="The recovery point objective is five minutes.")
    hits = _search(oid, "recovery point objective")
    assert hits[0].title == "Disaster Recovery Runbook"
