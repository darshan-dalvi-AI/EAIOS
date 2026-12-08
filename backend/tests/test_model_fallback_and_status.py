"""A refused model must not silently downgrade every answer.

Observed in production for months: the configured model id ended in ":free",
the provider stopped serving free variants to this account, and every
completion failed. safe_complete caught each failure and fell back to the
extractive mock, so the app kept working — badly — while /api/health went on
reporting the provider as configured. The key was fine the whole time; a paid
variant of the very same model answered immediately.

So: a chain of fallbacks, a memory of which model works, a status built from
real calls, and error messages that name the refusal correctly.
"""
import httpx
import pytest

from app.core.config import settings
from app.llm import provider as p


def _refusal(code: int) -> httpx.HTTPStatusError:
    req = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
    return httpx.HTTPStatusError("refused", request=req, response=httpx.Response(code, request=req))


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(settings, "OPENAI_BASE_URL", "https://openrouter.ai/api/v1")
    monkeypatch.setattr(settings, "OPENAI_MODEL", "meta-llama/llama-3.3-70b-instruct:free")
    monkeypatch.setattr(settings, "OPENAI_FALLBACK_MODELS",
                        "meta-llama/llama-3.3-70b-instruct, openai/gpt-4o-mini")
    p.OpenAILLM._preferred = None
    yield
    p.OpenAILLM._preferred = None


def _fake(monkeypatch, refused: dict[str, int], calls: list):
    def one(self, model, system, prompt):
        calls.append(model)
        if model in refused:
            raise _refusal(refused[model])
        return f"answer from {model}"
    monkeypatch.setattr(p.OpenAILLM, "complete_one", one)


def test_a_refused_model_falls_through_to_one_that_answers(monkeypatch):
    calls: list = []
    _fake(monkeypatch, {"meta-llama/llama-3.3-70b-instruct:free": 404}, calls)
    llm = p.OpenAILLM()
    assert llm.complete("s", "q") == "answer from meta-llama/llama-3.3-70b-instruct"
    assert llm.last_model == "meta-llama/llama-3.3-70b-instruct"


def test_the_working_model_is_remembered(monkeypatch):
    """No request should pay for the same refusal twice in a row."""
    calls: list = []
    _fake(monkeypatch, {"meta-llama/llama-3.3-70b-instruct:free": 404}, calls)
    p.OpenAILLM().complete("s", "q")
    calls.clear()
    p.OpenAILLM().complete("s", "q")
    assert calls == ["meta-llama/llama-3.3-70b-instruct"]


def test_the_primary_gets_another_chance_later(monkeypatch):
    calls: list = []
    _fake(monkeypatch, {"meta-llama/llama-3.3-70b-instruct:free": 404}, calls)
    p.OpenAILLM().complete("s", "q")
    p.OpenAILLM._preferred_since -= p.OpenAILLM._PRIMARY_RETRY_SECONDS + 1
    assert p.OpenAILLM().chain()[0] == "meta-llama/llama-3.3-70b-instruct:free"


def test_every_model_refused_still_raises_for_the_mock_fallback(monkeypatch):
    calls: list = []
    _fake(monkeypatch, {m: 404 for m in ["meta-llama/llama-3.3-70b-instruct:free",
                                         "meta-llama/llama-3.3-70b-instruct",
                                         "openai/gpt-4o-mini"]}, calls)
    with pytest.raises(httpx.HTTPStatusError):
        p.OpenAILLM().complete("s", "q")
    assert len(calls) == 3


def test_a_rejected_key_does_not_trigger_a_tour_of_every_model(monkeypatch):
    """Every model shares one key; a 401 on the fallback ends the search."""
    calls: list = []
    _fake(monkeypatch, {"meta-llama/llama-3.3-70b-instruct:free": 404,
                        "meta-llama/llama-3.3-70b-instruct": 401,
                        "openai/gpt-4o-mini": 401}, calls)
    with pytest.raises(httpx.HTTPStatusError):
        p.OpenAILLM().complete("s", "q")
    assert "openai/gpt-4o-mini" not in calls


def test_the_arena_never_substitutes_a_different_model(monkeypatch):
    calls: list = []
    _fake(monkeypatch, {"x/broken": 404}, calls)
    monkeypatch.setattr(settings, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "sk-test")
    p.reset_llm()
    try:
        with pytest.raises(httpx.HTTPStatusError):
            p.complete_with("x/broken", "s", "q")
        assert calls == ["x/broken"]
    finally:
        monkeypatch.setattr(settings, "LLM_PROVIDER", "mock")
        p.reset_llm()


@pytest.mark.parametrize("code,kind", [
    (401, "credential_rejected"), (402, "out_of_credits"), (404, "model_unavailable"),
    (400, "model_unavailable"), (429, "rate_limited"), (503, "provider_error"),
])
def test_refusals_are_named_for_what_they_are(code, kind):
    assert p.classify_failure(_refusal(code)) == kind


def test_the_user_facing_message_no_longer_blames_the_key_for_everything():
    from app.core.errors import public_message
    msg, _ = public_message(_refusal(404), "test")
    assert "credential" not in msg.lower() and "model" in msg.lower()
    msg, _ = public_message(_refusal(401), "test")
    assert "credential" in msg.lower()


def test_health_reports_what_answered_not_what_was_configured(monkeypatch):
    monkeypatch.setattr(settings, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "sk-test")
    p.reset_llm()
    try:
        _fake(monkeypatch, {m: 404 for m in ["meta-llama/llama-3.3-70b-instruct:free",
                                             "meta-llama/llama-3.3-70b-instruct",
                                             "openai/gpt-4o-mini"]}, [])
        p.safe_complete("s", "q")
        assert p.llm_status()["state"] == "degraded"
        assert p.llm_status()["last_error"] == "model_unavailable"

        _fake(monkeypatch, {"meta-llama/llama-3.3-70b-instruct:free": 404}, [])
        p.safe_complete("s", "q")
        st = p.llm_status()
        assert st["state"] == "ok"
        assert st["answering_model"] == "meta-llama/llama-3.3-70b-instruct"
        assert st["configured_model"] == "meta-llama/llama-3.3-70b-instruct:free"
    finally:
        monkeypatch.setattr(settings, "LLM_PROVIDER", "mock")
        p.reset_llm()


def test_attribution_header_names_this_deployment_not_the_old_one(monkeypatch):
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://k-os.onrender.com")
    monkeypatch.delenv("PUBLIC_URL", raising=False)
    assert p.public_url() == "https://k-os.onrender.com"


def test_a_free_model_recovers_with_no_configuration_at_all(monkeypatch):
    """The live deployment had no fallback list. It must heal anyway."""
    monkeypatch.setattr(settings, "OPENAI_FALLBACK_MODELS", "")
    calls: list = []
    _fake(monkeypatch, {"meta-llama/llama-3.3-70b-instruct:free": 404}, calls)
    assert p.OpenAILLM().complete("s", "q") == "answer from meta-llama/llama-3.3-70b-instruct"
    assert calls == ["meta-llama/llama-3.3-70b-instruct:free", "meta-llama/llama-3.3-70b-instruct"]


def test_no_fallbacks_are_invented_for_a_non_openrouter_endpoint(monkeypatch):
    """Model ids are provider-specific; guessing one for Groq or vLLM is wrong."""
    monkeypatch.setattr(settings, "OPENAI_BASE_URL", "https://api.groq.com/openai/v1")
    monkeypatch.setattr(settings, "OPENAI_MODEL", "llama-3.3-70b-versatile")
    monkeypatch.setattr(settings, "OPENAI_FALLBACK_MODELS", "")
    assert p.OpenAILLM().chain() == ["llama-3.3-70b-versatile"]
