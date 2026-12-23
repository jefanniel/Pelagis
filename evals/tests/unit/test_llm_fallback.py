"""The OpenAI-compatible gateway (DeepSeek) as the default model, and the one-call Gemini fallback.

No network: the providers are scripted, and building a client sends nothing.
"""

from datetime import datetime, timezone
from types import SimpleNamespace

import httpx
import openai
import pytest
from langchain_core.messages import AIMessage

from apps.main_api.agent.drafting import draft_mandate
from apps.main_api.agent.llm import AgentLLMUnavailable, make_agent_llm, make_card_llm, resolve_config
from apps.main_api.agent.runner import run_event
from apps.main_api.config import MainSettings
from apps.main_api.services.card_llm import card_llm
from apps.main_api.services.llm_fallback import SERVED_KEY, FallbackChat, fallback_reason
from evals.tests.unit.test_agent_runner import SETTINGS, ScriptedLLM, _event, call, reply, repo  # noqa: F401

pytestmark = pytest.mark.unit

DEEPSEEK = {"provider": "openai_compatible", "model": "deepseek-v4.1-flash-1214"}
GEMINI = {"provider": "gemini", "model": "gemini-3.5-flash-lite"}
_REQUEST = httpx.Request("POST", "https://llm.invalid/v1/chat/completions")


def _status(code: int):
    cls = {429: openai.RateLimitError, 400: openai.BadRequestError}.get(code, openai.InternalServerError)
    return cls(f"status {code}", response=httpx.Response(code, request=_REQUEST), body=None)


TIMEOUT = openai.APITimeoutError(request=_REQUEST)


def _chat(primary, fallback):
    return FallbackChat(primary, fallback, DEEPSEEK, GEMINI)


# --- the wrapper ------------------------------------------------------------------

@pytest.mark.parametrize("error,reason", [(TIMEOUT, "timeout"), (_status(500), "server_error"),
                                          (_status(503), "server_error"), (_status(429), "rate_limited")])
def test_a_deepseek_failure_is_served_by_gemini_once(error, reason):
    deepseek, gemini = ScriptedLLM([error]), ScriptedLLM([AIMessage("dari gemini")])
    answer = _chat(deepseek, gemini).invoke(["halo"])
    assert answer.content == "dari gemini"
    served = answer.response_metadata[SERVED_KEY]
    assert (served["provider"], served["model"]) == ("gemini", "gemini-3.5-flash-lite")
    assert served["fallback_from"]["provider"] == "openai_compatible" and served["fallback_from"]["reason"] == reason
    assert len(deepseek.seen) == 1 and len(gemini.seen) == 1


def test_a_call_deepseek_answers_never_reaches_gemini():
    gemini = ScriptedLLM([])
    answer = _chat(ScriptedLLM([AIMessage("ok")]), gemini).invoke(["halo"])
    assert answer.response_metadata[SERVED_KEY] == DEEPSEEK and gemini.seen == []


@pytest.mark.parametrize("error", [_status(400), ValueError("bad tool schema"),
                                   openai.APIConnectionError(request=_REQUEST)])
def test_other_failures_are_not_handed_over(error):
    gemini = ScriptedLLM([])
    with pytest.raises(type(error)):
        _chat(ScriptedLLM([error]), gemini).invoke(["halo"])
    assert gemini.seen == []
    assert fallback_reason(error) is None


def test_when_gemini_fails_too_the_call_fails_with_both_attempts():
    with pytest.raises(openai.RateLimitError) as caught:
        _chat(ScriptedLLM([TIMEOUT]), ScriptedLLM([_status(429)])).invoke(["halo"])
    attempts = caught.value.pelagis_attempts
    assert [a["provider"] for a in attempts] == ["openai_compatible", "gemini"]


def test_binding_tools_binds_both_providers():
    deepseek, gemini = ScriptedLLM([TIMEOUT]), ScriptedLLM([AIMessage("", tool_calls=[call("finish_turn")])])
    bound = _chat(deepseek, gemini).bind_tools([{"name": "finish_turn"}])
    bound.invoke(["halo"])
    assert deepseek.bound == gemini.bound == [{"name": "finish_turn"}]


# --- an agent turn ------------------------------------------------------------------

def _factory(llm):
    def build(run_id):
        return llm, {"provider": "openai_compatible", "model": DEEPSEEK["model"], "transport": "chat_completions"}
    return build


FINISH = call("finish_turn", {"action": "wait", "message_to_user": "Belum ada lot yang cocok.",
                              "wait_reason": "Semua lot di atas batas harga."})


def test_in_a_turn_gemini_serves_the_failed_call_and_the_step_says_so(repo):  # noqa: F811
    deepseek = ScriptedLLM([reply(call("search_lots")), TIMEOUT])
    gemini = ScriptedLLM([reply(FINISH)])
    outcome = run_event(repo, SETTINGS, _event(repo), _factory(_chat(deepseek, gemini)),
                        now=lambda: datetime(2026, 12, 19, 5, 0, tzinfo=timezone.utc))
    assert (outcome.status, outcome.terminal_action) == ("completed", "wait")
    models = [s for s in repo.steps([outcome.run_id])[outcome.run_id] if s.kind == "model_call"]
    assert [m.result["served_by"]["provider"] for m in models] == ["openai_compatible", "gemini"]
    assert models[1].result["served_by"]["fallback_from"]["reason"] == "timeout"
    # Gemini read the whole turn so far, including DeepSeek's tool call.
    assert any(getattr(m, "tool_calls", None) for m in gemini.seen[0])


def test_a_fallback_call_is_one_step_and_the_run_counts_like_any_other(repo):  # noqa: F811
    plain = run_event(repo, SETTINGS, _event(repo), _factory(_chat(ScriptedLLM([reply(FINISH)]), ScriptedLLM([]))),
                      now=lambda: datetime(2026, 12, 19, 5, 0, tzinfo=timezone.utc))
    after_plain = repo.count_counted_runs("m1")
    served = run_event(repo, SETTINGS, _event(repo),
                       _factory(_chat(ScriptedLLM([_status(503)]), ScriptedLLM([reply(FINISH)]))),
                       now=lambda: datetime(2026, 12, 19, 5, 1, tzinfo=timezone.utc))
    assert repo.count_counted_runs("m1") - after_plain == after_plain == 1
    steps = {run: [s.kind for s in repo.steps([run])[run]] for run in (plain.run_id, served.run_id)}
    assert steps[plain.run_id] == steps[served.run_id] == ["model_call", "tool_call"]


def test_when_both_providers_fail_the_run_fails_without_using_a_turn(repo):  # noqa: F811
    outcome = run_event(repo, SETTINGS, _event(repo),
                        _factory(_chat(ScriptedLLM([TIMEOUT]), ScriptedLLM([_status(500)]))),
                        now=lambda: datetime(2026, 12, 19, 5, 0, tzinfo=timezone.utc))
    assert (outcome.status, outcome.failure_kind) == ("failed", "provider")
    assert repo.count_counted_runs("m1") == 0
    [step] = repo.steps([outcome.run_id])[outcome.run_id]
    assert [a["provider"] for a in step.result["attempts"]] == ["openai_compatible", "gemini"]


def test_a_mandate_draft_is_served_by_gemini_when_deepseek_is_down():
    draft = {"species_id": "species_nila", "target_kg": 10, "max_price_per_kg": 40000,
             "budget_total": 400000, "deadline": "2026-12-25T12:00:00+07:00", "allow_substitutes": False}
    gemini = ScriptedLLM([AIMessage("", tool_calls=[{"name": "submit_mandate_draft", "args": draft, "id": "d"}])])
    species = [SimpleNamespace(id="species_nila", common_name_id="Nila", normalized_label="nila")]
    out = draft_mandate(_chat(ScriptedLLM([TIMEOUT]), gemini), "nila 10 kg", species,
                        datetime(2026, 12, 23, 1, 0, tzinfo=timezone.utc))
    assert out["fields"]["species_id"] == "species_nila"


# --- configuration ------------------------------------------------------------------

@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # the developer's .env must not leak in
    for name in ("OPENCODE_GO_API_KEY", "GEMINI_API_KEY", "PELAGIS_AGENT_PROVIDER", "PELAGIS_AGENT_MODEL",
                 "PELAGIS_AGENT_TRANSPORT", "PELAGIS_LLM_API_KEY", "PELAGIS_LLM_BASE_URL",
                 "PELAGIS_LLM_MODEL", "PELAGIS_CARD_PROVIDER", "PELAGIS_LLM_FALLBACK", "PELAGIS_GEMINI_MODEL",
                 "PELAGIS_CARD_GEMINI_MODEL", "PELAGIS_LLM_MAX_CONCURRENCY",
                 "PELAGIS_LLM_MAX_COMPLETION_TOKENS"):
        monkeypatch.delenv(name, raising=False)

    def settings(**values) -> MainSettings:
        for name, value in values.items():
            monkeypatch.setenv(name, value)
        return MainSettings(database_url="postgresql://unused")

    return settings


GATEWAY = {"PELAGIS_LLM_API_KEY": "a", "PELAGIS_LLM_BASE_URL": "https://gateway.invalid/v1",
           "PELAGIS_LLM_MODEL": "deepseek-v4.1-flash-1214"}


def test_the_openai_compatible_gateway_is_the_default_and_set_only_by_env(env):
    settings = env(**GATEWAY)
    config = resolve_config(settings)
    assert (config.provider, config.model, config.transport) == ("openai_compatible", "deepseek-v4.1-flash-1214",
                                                                 "chat_completions")
    assert config.max_completion_tokens == 8192
    llm = make_agent_llm(settings)
    assert llm.model_name == "deepseek-v4.1-flash-1214" and llm.openai_api_base == "https://gateway.invalid/v1"
    assert llm.use_responses_api is False
    assert llm.openai_api_key.get_secret_value() == "a"
    assert llm._default_params["max_completion_tokens"] == 8192


def test_gateway_max_completion_tokens_override_and_blank(env):
    custom = env(PELAGIS_LLM_MAX_COMPLETION_TOKENS="16384", PELAGIS_CARD_PROVIDER="openai_compatible", **GATEWAY)
    assert resolve_config(custom).max_completion_tokens == 16384
    assert make_agent_llm(custom)._default_params["max_completion_tokens"] == 16384
    assert make_card_llm(custom, "s")._default_params["max_completion_tokens"] == 16384
    blank = env(PELAGIS_LLM_MAX_COMPLETION_TOKENS="", **GATEWAY)
    assert resolve_config(blank).max_completion_tokens is None
    assert "max_completion_tokens" not in make_agent_llm(blank)._default_params


def test_the_gateway_has_no_built_in_endpoint_or_model(env):
    settings = env()
    assert settings.llm_base_url == "" and not settings.llm_model
    assert (settings.agent_provider, settings.card_provider) == ("openai_compatible", "gemini")


def test_with_a_gemini_key_deepseek_gets_the_fallback(env):
    llm = make_agent_llm(env(GEMINI_API_KEY="g", **GATEWAY))
    assert isinstance(llm, FallbackChat) and llm.fallback_info == GEMINI
    assert llm.fallback.max_retries == 0  # one Gemini call, not three


@pytest.mark.parametrize("values,message", [
    ({**GATEWAY, "PELAGIS_LLM_API_KEY": ""}, "PELAGIS_LLM_API_KEY is not set"),
    ({**GATEWAY, "PELAGIS_LLM_BASE_URL": ""}, "PELAGIS_LLM_BASE_URL"),
    ({**GATEWAY, "PELAGIS_LLM_MODEL": ""}, "PELAGIS_LLM_MODEL"),
])
def test_the_gateway_fails_closed(env, values, message):
    with pytest.raises(AgentLLMUnavailable, match=message):
        make_agent_llm(env(**values))


def test_cards_run_on_the_gateway_without_the_opencode_key(env):
    settings = env(GEMINI_API_KEY="g", PELAGIS_CARD_PROVIDER="openai_compatible", **GATEWAY)
    llm = card_llm(SimpleNamespace(llm=None), settings, "pelagis-card-1")
    assert isinstance(llm, FallbackChat) and llm.model_name == "deepseek-v4.1-flash-1214"
    # Cards send plain text, so Gemini's OpenAI-compatible endpoint serves them.
    assert llm.fallback.openai_api_base.startswith("https://generativelanguage.googleapis.com")
    assert card_llm(SimpleNamespace(llm=None), env(PELAGIS_LLM_API_KEY="", PELAGIS_CARD_PROVIDER="openai_compatible"), None) is None


def test_opencode_go_stays_selectable_for_cards(env):
    llm = make_card_llm(env(PELAGIS_CARD_PROVIDER="opencode_go", OPENCODE_GO_API_KEY="k"), "s")
    assert llm.model_name == "gpt-6-luna" and llm.default_headers["x-opencode-session"] == "s"
