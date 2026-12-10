"""What one company — or one colleague — must never see of another's.

Found in a privacy sweep, each confirmed against the code before the fix:

* The realtime hub was one global stream. Every company's online users,
  workflow names and the first 160 characters of every AI answer went to every
  connected browser, and ``GET /api/events/recent`` returned the last 50
  events of ALL workspaces to anyone, with no token at all.
* Inside a workspace, the live feed showed colleagues' chat questions and the
  AI's answers; ``GET /api/agents/runs`` returned everyone's questions and
  answers; and the SQL assistant would read anyone's chats and memories.
"""
import json

from fastapi.testclient import TestClient

from _feature_helpers import add_member, signup
from app.agents.sql_agent import SQLAgent
from app.core.database import SessionLocal
from app.main import app
from app.models import User

SECRET_Q = "What is the Bluefin acquisition price?"


def _ask(c, h, text=SECRET_Q):
    r = c.post("/api/chat", headers=h, json={"message": text})
    assert r.status_code == 200, r.text


def _token(h):
    return h["Authorization"].removeprefix("Bearer ")


def test_event_replay_needs_a_token_and_is_per_workspace():
    with TestClient(app) as c:
        _, ha, _ = signup(c)
        _, hb, _ = signup(c)
        _ask(c, ha)
        assert c.get("/api/events/recent").status_code == 401
        mine = c.get("/api/events/recent", headers=ha).json()
        theirs = c.get("/api/events/recent", headers=hb).json()
        assert any(e["type"] in ("agent.step", "chat.message") for e in mine)
        assert not any("Bluefin" in json.dumps(e) for e in theirs)
        assert all("_org" not in e and "_user" not in e for e in mine)     # internals never leave


def test_a_colleague_does_not_see_my_questions_in_the_feed():
    with TestClient(app) as c:
        _, h, _ = signup(c)
        _, _, hm = add_member(c, h)
        _ask(c, h)
        colleague = c.get("/api/events/recent", headers=hm).json()
        assert not any("Bluefin" in json.dumps(e) for e in colleague)


def test_websocket_only_carries_my_workspaces_presence():
    with TestClient(app) as c:
        _, ha, ja = signup(c)
        _, hb, jb = signup(c)
        with c.websocket_connect(f"/api/ws?token={_token(ha)}") as wa:
            first = json.loads(wa.receive_text())
            assert first["type"] == "presence"
            with c.websocket_connect(f"/api/ws?token={_token(hb)}") as wb:
                pb = json.loads(wb.receive_text())
                assert pb["type"] == "presence"
                ids = {u["id"] for u in pb["users"]}
                assert jb["user"]["id"] in ids and ja["user"]["id"] not in ids


def test_agent_runs_hide_other_peoples_questions_and_answers():
    with TestClient(app) as c:
        _, h, _ = signup(c)
        _, _, hm = add_member(c, h)
        _ask(c, h)
        theirs = c.get("/api/agents/runs", headers=hm).json()
        assert theirs, "runs are still listed (that an agent ran is not private)"
        assert all(r["input"] == "" and r["output"] == "" for r in theirs)
        mine = c.get("/api/agents/runs", headers=h).json()
        assert any("Bluefin" in r["input"] for r in mine)


def test_sql_assistant_reads_only_my_own_chats_and_memories():
    with TestClient(app) as c:
        _, h, j = signup(c)
        _, member_id, hm = add_member(c, h, "admin")      # even another ADMIN
        _ask(c, h)
    with SessionLocal() as db:
        db.info["org_id"] = j["org"]["id"]
        colleague = db.get(User, member_id)
        agent = SQLAgent(db, colleague)
        for sql in ("SELECT content FROM messages", "SELECT title FROM conversations",
                    "SELECT input FROM agent_runs", "SELECT content FROM memory_entries"):
            scoped, params = agent._tenant_scope(sql)
            _cols, rows = agent._run_query(scoped, params)
            assert not any("Bluefin" in str(r) for r in rows), sql
        owner = SQLAgent(db, db.get(User, j["user"]["id"]))
        scoped, params = owner._tenant_scope("SELECT content FROM messages")
        _cols, rows = owner._run_query(scoped, params)
        assert any("Bluefin" in str(r) for r in rows)


def test_audit_log_via_sql_is_admin_wide_but_personal_for_others():
    with TestClient(app) as c:
        _, h, j = signup(c)
        _, member_id, _hm = add_member(c, h, "employee")
    with SessionLocal() as db:
        db.info["org_id"] = j["org"]["id"]
        admin = SQLAgent(db, db.get(User, j["user"]["id"]))
        emp = SQLAgent(db, db.get(User, member_id))
        a_scoped, a_params = admin._tenant_scope("SELECT user_id FROM audit_logs")
        e_scoped, e_params = emp._tenant_scope("SELECT user_id FROM audit_logs")
        a_rows = admin._run_query(a_scoped, a_params)[1]
        e_rows = emp._run_query(e_scoped, e_params)[1]
        assert {r[0] for r in e_rows} <= {member_id}
        assert j["user"]["id"] in {r[0] for r in a_rows}
