"""The public schema probe must not be a way to tie up the database.

Measured on the live site: /api/health/schema took 45-48 seconds (it reflects
every table's indexes and constraints over the network) and needs no login.
A handful of anonymous requests could hold every pooled connection. It now
runs once at a time and reuses its answer for ten minutes.
"""
import threading
import time

from fastapi.testclient import TestClient

import app.main as main
from app.core import database


def test_probe_runs_once_and_is_reused(monkeypatch):
    calls = []

    def slow_probe():
        calls.append(1)
        time.sleep(0.2)
        return []

    monkeypatch.setattr(database, "stale_global_uniques", slow_probe)
    monkeypatch.setattr(database, "missing_cascades", lambda: [])
    monkeypatch.setitem(main._schema_probe, "value", None)
    monkeypatch.setitem(main._schema_probe, "at", 0.0)

    with TestClient(main.app) as c:
        results = []
        threads = [threading.Thread(target=lambda: results.append(c.get("/api/health/schema").json()))
                   for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        again = c.get("/api/health/schema").json()

    assert len(calls) == 1, f"probe ran {len(calls)} times"
    assert again["status"] == "ok"
    assert {r["status"] for r in results} <= {"ok", "checking"}


def test_health_says_whether_sql_rls_is_active():
    with TestClient(main.app) as c:
        body = c.get("/api/health").json()
    assert body["sql_rls"] is False          # SQLite: the regex guard alone
