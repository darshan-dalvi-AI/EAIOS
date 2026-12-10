"""Notes: private by default, shareable into the knowledge base, web clipping
that can't be pointed at the server's own network."""
import pytest
from fastapi.testclient import TestClient

from _feature_helpers import add_member, signup
from app.core import safe_http
from app.core.database import SessionLocal
from app.main import app
from app.models import Document
from app.rag.retrieval import hybrid_search


def test_notes_are_private_to_their_owner():
    with TestClient(app) as c:
        _, h, _ = signup(c)
        _, _, hm = add_member(c, h, "admin")
        n = c.post("/api/notes", headers=h, json={"title": "Salary thoughts", "body": "private"}).json()
        assert c.get("/api/notes", headers=hm).json() == []                      # not even another admin
        assert c.patch(f"/api/notes/{n['id']}", headers=hm, json={"title": "x"}).status_code == 404
        assert c.delete(f"/api/notes/{n['id']}", headers=hm).status_code == 404
        assert [x["title"] for x in c.get("/api/notes", headers=h).json()] == ["Salary thoughts"]


def test_search_and_pin():
    with TestClient(app) as c:
        _, h, _ = signup(c)
        a = c.post("/api/notes", headers=h, json={"title": "Vendor list", "body": "Acme, Globex"}).json()
        c.post("/api/notes", headers=h, json={"title": "Ideas", "body": "offsite in Goa"})
        c.patch(f"/api/notes/{a['id']}", headers=h, json={"pinned": True})
        listed = c.get("/api/notes", headers=h).json()
        assert listed[0]["id"] == a["id"]
        assert [x["title"] for x in c.get("/api/notes?q=goa", headers=h).json()] == ["Ideas"]


def test_sharing_puts_a_note_into_the_knowledge_base_and_unsharing_removes_it():
    with TestClient(app) as c:
        _, h, j = signup(c)
        org = j["org"]["id"]
        n = c.post("/api/notes", headers=h, json={
            "title": "Quokka escalation path",
            "body": "For Project Quokka outages page the on-call lead, then the VP of Platform within 30 minutes."}).json()
        assert n["document_id"] is None
        shared = c.patch(f"/api/notes/{n['id']}", headers=h, json={"shared": True}).json()
        doc_id = shared["document_id"]
        assert doc_id
        with SessionLocal() as db:
            db.info["org_id"] = org
            assert db.get(Document, doc_id).status == "indexed"
            assert any("Quokka" in r.text for r in hybrid_search(db, "Quokka escalation", k=3))
        c.patch(f"/api/notes/{n['id']}", headers=h, json={"shared": False})
        with SessionLocal() as db:
            db.info["org_id"] = org
            assert db.get(Document, doc_id) is None
            assert not any("Quokka" in r.text for r in hybrid_search(db, "Quokka escalation", k=3))


def test_clip_saves_page_text(monkeypatch):
    html = (b"<html><head><title>Remote Work Guide</title><script>evil()</script></head>"
            b"<body><nav>menu</nav><h1>Remote work</h1><p>Core hours are 11 to 4 IST.</p></body></html>")
    monkeypatch.setattr(safe_http, "fetch", lambda url, accept="*/*": ("https://ex.com/guide", "text/html", html))
    with TestClient(app) as c:
        _, h, _ = signup(c)
        n = c.post("/api/notes/clip", headers=h, json={"url": "https://ex.com/guide"}).json()
        assert n["title"] == "Remote Work Guide"
        assert "Core hours are 11 to 4 IST." in n["body"] and "evil" not in n["body"]
        assert n["source_url"] == "https://ex.com/guide" and n["shared"] is False


@pytest.mark.parametrize("url", [
    "http://127.0.0.1:8000/api/health", "http://localhost/", "http://169.254.169.254/latest/meta-data",
    "http://10.0.0.5/", "http://[::1]/", "file:///etc/passwd", "ftp://example.com/x",
    "http://user:pass@93.184.216.34/",
])
def test_clip_refuses_private_or_odd_addresses(url):
    with TestClient(app) as c:
        _, h, _ = signup(c)
        r = c.post("/api/notes/clip", headers=h, json={"url": url})
        assert r.status_code == 400, (url, r.text)


def test_redirect_into_a_private_network_is_refused(monkeypatch):
    """A public page answering 302 → http://127.0.0.1/ must not be followed."""
    import httpx

    calls = []

    class FakeStream:
        def __init__(self, url):
            self.url = url
            self.status_code = 302
            self.headers = {"location": "http://127.0.0.1/admin"}

        def __enter__(self):
            calls.append(self.url)
            return self

        def __exit__(self, *a):
            return False

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def stream(self, method, url):
            return FakeStream(url)

    def resolve(host):
        if host != "public.example":
            raise safe_http.UnsafeURL("private")

    monkeypatch.setattr(httpx, "Client", FakeClient)
    monkeypatch.setattr(safe_http, "_resolve_public", resolve)
    with pytest.raises(safe_http.UnsafeURL):
        safe_http.fetch("https://public.example/start")
    assert calls == ["https://public.example/start"]


def test_the_sql_agent_cannot_read_private_notes():
    from app.agents.sql_agent import SQLAgent, _GuardReject
    from app.models import User

    with TestClient(app) as c:
        _, h, j = signup(c)
        c.post("/api/notes", headers=h, json={"title": "secret", "body": "my private thought"})
    with SessionLocal() as db:
        db.info["org_id"] = j["org"]["id"]
        agent = SQLAgent(db, db.get(User, j["user"]["id"]))
        for sql in ("SELECT * FROM notes", "SELECT body FROM notes", "SELECT * FROM quiz_attempts"):
            with pytest.raises(_GuardReject):
                agent._tenant_scope(sql)
