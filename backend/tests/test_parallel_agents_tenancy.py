"""Agents running in parallel must stay inside the asker's workspace.

Found on the live site while loading a demo company: a brand-new demo
workspace's answer cited "02 Dyd Incident Response Runbook", a document that
existed only in another company's workspace.

Cause: with a real model the semantic router fans each question out to agents
running in parallel threads, and each thread opens a fresh database session.
That session never learned which workspace it served, and the tenant filter
only applies when it knows — so the Document Agent searched every company's
passages and the SQL Agent's guard let raw SQL through unscoped. The offline
test model routes questions one at a time, which is why no earlier test hit
this path. These tests force the parallel path.
"""
from fastapi.testclient import TestClient

from _feature_helpers import signup
from app.agents import orchestrator
from app.agents.sql_agent import SQLAgent
from app.core.database import SessionLocal
from app.main import app
from app.models import User

SECRET = ("Project Zephyr Falcon budget memo. The Zephyr Falcon programme budget is 4,20,000 rupees "
          "and its launch partner is Halcyon Aerospace.")


def _upload(c, h, name, text):
    r = c.post("/api/documents/upload", headers=h, files={"file": (name, text.encode(), "text/plain")})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_parallel_document_agent_never_reads_another_workspace(monkeypatch):
    question = "What is the Zephyr Falcon programme budget and who is the launch partner?"
    monkeypatch.setattr(orchestrator, "semantic_route", lambda text: [("document", text)])
    with TestClient(app) as c:
        _, ha, _ = signup(c)
        secret_doc = _upload(c, ha, "zephyr.txt", SECRET)
        _, hb, _ = signup(c)
        _upload(c, hb, "handbook.txt", "Employees receive 21 days of earned leave every year.")
        r = c.post("/api/chat", headers=hb, json={"message": question})
        assert r.status_code == 200, r.text
        body = r.text
        assert secret_doc not in body
        assert "Zephyr" not in r.json()["message"]["content"] or "Halcyon" not in r.json()["message"]["content"]
        assert all(x["doc_id"] != secret_doc for x in r.json().get("retrieved", []))


def test_parallel_sql_agent_counts_only_its_own_documents(monkeypatch):
    monkeypatch.setattr(orchestrator, "semantic_route",
                        lambda text: [("sql", "How many documents are there by type?")])
    with TestClient(app) as c:
        _, ha, _ = signup(c)
        for i in range(3):
            _upload(c, ha, f"a{i}.txt", f"Workspace A document number {i}.")
        _, hb, _ = signup(c)
        _upload(c, hb, "b.txt", "Workspace B has one document.")
        r = c.post("/api/chat", headers=hb, json={"message": "count my documents by type"})
        assert r.status_code == 200, r.text
        content = r.json()["message"]["content"]
        # B has one document; an unscoped query would count all four.
        assert content.strip().splitlines()[-1].strip().endswith("1"), content
        assert "4" not in content.strip().splitlines()[-1], content


def test_an_agent_pins_a_bare_session_to_its_users_workspace():
    with TestClient(app) as c:
        _, ha, ja = signup(c)
        _upload(c, ha, "secret.txt", SECRET)
        _, hb, jb = signup(c)
    with SessionLocal() as bare:                       # no workspace set, as in a worker thread
        user_b = bare.get(User, jb["user"]["id"])
        agent = SQLAgent(bare, user_b)
        assert bare.info.get("org_id") == jb["org"]["id"]
        scoped, params = agent._tenant_scope("SELECT title FROM documents")
        _cols, rows = agent._run_query(scoped, params)
        assert not any("zephyr" in str(r).lower() for r in rows)
