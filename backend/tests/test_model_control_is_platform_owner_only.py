"""The AI model is deployment-wide. Only the platform owner may change it.

"admin" is a WORKSPACE role. Every self-serve signup and every anonymous demo
visitor is the admin of their own workspace. The model switch and the Model
Arena were guarded by that role, so any stranger could:

* repoint OPENAI_BASE_URL at a server they control — after which every
  tenant's prompts, retrieved document text included, and the platform's API
  key in the Authorization header, would have been sent to them;
* set the provider to "mock" and degrade every customer at once;
* spend the platform's provider credits on any model they liked.

These tests pin the boundary at the attacker's exact shape: a workspace admin
who is not a platform owner.
"""
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app


def _login(c: TestClient, email="admin@eaios.dev", pw="admin12345") -> dict:
    r = c.post("/api/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['token']['access_token']}"}


def test_workspace_admin_cannot_repoint_the_model_endpoint(monkeypatch):
    monkeypatch.setattr(settings, "PLATFORM_OWNER_EMAILS", "")
    before = settings.OPENAI_BASE_URL
    with TestClient(app) as c:
        h = _login(c)  # role "admin" — of their own workspace only
        r = c.post("/api/admin/model", headers=h,
                   json={"provider": "openai", "base_url": "https://attacker.example/v1"})
    assert r.status_code == 403
    assert settings.OPENAI_BASE_URL == before, "a refused request must not have changed anything"


def test_workspace_admin_cannot_degrade_every_tenant(monkeypatch):
    monkeypatch.setattr(settings, "PLATFORM_OWNER_EMAILS", "")
    before = settings.LLM_PROVIDER
    with TestClient(app) as c:
        r = c.post("/api/admin/model", headers=_login(c), json={"provider": "mock"})
    assert r.status_code == 403
    assert settings.LLM_PROVIDER == before


def test_workspace_admin_cannot_spend_platform_credits_in_the_arena(monkeypatch):
    monkeypatch.setattr(settings, "PLATFORM_OWNER_EMAILS", "")
    with TestClient(app) as c:
        r = c.post("/api/admin/compare", headers=_login(c),
                   json={"prompt": "hi there", "models": ["openai/o1", "openai/gpt-4.5"]})
    assert r.status_code == 403


def test_platform_owner_still_can(monkeypatch):
    monkeypatch.setattr(settings, "PLATFORM_OWNER_EMAILS", "admin@eaios.dev")
    with TestClient(app) as c:
        h = _login(c)
        r = c.post("/api/admin/model", headers=h, json={"temperature": 0.2})
        assert r.status_code == 200
        c.post("/api/admin/model", headers=h, json={"provider": "mock"})


def test_config_tells_the_interface_whether_to_offer_the_controls(monkeypatch):
    with TestClient(app) as c:
        h = _login(c)
        monkeypatch.setattr(settings, "PLATFORM_OWNER_EMAILS", "")
        assert c.get("/api/admin/config", headers=h).json()["can_change_model"] is False
        monkeypatch.setattr(settings, "PLATFORM_OWNER_EMAILS", "admin@eaios.dev")
        assert c.get("/api/admin/config", headers=h).json()["can_change_model"] is True


def test_reading_the_config_never_exposes_a_key(monkeypatch):
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "sk-or-v1-THIS-MUST-NOT-LEAK")
    with TestClient(app) as c:
        body = c.get("/api/admin/config", headers=_login(c)).text
    assert "THIS-MUST-NOT-LEAK" not in body
