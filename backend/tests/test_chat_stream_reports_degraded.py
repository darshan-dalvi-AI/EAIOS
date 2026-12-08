"""The Chat app streams, and the stream must say when no model wrote the answer.

The non-streaming /chat route carried a `degraded` flag. The streaming route —
the one the interface actually uses — neither reset nor reported it. So when
the configured model was refused for months, every user read extractive
fallback text presented exactly as if a model had written it.
"""
import json

import httpx
from fastapi.testclient import TestClient

from app.core.config import settings
from app.llm import provider as p
from app.main import app


def _login(c):
    r = c.post("/api/auth/login", json={"email": "admin@eaios.dev", "password": "admin12345"})
    return {"Authorization": f"Bearer {r.json()['token']['access_token']}"}


def _with_a_document(c, h) -> None:
    """Without one the agent answers "the knowledge base is empty" and never
    calls a model at all — which is correct, and proves nothing here."""
    text = b"HR Leave Policy. Employees receive 24 days of paid annual leave each year."
    r = c.post("/api/documents/upload", headers=h, files={"file": ("leave-policy.txt", text, "text/plain")})
    assert r.status_code == 201


def _meta(c, h) -> dict:
    _with_a_document(c, h)
    r = c.post("/api/chat/stream", headers=h, json={"message": "How many annual leave days do we get?"})
    assert r.status_code == 200
    for line in r.text.splitlines():
        if line.startswith("data: "):
            event = json.loads(line[6:])
            if event.get("type") == "meta":
                return event
    raise AssertionError("no meta event in the stream")


def _use_openai(monkeypatch, behaviour):
    monkeypatch.setattr(settings, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(p.OpenAILLM, "complete", behaviour)
    p.reset_llm()


def test_stream_says_degraded_when_the_model_refuses(monkeypatch):
    def refuse(self, system, prompt):
        req = httpx.Request("POST", "https://x/v1/chat/completions")
        raise httpx.HTTPStatusError("no", request=req, response=httpx.Response(404, request=req))
    _use_openai(monkeypatch, refuse)
    try:
        with TestClient(app) as c:
            assert _meta(c, _login(c))["degraded"] is True
    finally:
        monkeypatch.setattr(settings, "LLM_PROVIDER", "mock")
        p.reset_llm()


def test_stream_says_not_degraded_when_the_model_answers(monkeypatch):
    def answer(self, system, prompt):
        self.last_model = "fake/model"
        return "24 days, per the HR Leave Policy."
    _use_openai(monkeypatch, answer)
    try:
        with TestClient(app) as c:
            assert _meta(c, _login(c))["degraded"] is False
    finally:
        monkeypatch.setattr(settings, "LLM_PROVIDER", "mock")
        p.reset_llm()


def test_stream_says_degraded_when_no_model_is_configured():
    with TestClient(app) as c:
        assert _meta(c, _login(c))["degraded"] is True
