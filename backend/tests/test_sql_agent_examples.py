"""The SQL agent must see how values are written, and recover from a guess.

Seen on the live site with a real model: asked for Orion's late October
orders, it wrote  customer = 'Orion Motors' AND due_date LIKE '%Oct 2026%'
while the data says 'Orion Motors Ltd.' and '2026-10-08'. The query ran,
returned nothing, and the answer was simply wrong. The schema now carries a
few real values per text column, and an empty result gets one re-check.
"""
from fastapi.testclient import TestClient

from _feature_helpers import signup
from app.agents import sql_agent
from app.agents.sql_agent import SQLAgent, schema_description
from app.core.database import SessionLocal
from app.main import app
from app.models import User

CSV = ("po_number,customer,due_date,days_late\n"
       "PO-ORN-1042,Orion Motors Ltd.,2026-10-08,4\n"
       "PO-ORN-1047,Orion Motors Ltd.,2026-10-15,2\n"
       "PO-KVR-1003,Kaveri Tractors Ltd.,2026-10-09,0\n")


def _workspace_with_orders():
    with TestClient(app) as c:
        _, h, j = signup(c)
        r = c.post("/api/documents/upload", headers=h, files={"file": ("orders.csv", CSV.encode(), "text/csv")})
        assert r.status_code == 201, r.text
    return j


def _table(db):
    from app.models import DataTable
    return db.query(DataTable).filter(DataTable.doc_title.ilike("%orders%")).first().table_name


def test_schema_shows_real_values_for_text_columns():
    j = _workspace_with_orders()
    with SessionLocal() as db:
        db.info["org_id"] = j["org"]["id"]
        schema = schema_description(db)
    assert "'Orion Motors Ltd.'" in schema
    assert "'2026-10-08'" in schema
    assert "e.g." in schema


class _FakeLLM:
    name = "fake"


def _agent(j):
    db = SessionLocal()
    db.info["org_id"] = j["org"]["id"]
    return db, SQLAgent(db, db.get(User, j["user"]["id"]))


def test_an_empty_result_is_rechecked_against_the_examples(monkeypatch):
    j = _workspace_with_orders()
    db, agent = _agent(j)
    try:
        t = _table(db)
        wrong = f"SELECT po_number FROM {t} WHERE customer = 'Orion Motors' AND days_late > 0"
        right = f"SELECT po_number FROM {t} WHERE customer = 'Orion Motors Ltd.' AND days_late > 0"
        monkeypatch.setattr("app.llm.provider.get_llm", lambda: _FakeLLM())
        monkeypatch.setattr(SQLAgent, "_generate", lambda self, q: wrong)
        monkeypatch.setattr(sql_agent, "safe_complete", lambda system, prompt: right)
        out = agent.answer("Which Orion orders were late?")
        assert out.sql == right
        assert sorted(r[0] for r in out.rows) == ["PO-ORN-1042", "PO-ORN-1047"]
        assert "Re-checked" in out.explanation
    finally:
        db.close()


def test_a_genuinely_empty_answer_stays_empty(monkeypatch):
    j = _workspace_with_orders()
    db, agent = _agent(j)
    try:
        t = _table(db)
        first = f"SELECT po_number FROM {t} WHERE days_late > 30"
        monkeypatch.setattr("app.llm.provider.get_llm", lambda: _FakeLLM())
        monkeypatch.setattr(SQLAgent, "_generate", lambda self, q: first)
        monkeypatch.setattr(sql_agent, "safe_complete", lambda system, prompt: f"SELECT po_number FROM {t} WHERE days_late > 40")
        out = agent.answer("Which orders were more than 30 days late?")
        assert out.sql == first and out.rows == []
        assert "Re-checked" not in out.explanation
    finally:
        db.close()


def test_the_recheck_cannot_escape_the_guardrails(monkeypatch):
    j = _workspace_with_orders()
    db, agent = _agent(j)
    try:
        t = _table(db)
        first = f"SELECT po_number FROM {t} WHERE customer = 'Nobody'"
        monkeypatch.setattr("app.llm.provider.get_llm", lambda: _FakeLLM())
        monkeypatch.setattr(SQLAgent, "_generate", lambda self, q: first)
        monkeypatch.setattr(sql_agent, "safe_complete", lambda system, prompt: f"DELETE FROM {t}")
        out = agent.answer("anything")
        assert out.sql == first and out.rows == []
        assert db.execute(sql_agent.text(f'SELECT COUNT(*) FROM "{t}"')).scalar() == 3
    finally:
        db.close()
