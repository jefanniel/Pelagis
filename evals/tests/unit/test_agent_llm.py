"""Agent model adapter: provider chosen by env only. No network: building a
ChatOpenAI sends nothing."""

import pytest
from langchain_core.messages import AIMessage

from apps.main_api.agent.llm import AgentLLMUnavailable, make_agent_llm, resolve_config
from apps.main_api.config import MainSettings
from scripts.agent_smoke_test import exercise

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch, tmp_path):
    # Only what each test sets; the developer's .env must not leak in.
    monkeypatch.chdir(tmp_path)
    for name in ("OPENCODE_GO_API_KEY", "GEMINI_API_KEY", "PELAGIS_AGENT_PROVIDER", "PELAGIS_AGENT_MODEL",
                 "PELAGIS_AGENT_TRANSPORT", "PELAGIS_AGENT_REASONING_EFFORT", "PELAGIS_GEMINI_MODEL",
                 "PELAGIS_OPENCODE_GO_MODEL", "PELAGIS_OPENCODE_GO_REASONING_EFFORT", "PELAGIS_LLM_API_KEY",
                 "PELAGIS_LLM_BASE_URL", "PELAGIS_LLM_MODEL", "PELAGIS_CARD_PROVIDER", "PELAGIS_LLM_FALLBACK",
                 "PELAGIS_LLM_MAX_COMPLETION_TOKENS"):
        monkeypatch.delenv(name, raising=False)


def _settings(monkeypatch, **env) -> MainSettings:
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return MainSettings(database_url="postgresql://unused")


def test_opencode_go_runs_on_the_responses_api(monkeypatch):
    settings = _settings(monkeypatch, PELAGIS_AGENT_PROVIDER="opencode_go", OPENCODE_GO_API_KEY="k")
    llm = make_agent_llm(settings, session_id="s1")
    assert settings.agent_provider == "opencode_go"
    assert llm.model_name == settings.opencode_go_model and llm.use_responses_api is True
    assert llm.reasoning == {"effort": "low"} and llm.default_headers["x-opencode-session"] == "s1"
    assert "opencode.ai" in llm.openai_api_base


def test_gemini_needs_only_env_and_uses_googles_sdk_by_default(monkeypatch):
    from langchain_google_genai import ChatGoogleGenerativeAI

    settings = _settings(monkeypatch, PELAGIS_AGENT_PROVIDER="gemini", GEMINI_API_KEY="g",
                         PELAGIS_AGENT_MODEL="gemini-test-flash", PELAGIS_AGENT_REASONING_EFFORT="low")
    llm = make_agent_llm(settings)
    assert isinstance(llm, ChatGoogleGenerativeAI)
    assert llm.model.removeprefix("models/") == "gemini-test-flash" and llm.reasoning_effort == "low"
    assert llm.google_api_key.get_secret_value() == "g" and llm.max_retries == 2


def test_gemini_openai_compatible_path_stays_selectable(monkeypatch):
    settings = _settings(monkeypatch, PELAGIS_AGENT_PROVIDER="gemini", GEMINI_API_KEY="g",
                         PELAGIS_AGENT_MODEL="gemini-test-flash", PELAGIS_AGENT_REASONING_EFFORT="low",
                         PELAGIS_AGENT_TRANSPORT="chat_completions")
    llm = make_agent_llm(settings)
    assert llm.model_name == "gemini-test-flash" and llm.use_responses_api is False
    assert llm.openai_api_base == "https://generativelanguage.googleapis.com/v1beta/openai/"
    assert llm.reasoning_effort == "low" and "x-opencode-session" not in llm.default_headers
    assert llm.openai_api_key.get_secret_value() == "g"


def test_agent_model_overrides_only_the_selected_provider(monkeypatch):
    settings = _settings(monkeypatch, PELAGIS_AGENT_PROVIDER="gemini", PELAGIS_AGENT_MODEL="gemini-x",
                         PELAGIS_AGENT_TRANSPORT="chat_completions", PELAGIS_OPENCODE_GO_MODEL="luna",
                         PELAGIS_LLM_BASE_URL="https://gateway.invalid/v1")
    assert resolve_config(settings).model == "gemini-x"
    other = resolve_config(settings, "opencode_go")
    assert (other.model, other.transport) == ("luna", "responses")  # its own default transport
    assert resolve_config(settings, "gemini", transport="chat_completions").transport == "chat_completions"


@pytest.mark.parametrize("env,message", [
    ({"PELAGIS_AGENT_PROVIDER": "gemini", "GEMINI_API_KEY": "g", "PELAGIS_GEMINI_MODEL": "m",
      "PELAGIS_AGENT_TRANSPORT": "responses"}, "cannot use transport 'responses'"),
    ({"PELAGIS_AGENT_PROVIDER": "opencode_go", "OPENCODE_GO_API_KEY": "k", "PELAGIS_AGENT_TRANSPORT": "google_genai"},
     "cannot use transport"),
    ({"PELAGIS_AGENT_PROVIDER": "gemini", "PELAGIS_GEMINI_MODEL": "m"}, "GEMINI_API_KEY is not set"),
    ({"PELAGIS_AGENT_PROVIDER": "gemini", "GEMINI_API_KEY": "g"}, "PELAGIS_GEMINI_MODEL"),
    ({"PELAGIS_AGENT_PROVIDER": "opencode_go"}, "OPENCODE_GO_API_KEY is not set"),
    ({}, "PELAGIS_LLM_BASE_URL"),
])
def test_missing_key_or_model_fails_closed(monkeypatch, env, message):
    with pytest.raises(AgentLLMUnavailable, match=message):
        make_agent_llm(_settings(monkeypatch, **env))


def test_card_generation_stays_on_opencode_go(monkeypatch):
    from apps.main_api.services.generation import make_opencode_go_llm

    settings = _settings(monkeypatch, PELAGIS_AGENT_PROVIDER="gemini", GEMINI_API_KEY="g",
                         PELAGIS_AGENT_MODEL="gemini-x", OPENCODE_GO_API_KEY="k")
    card = make_opencode_go_llm(settings)
    assert "opencode.ai" in card.openai_api_base and card.model_name == settings.opencode_go_model


class _Scripted:
    """A tool-bound model that replies from a script, for the smoke test's checks."""

    def __init__(self, replies):
        self.replies = list(replies)

    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        return self.replies.pop(0)


USAGE = {"input_tokens": 50, "output_tokens": 10, "total_tokens": 60}


def test_smoke_checks_pass_on_a_well_behaved_model():
    result = exercise(_Scripted([
        AIMessage("", tool_calls=[{"name": "search_lots", "args": {"species_id": "species_tenggiri"}, "id": "c1"}],
                  usage_metadata=USAGE),
        AIMessage("", tool_calls=[{"name": "finish_turn", "args": {"action": "wait", "message_to_user": "x"},
                                   "id": "c2"}], usage_metadata=USAGE),
    ]))
    assert result["checks"] == {"tool_calls": True, "continues": True, "usage": True}


def test_smoke_checks_catch_text_instead_of_tools_and_missing_usage():
    result = exercise(_Scripted([AIMessage("I would search the lots now.")]))
    assert result["checks"] == {"tool_calls": False, "continues": False, "usage": False}
    assert "no tool_calls" in result["error"]
