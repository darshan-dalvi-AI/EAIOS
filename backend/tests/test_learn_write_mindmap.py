"""Quizzes and flashcards from documents, the writing clarity check, and
document mind maps — all of which must work with no AI model configured."""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

from _feature_helpers import HANDBOOK, add_member, signup, upload
from app.core.database import SessionLocal, engine, init_db
from app.main import app
from app.models import Feed, Note, Organization, QuizAttempt, User, UserSetting
from app.services import learn, tenancy, writing


def test_quiz_questions_are_answerable_and_well_formed():
    with TestClient(app) as c:
        _, h, _ = signup(c)
        doc = upload(c, h)
        q = c.post("/api/learn/quiz", headers=h, json={"document_id": doc, "count": 5}).json()
        assert q["engine"] == "rules" and len(q["questions"]) >= 3
        for item in q["questions"]:
            opts = item["options"]
            assert len(opts) == 4 and len(set(opts)) == 4
            correct = opts[item["answer_index"]]
            # the right answer is literally what the document says
            assert item["explanation"].replace("_____", correct) in HANDBOOK or correct in item["explanation"]


def test_flashcards_and_progress():
    with TestClient(app) as c:
        _, h, _ = signup(c)
        doc = upload(c, h)
        cards = c.post("/api/learn/flashcards", headers=h, json={"document_id": doc, "count": 6}).json()["cards"]
        assert len(cards) >= 3 and all(card["front"] and card["back"] for card in cards)
        c.post("/api/learn/attempts", headers=h, json={"document_id": doc, "kind": "quiz", "score": 4, "total": 5})
        mine = c.get("/api/learn/attempts", headers=h).json()
        assert mine[0]["score"] == 4 and mine[0]["total"] == 5 and mine[0]["document_title"]


def test_quiz_on_another_workspaces_document_is_404():
    with TestClient(app) as c:
        _, h1, _ = signup(c)
        _, h2, _ = signup(c)
        doc = upload(c, h1)
        assert c.post("/api/learn/quiz", headers=h2, json={"document_id": doc}).status_code == 404


def test_writing_analysis_marks_what_it_finds_in_place():
    text = ("The report was written by the team. We utilize the tool in order to really move faster. "
            "Notwithstanding the aforementioned considerations, the organizational transformation initiative "
            "necessitates comprehensive multidisciplinary collaboration across geographically distributed "
            "departmental stakeholders and executive leadership.")
    r = writing.analyze(text)
    kinds = {i["kind"] for i in r["issues"]}
    assert {"passive", "adverb", "phrase"} <= kinds
    for i in r["issues"]:
        assert text[i["start"]:i["end"]].lower() == i["text"].lower()
    assert any(s["level"] == "very_hard" for s in r["sentence_marks"])
    assert r["words"] > 30 and r["label"] in ("OK", "Hard")
    out = writing.rewrite(text)
    assert out["engine"] == "rules" and "utilize" not in out["text"] and "in order to" not in out["text"]


def test_writing_endpoints():
    with TestClient(app) as c:
        _, h, _ = signup(c)
        a = c.post("/api/writing/analyze", headers=h, json={"text": "Short and clear. Easy to read."}).json()
        assert a["label"] == "Good" and a["sentences"] == 2
        rw = c.post("/api/writing/rewrite", headers=h, json={"text": "We utilize email in order to talk."}).json()
        assert "use" in rw["text"] and rw["analysis"]["words"] > 0


def test_mindmap_follows_the_documents_sections():
    with TestClient(app) as c:
        _, h, _ = signup(c)
        doc = upload(c, h)
        m = c.get(f"/api/documents/{doc}/mindmap", headers=h).json()
        root = m["root"]
        assert root["topic"] and len(root["children"]) >= 2
        assert all(len(b.get("children", [])) >= 1 for b in root["children"])


# ── the new tables must not block removing a person or a workspace ───────
@pytest.fixture
def strict_fk():
    def _on(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()
    event.listen(engine, "connect", _on)
    engine.dispose()
    init_db()
    yield
    event.remove(engine, "connect", _on)
    engine.dispose()


def test_removing_a_member_with_notes_feeds_and_scores(strict_fk, monkeypatch):
    from app.core import safe_http
    from tests.test_webhooks_and_feeds import RSS

    monkeypatch.setattr(safe_http, "fetch", lambda url, accept="*/*": (url, "application/rss+xml", RSS))
    with TestClient(app) as c:
        _, h, _ = signup(c)
        _, mid, hm = add_member(c, h, "manager")
        doc = upload(c, h)
        c.post("/api/notes", headers=hm, json={"title": "mine", "body": "x"})
        c.post("/api/feeds", headers=hm, json={"url": f"https://news.example/{uuid.uuid4().hex}"})
        c.post("/api/learn/attempts", headers=hm, json={"document_id": doc, "score": 1, "total": 2})
        c.put("/api/me/preferences", headers=hm, json={"digest_enabled": False})
        r = c.delete(f"/api/users/{mid}", headers=h)
        assert r.status_code == 200, r.text
    with SessionLocal() as db:
        assert db.get(User, mid) is None
        assert not db.query(Note).filter(Note.owner_id == mid).count()
        assert not db.query(QuizAttempt).filter(QuizAttempt.user_id == mid).count()
        assert db.get(UserSetting, mid) is None
        assert not db.query(Feed).filter(Feed.owner_id == mid).count()


def test_deleting_a_workspace_with_every_new_table(strict_fk, monkeypatch):
    from app.core import safe_http
    from tests.test_webhooks_and_feeds import FLOW, RSS

    monkeypatch.setattr(safe_http, "fetch", lambda url, accept="*/*": (url, "application/rss+xml", RSS))
    with TestClient(app) as c:
        _, h, j = signup(c)
        doc = upload(c, h)
        n = c.post("/api/notes", headers=h, json={"title": "shared", "body": "Shared note body text.", "shared": True})
        assert n.status_code == 201
        c.post("/api/feeds", headers=h, json={"url": f"https://news.example/{uuid.uuid4().hex}"})
        c.post("/api/learn/attempts", headers=h, json={"document_id": doc, "score": 1, "total": 2})
        wf = c.post("/api/workflows", headers=h, json=FLOW).json()["id"]
        c.post(f"/api/workflows/{wf}/hook", headers=h)
        c.put("/api/me/preferences", headers=h, json={"digest_enabled": True})
    with SessionLocal() as db:
        org = db.get(Organization, j["org"]["id"])
        tenancy.delete_org(db, org)
        assert db.get(Organization, j["org"]["id"]) is None
