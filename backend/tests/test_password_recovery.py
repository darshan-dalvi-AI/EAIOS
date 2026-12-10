"""Nobody should be locked out for good, and nobody should get in sideways.

Before this there was no way back from a forgotten password at all, and no way
to change one. These tests cover the three new doors — emailed code,
admin-issued code, change-password — and the ways each could be abused.
"""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.services import emailer

PW = "Initial-pass-123"


def _signup(c, email=None):
    email = email or f"owner-{uuid.uuid4().hex[:8]}@example.com"
    r = c.post("/api/auth/signup", json={"company_name": f"Co {uuid.uuid4().hex[:6]}",
                                         "full_name": "Owner", "email": email, "password": PW})
    assert r.status_code == 201, r.text
    return email, {"Authorization": f"Bearer {r.json()['token']['access_token']}"}


def _add_member(c, h, role="employee"):
    email = f"m-{uuid.uuid4().hex[:8]}@example.com"
    r = c.post("/api/users", headers=h, json={"email": email, "full_name": "Member",
                                             "password": PW, "role": role})
    assert r.status_code == 201, r.text
    return email, r.json()["id"]


@pytest.fixture
def mailbox(monkeypatch):
    """Pretend a provider is configured and capture what would be sent."""
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(settings, "BREVO_API_KEY", "test-key")
    monkeypatch.setattr(emailer, "send_password_reset_code", lambda to, code: sent.append((to, code)) or True)
    return sent


# ── emailed code ────────────────────────────────────────────────────────────
def test_forgot_then_reset_by_email(mailbox):
    with TestClient(app) as c:
        email, _ = _signup(c)
        r = c.post("/api/auth/password/forgot", json={"email": email})
        assert r.status_code == 200
        assert mailbox and mailbox[-1][0] == email
        code = mailbox[-1][1]

        r = c.post("/api/auth/password/reset", json={"email": email, "code": code, "new_password": "Brand-new-pass-1"})
        assert r.status_code == 200, r.text
        assert r.json()["token"]["access_token"]
        # old password is dead, new one works
        assert c.post("/api/auth/login", json={"email": email, "password": PW}).status_code == 401
        assert c.post("/api/auth/login", json={"email": email, "password": "Brand-new-pass-1"}).status_code == 200


def test_forgot_does_not_reveal_who_has_an_account(mailbox):
    with TestClient(app) as c:
        email, _ = _signup(c)
        known = c.post("/api/auth/password/forgot", json={"email": email}).json()
        unknown = c.post("/api/auth/password/forgot", json={"email": "nobody-here@example.com"}).json()
        assert known == unknown


def test_code_is_single_use_and_bound_to_the_address(mailbox):
    with TestClient(app) as c:
        a, _ = _signup(c)
        b, _ = _signup(c)
        c.post("/api/auth/password/forgot", json={"email": a})
        code = mailbox[-1][1]
        # someone else's address can't redeem it
        assert c.post("/api/auth/password/reset",
                      json={"email": b, "code": code, "new_password": "Hijack-pass-123"}).status_code == 400
        assert c.post("/api/auth/password/reset",
                      json={"email": a, "code": code, "new_password": "Brand-new-pass-1"}).status_code == 200
        # and it can't be used twice
        assert c.post("/api/auth/password/reset",
                      json={"email": a, "code": code, "new_password": "Second-pass-123"}).status_code == 400


def test_wrong_guesses_burn_the_code(mailbox):
    with TestClient(app) as c:
        email, _ = _signup(c)
        c.post("/api/auth/password/forgot", json={"email": email})
        code = mailbox[-1][1]
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(6):
            c.post("/api/auth/password/reset", json={"email": email, "code": wrong, "new_password": "Whatever-123"})
        r = c.post("/api/auth/password/reset", json={"email": email, "code": code, "new_password": "Whatever-123"})
        assert r.status_code == 400


def test_reset_signs_out_every_existing_session(mailbox):
    with TestClient(app) as c:
        email, h = _signup(c)
        assert c.get("/api/auth/me", headers=h).status_code == 200
        c.post("/api/auth/password/forgot", json={"email": email})
        c.post("/api/auth/password/reset", json={"email": email, "code": mailbox[-1][1], "new_password": "Brand-new-pass-1"})
        assert c.get("/api/auth/me", headers=h).status_code == 401


def test_without_email_the_screen_is_told_to_ask_an_admin(monkeypatch):
    for k in ("RESEND_API_KEY", "BREVO_API_KEY", "SMTP_HOST"):
        monkeypatch.setattr(settings, k, "")
    with TestClient(app) as c:
        assert c.get("/api/auth/config").json()["password_reset"] == "admin"
        r = c.post("/api/auth/password/forgot", json={"email": "anyone@example.com"})
        assert r.status_code == 200 and "admin" in r.json()["detail"]


# ── admin-issued code ───────────────────────────────────────────────────────
def test_admin_issues_a_code_and_the_member_uses_it():
    with TestClient(app) as c:
        _, h = _signup(c)
        member, mid = _add_member(c, h)
        r = c.post(f"/api/users/{mid}/reset-code", headers=h)
        assert r.status_code == 200, r.text
        code = r.json()["code"]
        assert len(code.replace("-", "")) == 10
        r = c.post("/api/auth/password/reset", json={"email": member, "code": code.lower(), "new_password": "Member-new-pass-1"})
        assert r.status_code == 200, r.text
        assert c.post("/api/auth/login", json={"email": member, "password": "Member-new-pass-1"}).status_code == 200


def test_admin_cannot_reset_someone_in_another_workspace():
    with TestClient(app) as c:
        _, h1 = _signup(c)
        _, h2 = _signup(c)
        _, other_member = _add_member(c, h2)
        assert c.post(f"/api/users/{other_member}/reset-code", headers=h1).status_code == 404


def test_members_cannot_issue_codes_and_hr_cannot_reset_admins():
    with TestClient(app) as c:
        _, h = _signup(c)
        emp, _ = _add_member(c, h, "employee")
        hr, _ = _add_member(c, h, "hr")
        _, admin2 = _add_member(c, h, "admin")
        _, victim = _add_member(c, h, "employee")
        he = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"email": emp, "password": PW}).json()["token"]["access_token"]}
        hh = {"Authorization": "Bearer " + c.post("/api/auth/login", json={"email": hr, "password": PW}).json()["token"]["access_token"]}
        assert c.post(f"/api/users/{victim}/reset-code", headers=he).status_code == 403
        assert c.post(f"/api/users/{admin2}/reset-code", headers=hh).status_code == 403
        assert c.post(f"/api/users/{victim}/reset-code", headers=hh).status_code == 200


def test_workspace_admin_cannot_take_over_a_platform_owner(monkeypatch):
    with TestClient(app) as c:
        _, h = _signup(c)
        owner_email, owner_id = _add_member(c, h, "admin")
        monkeypatch.setattr(settings, "PLATFORM_OWNER_EMAILS", owner_email)
        assert c.post(f"/api/users/{owner_id}/reset-code", headers=h).status_code == 403


# ── change password ─────────────────────────────────────────────────────────
def test_change_password_needs_the_current_one_and_ends_other_sessions():
    with TestClient(app) as c:
        email, h = _signup(c)
        assert c.post("/api/me/password", headers=h,
                      json={"current_password": "wrong", "new_password": "Another-pass-1"}).status_code == 400
        r = c.post("/api/me/password", headers=h, json={"current_password": PW, "new_password": "Another-pass-1"})
        assert r.status_code == 200
        fresh = {"Authorization": f"Bearer {r.json()['token']['access_token']}"}
        assert c.get("/api/auth/me", headers=h).status_code == 401       # old session ended
        assert c.get("/api/auth/me", headers=fresh).status_code == 200   # this one continues
        assert c.post("/api/auth/login", json={"email": email, "password": "Another-pass-1"}).status_code == 200
