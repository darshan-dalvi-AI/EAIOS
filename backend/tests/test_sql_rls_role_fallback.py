"""A database that refuses the restricted role must not break SQL questions.

Found on the live site: once agent queries carried their workspace, every
SQL question ran under the RLS backstop role and Postgres answered
"permission denied to set role eaios_restricted" - the app login had never
been made a member. Setup now grants membership and only enables the backstop
when the role can actually be assumed; if it stops working at runtime, the
query runs on the guarded request session instead of failing.
"""
from types import SimpleNamespace

from app.agents import sql_agent
from app.agents.sql_agent import SQLAgent
from app.core import database
from app.core.database import SessionLocal


class _Trans:
    def rollback(self):
        pass


class _RefusingConn:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def begin(self):
        return _Trans()

    def execute(self, stmt, *a, **k):
        if "SET LOCAL ROLE" in str(stmt):
            raise RuntimeError('permission denied to set role "eaios_restricted"')
        raise AssertionError("nothing else may run on this connection after the refusal")


def test_a_refused_role_falls_back_to_the_guarded_session(monkeypatch):
    monkeypatch.setattr(database, "_rls_ready", True)
    monkeypatch.setattr(database, "_is_sqlite", False)
    monkeypatch.setattr(sql_agent, "engine", SimpleNamespace(connect=lambda: _RefusingConn()))
    with SessionLocal() as db:
        db.info["org_id"] = "org-test"
        agent = SQLAgent(db, SimpleNamespace(id="u", org_id="org-test"))
        cols, rows = agent._run_query("SELECT 41 + 1 AS answer", {})
    assert cols == ["answer"] and rows == [[42]]
    assert database.rls_enabled() is False


def test_query_errors_still_reach_the_self_correction_loop(monkeypatch):
    class _BadQueryConn(_RefusingConn):
        def execute(self, stmt, *a, **k):
            if "no_such_table" in str(stmt):
                raise RuntimeError("relation does not exist")
            return None

    monkeypatch.setattr(database, "_rls_ready", True)
    monkeypatch.setattr(database, "_is_sqlite", False)
    monkeypatch.setattr(sql_agent, "engine", SimpleNamespace(connect=lambda: _BadQueryConn()))
    with SessionLocal() as db:
        db.info["org_id"] = "org-test"
        agent = SQLAgent(db, SimpleNamespace(id="u", org_id="org-test"))
        try:
            agent._run_query("SELECT * FROM no_such_table", {})
        except RuntimeError as exc:
            assert "does not exist" in str(exc)
        else:
            raise AssertionError("a bad query must raise so the agent can correct it")
    assert database.rls_enabled() is True
