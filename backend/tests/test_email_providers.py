"""Email has to work on the host this actually runs on.

Render's free plan blocks outbound SMTP, so the only providers that can deliver
from production are HTTPS APIs. Brevo was added because it needs no domain —
a single verified sender (a Gmail address) is enough — which is the realistic
setup for a deployment without one.
"""
import httpx
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.services import emailer


def _clear(monkeypatch):
    for k in ("RESEND_API_KEY", "BREVO_API_KEY", "SMTP_HOST", "MAIL_FROM"):
        monkeypatch.setattr(settings, k, "")


def test_provider_name_reports_which_is_configured(monkeypatch):
    _clear(monkeypatch)
    assert emailer.provider_name() == "none"
    monkeypatch.setattr(settings, "BREVO_API_KEY", "k")
    assert emailer.provider_name() == "brevo"
    monkeypatch.setattr(settings, "RESEND_API_KEY", "k")
    assert emailer.provider_name() == "resend"


def test_brevo_request_shape(monkeypatch):
    _clear(monkeypatch)
    monkeypatch.setattr(settings, "BREVO_API_KEY", "xkeysib-test")
    monkeypatch.setattr(settings, "MAIL_FROM", "K-OS <owner@gmail.com>")
    seen = {}

    def fake_post(url, headers=None, json=None, **kw):
        seen.update(url=url, headers=headers, json=json)
        return httpx.Response(201, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", fake_post)
    assert emailer.send_password_reset_code("user@example.com", "123456") is True
    assert seen["url"] == "https://api.brevo.com/v3/smtp/email"
    assert seen["headers"]["api-key"] == "xkeysib-test"
    assert seen["json"]["sender"] == {"name": "K-OS", "email": "owner@gmail.com"}
    assert seen["json"]["to"] == [{"email": "user@example.com"}]
    assert "123456" in seen["json"]["subject"]


def test_a_rejected_sender_is_explained_not_swallowed(monkeypatch):
    _clear(monkeypatch)
    monkeypatch.setattr(settings, "BREVO_API_KEY", "bad")
    monkeypatch.setattr(settings, "MAIL_FROM", "me@gmail.com")

    def fake_post(url, **kw):
        req = httpx.Request("POST", url)
        resp = httpx.Response(401, request=req, text='{"message":"Key not found"}')
        raise httpx.HTTPStatusError("401", request=req, response=resp)

    monkeypatch.setattr(httpx, "post", fake_post)
    assert emailer.send("x@example.com", "s", "t") is False
    assert "rejected the API key" in emailer.last_error()


def test_health_names_the_email_provider_never_the_key(monkeypatch):
    _clear(monkeypatch)
    monkeypatch.setattr(settings, "BREVO_API_KEY", "xkeysib-secret-value")
    with TestClient(app) as c:
        body = c.get("/api/health").json()
    assert body["email"] == "brevo"
    assert "xkeysib" not in str(body)
    assert "commit" in body


def test_test_email_is_platform_owner_only(monkeypatch):
    with TestClient(app) as c:
        r = c.post("/api/auth/signup", json={"company_name": "Mail Co", "full_name": "Owner",
                                             "email": "mailco-admin@example.com", "password": "Initial-pass-123"})
        h = {"Authorization": f"Bearer {r.json()['token']['access_token']}"}
        assert c.post("/api/admin/email/test", headers=h).status_code == 403
        monkeypatch.setattr(settings, "PLATFORM_OWNER_EMAILS", "mailco-admin@example.com")
        _clear(monkeypatch)
        r = c.post("/api/admin/email/test", headers=h)
        assert r.status_code == 200 and r.json()["ok"] is False and r.json()["provider"] == "none"
