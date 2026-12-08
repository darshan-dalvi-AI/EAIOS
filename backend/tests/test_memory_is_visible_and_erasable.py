"""What the assistant remembers about a person must be visible and erasable.

Settings showed three hard-coded sample memories in every real workspace, the
GDPR-style export omitted memories, and "erase my data" left them behind.
"""
from fastapi.testclient import TestClient

from app.main import app


def _signup(c: TestClient, email: str) -> dict:
    c.post("/api/auth/register", json={"email": email, "full_name": "Mem Tester", "password": "password123"})
    r = c.post("/api/auth/login", json={"email": email, "password": "password123"})
    return {"Authorization": f"Bearer {r.json()['token']['access_token']}"}


def _remember(c, h, fact: str):
    r = c.post("/api/chat", headers=h, json={"message": f"remember that {fact}", "agent": "memory"})
    assert r.status_code == 200


def test_remembered_facts_are_listed_for_their_owner_only():
    with TestClient(app) as c:
        a = _signup(c, "mem-a@test.dev")
        b = _signup(c, "mem-b@test.dev")
        _remember(c, a, "my fiscal year starts in July")
        mine = c.get("/api/me/memories", headers=a).json()
        assert any("fiscal year" in m["content"] for m in mine)
        assert not any("fiscal year" in m["content"] for m in c.get("/api/me/memories", headers=b).json())


def test_a_memory_can_be_forgotten_and_only_by_its_owner():
    with TestClient(app) as c:
        a = _signup(c, "mem-c@test.dev")
        b = _signup(c, "mem-d@test.dev")
        _remember(c, a, "I prefer bullet points")
        mid = c.get("/api/me/memories", headers=a).json()[0]["id"]
        assert c.delete(f"/api/me/memories/{mid}", headers=b).status_code == 404
        assert c.delete(f"/api/me/memories/{mid}", headers=a).status_code == 204
        assert all(m["id"] != mid for m in c.get("/api/me/memories", headers=a).json())


def test_export_includes_memories_and_erase_removes_them():
    with TestClient(app) as c:
        a = _signup(c, "mem-e@test.dev")
        _remember(c, a, "our board meets quarterly")
        export = c.get("/api/me/export", headers=a).json()
        assert any("board meets" in m["content"] for m in export["memories"])
        removed = c.delete("/api/me/data", headers=a).json()["removed"]
        assert removed["memories"] >= 1
        assert c.get("/api/me/memories", headers=a).json() == []
