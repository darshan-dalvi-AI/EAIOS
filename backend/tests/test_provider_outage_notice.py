"""When the AI provider refuses a call, say why - not "add a key".

Found on the live site: the OpenRouter key was rejected (401) and Agent
Studio agents answered "This instance is running the built-in mock engine ...
add a cloud API key in Settings", which points an admin at a missing key
when a key is set and was revoked.
"""
import httpx

from app.llm import provider


class _Refusing:
    name = "openai"
    model = "some/model"

    def __init__(self, status):
        self.status = status

    def complete(self, system, prompt):
        req = httpx.Request("POST", "https://llm.example/v1/chat/completions")
        raise httpx.HTTPStatusError("refused", request=req, response=httpx.Response(self.status, request=req))


def test_a_rejected_key_is_named_as_the_cause(monkeypatch):
    monkeypatch.setattr(provider, "get_llm", lambda: _Refusing(401))
    answer = provider.safe_complete("You are an agent.", "What is our refund policy?")
    assert answer.startswith(provider.PROVIDER_DOWN_PREFIX)
    assert "rejected" in answer and "OPENAI_API_KEY" in answer
    assert provider.NO_MODEL_PREFIX not in answer


def test_other_outages_get_their_own_reason(monkeypatch):
    monkeypatch.setattr(provider, "get_llm", lambda: _Refusing(402))
    assert "credits" in provider.safe_complete("You are an agent.", "Hello?")
    monkeypatch.setattr(provider, "get_llm", lambda: _Refusing(503))
    assert provider.safe_complete("You are an agent.", "Hello?").startswith(provider.PROVIDER_DOWN_PREFIX)


def test_document_answers_still_come_from_the_passages(monkeypatch):
    monkeypatch.setattr(provider, "get_llm", lambda: _Refusing(401))
    prompt = "CONTEXT:\n[1] Handbook: Earned leave is 24 days a year.\n\nQUESTION: How many days of earned leave?"
    answer = provider.safe_complete("You are an agent.", prompt)
    assert not answer.startswith(provider.PROVIDER_DOWN_PREFIX)
