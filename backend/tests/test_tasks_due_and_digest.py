"""Task due dates, due-date reminder emails, and the morning digest."""
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from _feature_helpers import add_member, signup, upload
from app.core.config import settings
from app.core.database import SessionLocal
from app.main import app
from app.models import Task, User, UserSetting
from app.services import digest, emailer


@pytest.fixture
def outbox(monkeypatch):
    sent: list[tuple[str, str, str]] = []
    monkeypatch.setattr(settings, "BREVO_API_KEY", "test")
    monkeypatch.setattr(emailer, "send", lambda to, subject, text, html="": sent.append((to, subject, text)) or True)
    return sent


def test_due_date_round_trip_and_clear():
    with TestClient(app) as c:
        _, h, _ = signup(c)
        due = (date.today() + timedelta(days=3)).isoformat()
        t = c.post("/api/tasks", headers=h, json={"title": "Send board deck", "due_date": due}).json()
        assert t["due_date"] == due
        assert c.patch(f"/api/tasks/{t['id']}", headers=h, json={"status": "doing"}).json()["due_date"] == due
        assert c.patch(f"/api/tasks/{t['id']}", headers=h, json={"due_date": None}).json()["due_date"] is None


def test_cannot_assign_a_task_to_another_workspaces_user():
    with TestClient(app) as c:
        _, h1, _ = signup(c)
        _, _, other = signup(c)
        t = c.post("/api/tasks", headers=h1, json={"title": "Cross-tenant"}).json()
        r = c.patch(f"/api/tasks/{t['id']}", headers=h1, json={"assignee_id": other["user"]["id"]})
        assert r.status_code == 404


def test_reminder_goes_once_to_the_assignee(outbox):
    with TestClient(app) as c:
        _, h, _ = signup(c)
        member, mid, _ = add_member(c, h)
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        t = c.post("/api/tasks", headers=h, json={"title": "Renew SSL certificate", "due_date": tomorrow}).json()
        c.patch(f"/api/tasks/{t['id']}", headers=h, json={"assignee_id": mid})
        far = c.post("/api/tasks", headers=h, json={"title": "Plan offsite",
                                                     "due_date": (date.today() + timedelta(days=20)).isoformat()}).json()
    with SessionLocal() as db:
        digest.send_due_reminders(db)
    mine = [m for m in outbox if m[0] == member]
    assert len(mine) == 1 and "Renew SSL certificate" in mine[0][2]
    assert all("Plan offsite" not in m[2] for m in outbox)
    before = len([m for m in outbox if m[0] == member])
    with SessionLocal() as db:
        digest.send_due_reminders(db)                       # second pass: already reminded
        assert len([m for m in outbox if m[0] == member]) == before
        assert db.get(Task, t["id"]).reminded_at is not None
        assert db.get(Task, far["id"]).reminded_at is None


def test_reminders_respect_the_opt_out(outbox):
    with TestClient(app) as c:
        email, h, j = signup(c)
        c.put("/api/me/preferences", headers=h, json={"reminders_enabled": False})
        c.post("/api/tasks", headers=h, json={"title": "Quiet task", "due_date": date.today().isoformat()})
    with SessionLocal() as db:
        digest.send_due_reminders(db)
    assert all(m[0] != email for m in outbox)


def test_digest_lists_due_tasks_and_new_documents(outbox):
    with TestClient(app) as c:
        email, h, j = signup(c)
        c.post("/api/tasks", headers=h, json={"title": "File GST return", "due_date": date.today().isoformat()})
        upload(c, h, "travel-policy.txt", "# Travel Policy\n\nEconomy class for flights under 6 hours. " * 3)
        preview = c.post("/api/me/digest/preview", headers=h).json()
        assert preview["due"] == 1 and preview["new_documents"] >= 1 and not preview["empty"]
        assert "File GST return" in preview["text"]
    uid = j["user"]["id"]
    later = datetime.now(timezone.utc).replace(hour=23, minute=0)      # past DIGEST_HOUR_UTC
    with SessionLocal() as db:
        digest.run_due(db, now=later)
        first = [m for m in outbox if m[0] == email]
        assert len(first) == 1
        digest.run_due(db, now=later + timedelta(minutes=5))      # same day: not again
        assert len([m for m in outbox if m[0] == email]) == 1
        assert db.get(UserSetting, uid).last_digest_at is not None


def test_digest_opt_out_and_preferences_api(outbox):
    with TestClient(app) as c:
        email, h, _ = signup(c)
        prefs = c.put("/api/me/preferences", headers=h, json={"digest_enabled": False}).json()
        assert prefs["digest_enabled"] is False and prefs["reminders_enabled"] is True
        c.post("/api/tasks", headers=h, json={"title": "Due now", "due_date": date.today().isoformat()})
    with SessionLocal() as db:
        digest.run_due(db, now=datetime.now(timezone.utc).replace(hour=23))
    assert all(m[0] != email for m in outbox if "morning" in m[1].lower())


def test_demo_and_unverified_users_get_no_email(outbox):
    with TestClient(app) as c:
        r = c.post("/api/auth/demo")
        if r.status_code == 200:
            h = {"Authorization": f"Bearer {r.json()['token']['access_token']}"}
            c.post("/api/tasks", headers=h, json={"title": "Demo task", "due_date": date.today().isoformat()})
    with SessionLocal() as db:
        demo_emails = {u.email for u in db.query(User).all() if u.email.startswith("demo")}
        digest.send_due_reminders(db)
    assert not any(m[0] in demo_emails for m in outbox)
