"""Vector search must work per workspace, and survive a redeploy.

Two production faults in the in-process vector store:

* It returned the k nearest vectors across ALL workspaces and retrieval then
  dropped the ones that weren't the caller's. Every demo workspace is seeded
  with identical documents, so the nearest k were nearly always other
  workspaces' copies and the vector half of hybrid search returned nothing.
* Vectors lived in a container-local file that a redeploy wipes, while the
  chunks live on in PostgreSQL — so everything indexed before a deploy was
  invisible to vector search afterwards.
"""
import uuid

from app.core.database import SessionLocal, init_db
from app.models import Chunk, Document, Organization, User
from app.rag import retrieval, vectorstore
from app.rag.embeddings import embed_texts

TEXT = "Expense claims above five hundred dollars require director approval within ten days."


def _workspace_with(text: str, index: bool) -> tuple[str, str]:
    init_db()
    db = SessionLocal()
    try:
        tag = uuid.uuid4().hex[:10]
        org = Organization(name=f"V {tag}", slug=f"v-{tag}")
        db.add(org)
        db.flush()
        user = User(email=f"v-{tag}@example.com", full_name="V", hashed_password="x", role="admin", org_id=org.id)
        db.add(user)
        db.flush()
        doc = Document(filename="exp.txt", title="Expense Policy", doc_type="txt",
                       owner_id=user.id, org_id=org.id, status="indexed")
        db.add(doc)
        db.flush()
        ch = Chunk(document_id=doc.id, ord=0, text=text, org_id=org.id)
        db.add(ch)
        db.commit()
        if index:
            vectorstore.get_vectorstore().upsert([ch.id], embed_texts([text]),
                                                 [{"doc_id": doc.id, "org_id": org.id}], persist=False)
        return org.id, ch.id
    finally:
        db.close()


def _vector_hits_for(org_id: str, query: str, monkeypatch) -> list[str]:
    store = vectorstore.get_vectorstore()
    seen: list[str] = []
    real = store.search

    def spy(*a, **kw):
        out = real(*a, **kw)
        seen.extend(cid for cid, _s, _p in out)
        return out

    monkeypatch.setattr(store, "search", spy)
    db = SessionLocal()
    db.info["org_id"] = org_id
    try:
        retrieval.hybrid_search(db, query, k=2)
    finally:
        db.close()
    return seen


def test_vector_hits_come_from_the_callers_workspace(monkeypatch):
    # Thirty other workspaces hold the identical chunk — the demo situation.
    for _ in range(30):
        _workspace_with(TEXT, index=True)
    mine, my_chunk = _workspace_with(TEXT, index=True)
    hits = _vector_hits_for(mine, "director approval for expense claims", monkeypatch)
    assert hits == [my_chunk]


def test_vectors_missing_after_a_redeploy_are_rebuilt(monkeypatch):
    # Indexed into the database, but the vector file was lost with the container.
    org, chunk = _workspace_with("Laptops are refreshed every three years for engineering staff.", index=False)
    store = vectorstore.get_vectorstore()
    assert store.missing([chunk]) == [chunk]
    hits = _vector_hits_for(org, "laptop refresh cycle", monkeypatch)
    assert store.missing([chunk]) == []
    assert hits == [chunk]


def test_store_search_among_only_scores_the_given_ids():
    s = vectorstore.MemoryVectorStore.__new__(vectorstore.MemoryVectorStore)
    s._items = {}
    import threading
    s._lock = threading.Lock()
    s._dirty = False
    s._saved_at = 0.0
    vecs = embed_texts(["alpha beta", "alpha beta", "gamma delta"])
    s.upsert(["a", "b", "c"], vecs, [{}, {}, {}], persist=False)
    q = embed_texts(["alpha beta"])[0]
    assert [i for i, _sc, _p in s.search(q, k=5, among=["b", "c"])] == ["b", "c"]
    top = s.search(q, k=1)[0]
    assert top[0] in {"a", "b"} and abs(top[1] - 1.0) < 1e-5   # unit-normalised cosine
