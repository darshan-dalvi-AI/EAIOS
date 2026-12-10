"""Indexing a document must not flood the database.

The knowledge-graph step used to look up every entity, every co-occurring
pair and every mention count with its own query — about 1,070 statements for
one ordinary document. Against the hosted database each is a network round
trip, so a single upload took tens of seconds, and on the small production
server it starved every other request while it ran: on a phone, Knowledge and
Admin sat on "Loading…" for 20–50 seconds after signing up.

These pin the batched version: a bounded number of statements whatever the
document's size, and a graph that is exactly as correct as before.
"""
import os
import tempfile

from fastapi.testclient import TestClient
from sqlalchemy import event

from _feature_helpers import signup, upload
from app.core.database import engine
from app.main import app
from app.rag import pipeline

CONTRACT = (
    "Wexford Analytics signed the Bramblewood agreement with Halden Partners. "
    "Dr. Mira Okafor of Wexford Analytics reviewed the Bramblewood terms. "
    "Halden Partners invoiced Wexford Analytics in March for the Bramblewood work. "
)


def _graph(c, h):
    g = c.get("/api/graph", headers=h, params={"limit": 200}).json()
    return {n["name"]: n for n in g["nodes"]}, g["edges"]


def test_a_large_document_indexes_in_a_bounded_number_of_queries():
    with TestClient(app) as c:
        _, h, _ = signup(c)
        doc_id = upload(c, h, "contract.txt", CONTRACT)
        # Re-index a document ~40x longer, counting every SQL statement.
        long_text = "\n\n".join(f"Section {i}. " + CONTRACT for i in range(40))
        path = os.path.join(tempfile.mkdtemp(), "contract.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write(long_text)
        n = [0]

        def count(*_a, **_k):
            n[0] += 1

        event.listen(engine, "before_cursor_execute", count)
        try:
            pipeline.ingest_document(doc_id, path)
        finally:
            event.remove(engine, "before_cursor_execute", count)
        assert n[0] < 150, f"indexing ran {n[0]} SQL statements"
        nodes, _ = _graph(c, h)
        assert "Wexford Analytics" in nodes


def test_mentions_and_edges_add_up_across_documents():
    with TestClient(app) as c:
        _, h, _ = signup(c)
        upload(c, h, "one.txt", CONTRACT)
        nodes1, edges1 = _graph(c, h)
        assert "Wexford Analytics" in nodes1 and "Halden Partners" in nodes1
        first = nodes1["Wexford Analytics"]["mentions"]
        assert first >= 1

        upload(c, h, "two.txt", CONTRACT)
        nodes2, edges2 = _graph(c, h)
        # Same entity, not a duplicate; its mentions now span both documents.
        assert sum(1 for name in nodes2 if name == "Wexford Analytics") == 1
        assert nodes2["Wexford Analytics"]["mentions"] == 2 * first

        wex, hal = nodes2["Wexford Analytics"]["id"], nodes2["Halden Partners"]["id"]
        pair = {wex, hal}
        w2 = [e["weight"] for e in edges2 if {e["source"], e["target"]} == pair]
        w1 = [e["weight"] for e in edges1 if {e["source"], e["target"]} == pair]
        assert w1 and w2 and sum(w2) == 2 * sum(w1)


def test_reindexing_does_not_double_count():
    with TestClient(app) as c:
        _, h, _ = signup(c)
        doc_id = upload(c, h, "one.txt", CONTRACT)
        before, _ = _graph(c, h)
        assert c.post(f"/api/documents/{doc_id}/reindex", headers=h).status_code in (200, 202)
        after, _ = _graph(c, h)
        assert after["Wexford Analytics"]["mentions"] == before["Wexford Analytics"]["mentions"]
