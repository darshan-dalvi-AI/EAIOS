"""Webhook-triggered automations and RSS/Atom news feeds."""
import pytest
from fastapi.testclient import TestClient

from _feature_helpers import add_member, signup
from app.agents.sql_agent import SQLAgent, _GuardReject
from app.core import safe_http
from app.core.database import SessionLocal
from app.main import app
from app.models import Document, User
from app.services import feeds

FLOW = {"name": "Inbound lead", "trigger": "webhook", "enabled": True,
        "nodes": [{"id": "t", "type": "trigger", "x": 0, "y": 0, "data": {}},
                  {"id": "n", "type": "notify", "x": 200, "y": 0, "data": {"message": "New lead"}}],
        "edges": [{"from": "t", "to": "n"}]}


def _flow(c, h):
    r = c.post("/api/workflows", headers=h, json=FLOW)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_a_hook_starts_its_workflow_and_only_with_the_right_token():
    with TestClient(app) as c:
        _, h, _ = signup(c)
        wf = _flow(c, h)
        made = c.post(f"/api/workflows/{wf}/hook", headers=h).json()
        token = made["url"].rsplit("/", 1)[1]
        assert token.startswith("kh_")
        r = c.post(f"/api/hooks/{token}", json={"text": "Lead: Priya, Acme Corp"})
        assert r.status_code == 202, r.text
        runs = c.get(f"/api/workflows/{wf}/runs", headers=h).json()
        assert runs and runs[0]["trigger"] == "webhook" and "Priya" in runs[0]["input"]
        assert c.get(f"/api/workflows/{wf}/hook", headers=h).json()["call_count"] == 1
        assert c.post("/api/hooks/kh_wrong", json={}).status_code == 404


def test_rotating_kills_the_old_url_and_disabled_flows_refuse():
    with TestClient(app) as c:
        _, h, _ = signup(c)
        wf = _flow(c, h)
        old = c.post(f"/api/workflows/{wf}/hook", headers=h).json()["url"].rsplit("/", 1)[1]
        new = c.post(f"/api/workflows/{wf}/hook", headers=h).json()["url"].rsplit("/", 1)[1]
        assert c.post(f"/api/hooks/{old}", json={}).status_code == 404
        c.put(f"/api/workflows/{wf}", headers=h, json={**FLOW, "enabled": False})
        assert c.post(f"/api/hooks/{new}", json={}).status_code == 409
        c.delete(f"/api/workflows/{wf}/hook", headers=h)
        assert c.post(f"/api/hooks/{new}", json={}).status_code == 404


def test_only_owner_or_admin_manage_hooks_and_the_sql_agent_cant_read_them():
    with TestClient(app) as c:
        _, h, j = signup(c)
        _, _, he = add_member(c, h, "employee")
        wf = _flow(c, h)
        assert c.post(f"/api/workflows/{wf}/hook", headers=he).status_code == 403
        c.post(f"/api/workflows/{wf}/hook", headers=h)
    with SessionLocal() as db:
        db.info["org_id"] = j["org"]["id"]
        agent = SQLAgent(db, db.get(User, j["user"]["id"]))
        with pytest.raises(_GuardReject):
            agent._tenant_scope("SELECT * FROM workflow_hooks")


# ── feeds ────────────────────────────────────────────────────────────────
RSS = b"""<?xml version="1.0"?><rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">
<channel><title>Tax News Daily</title>
<item><title>GST rate on services revised</title><link>https://news.example/gst</link><guid>g1</guid>
<pubDate>Tue, 08 Dec 2026 09:00:00 GMT</pubDate>
<content:encoded><![CDATA[<p>The council revised the <b>GST</b> rate on consulting to 16 percent.</p>]]></content:encoded></item>
<item><title>Filing deadline extended</title><link>https://news.example/deadline</link><guid>g2</guid>
<description>Returns may now be filed until the 20th.</description></item>
</channel></rss>"""

ATOM = b"""<?xml version="1.0" encoding="utf-8"?><feed xmlns="http://www.w3.org/2005/Atom">
<title>Eng Blog</title><entry><title>We moved to Postgres</title><id>tag:a,1</id>
<link rel="alternate" href="https://blog.example/pg"/><updated>2026-12-01T00:00:00Z</updated>
<summary>Why SQLite stopped being enough.</summary></entry></feed>"""


def test_parse_rss_and_atom():
    title, items = feeds.parse(RSS)
    assert title == "Tax News Daily" and len(items) == 2
    assert "16 percent" in items[0]["summary"] and items[1]["summary"].startswith("Returns")
    t2, a = feeds.parse(ATOM)
    assert t2 == "Eng Blog" and a[0]["link"] == "https://blog.example/pg" and a[0]["guid"] == "tag:a,1"


def test_entity_bombs_and_non_feeds_are_refused():
    bomb = b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">]><rss><channel></channel></rss>'
    with pytest.raises(feeds.FeedError):
        feeds.parse(bomb)
    with pytest.raises(feeds.FeedError):
        feeds.parse(b"<html><body>not a feed</body></html>")


def test_following_a_feed_ingests_items_once(monkeypatch):
    monkeypatch.setattr(safe_http, "fetch", lambda url, accept="*/*": ("https://news.example/rss", "application/rss+xml", RSS))
    with TestClient(app) as c:
        _, h, j = signup(c)
        f = c.post("/api/feeds", headers=h, json={"url": "https://news.example/rss"}).json()
        assert f["title"] == "Tax News Daily"
        listed = c.get("/api/feeds", headers=h).json()
        assert listed[0]["item_count"] == 2
        c.post(f"/api/feeds/{f['id']}/sync", headers=h)            # nothing new
        assert c.get("/api/feeds", headers=h).json()[0]["item_count"] == 2
        assert c.post("/api/feeds", headers=h, json={"url": "https://news.example/rss"}).status_code == 409
    with SessionLocal() as db:
        db.info["org_id"] = j["org"]["id"]
        titles = [d.title for d in db.query(Document).filter(Document.tags.like("%rss%"))]
        assert sorted(titles) == ["News — Filing deadline extended", "News — GST rate on services revised"]


def test_a_feed_url_on_a_private_network_is_refused():
    with TestClient(app) as c:
        _, h, _ = signup(c)
        assert c.post("/api/feeds", headers=h, json={"url": "http://127.0.0.1:8000/rss"}).status_code == 400
