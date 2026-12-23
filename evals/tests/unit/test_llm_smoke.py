"""scripts/llm_smoke.py: one call to the configured model with a tool bound.
No network: the model is scripted."""

from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

from scripts import llm_smoke

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[3]
KEY = "sk-very-secret-key-123"


class _Model:
    def __init__(self, reply):
        self.reply, self.tools, self.seen = reply, None, []

    def bind_tools(self, tools):
        self.tools = tools
        return self

    def invoke(self, messages):
        self.seen.append(messages)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def _clock(*ticks):
    values = iter(ticks)
    return lambda: next(values)


def _reply(**kwargs):
    return AIMessage("", response_metadata={"model_name": "deepseek-v4.1-flash-1214"},
                     usage_metadata={"input_tokens": 120, "output_tokens": 18, "total_tokens": 138}, **kwargs)


def test_reports_the_model_the_api_named_the_tool_call_latency_and_usage():
    model = _Model(_reply(tool_calls=[{"name": "search_lots", "args": {"species_id": "species_tenggiri"},
                                       "id": "c1"}]))
    result = llm_smoke.smoke(model, clock=_clock(10.0, 11.25))
    assert [t.__name__ for t in model.tools] == ["search_lots"] and len(model.seen) == 1
    assert result["ok"] is True
    assert result["model_returned"] == "deepseek-v4.1-flash-1214"
    assert result["tool_call"] == {"name": "search_lots", "args": {"species_id": "species_tenggiri"}}
    assert result["latency_ms"] == 1250
    assert result["usage"] == {"input_tokens": 120, "output_tokens": 18, "total_tokens": 138}


def test_a_text_answer_is_reported_as_no_tool_call():
    result = llm_smoke.smoke(_Model(_reply()), clock=_clock(0.0, 0.5))
    assert result["ok"] is False and result["tool_call"] is None
    assert "no tool call" in result["error"]


def test_main_never_prints_the_key(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    for name, value in {"PELAGIS_AGENT_PROVIDER": "openai_compatible", "PELAGIS_LLM_API_KEY": KEY,
                        "PELAGIS_LLM_BASE_URL": "https://gateway.invalid/v1",
                        "PELAGIS_LLM_MODEL": "deepseek-v4.1-flash-1214"}.items():
        monkeypatch.setenv(name, value)
    failing = _Model(RuntimeError(f"401 Incorrect API key provided: {KEY}"))
    code = llm_smoke.main([], make=lambda settings, **_: failing)
    out = capsys.readouterr()
    assert code == 1
    assert KEY not in out.out + out.err
    assert "deepseek-v4.1-flash-1214" in out.out and "gateway.invalid" in out.out


def test_main_passes_with_a_tool_call(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    for name, value in {"PELAGIS_AGENT_PROVIDER": "openai_compatible", "PELAGIS_LLM_API_KEY": KEY,
                        "PELAGIS_LLM_BASE_URL": "https://gateway.invalid/v1",
                        "PELAGIS_LLM_MODEL": "deepseek-v4.1-flash-1214"}.items():
        monkeypatch.setenv(name, value)
    model = _Model(_reply(tool_calls=[{"name": "search_lots", "args": {}, "id": "c1"}]))
    assert llm_smoke.main([], make=lambda settings, **_: model) == 0
    out = capsys.readouterr().out
    assert "tool call: yes (search_lots)" in out and KEY not in out


def test_no_gateway_vendor_is_named_in_code_or_setup_docs():
    files = [*ROOT.joinpath("apps", "main_api").rglob("*.py"), *ROOT.joinpath("scripts").glob("*.py"),
             ROOT / ".env.example", ROOT / "docs" / "deploy.md", ROOT / "README.md"]
    for path in files:
        text = path.read_text(encoding="utf-8").lower()
        assert "aivokey" not in text and "djaga" not in text, path


def test_main_warns_but_passes_when_the_api_names_another_model(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    for name, value in {"PELAGIS_AGENT_PROVIDER": "openai_compatible", "PELAGIS_LLM_API_KEY": KEY,
                        "PELAGIS_LLM_BASE_URL": "https://gateway.invalid/v1",
                        "PELAGIS_LLM_MODEL": "deepseek-chat"}.items():
        monkeypatch.setenv(name, value)
    model = _Model(_reply(tool_calls=[{"name": "search_lots", "args": {}, "id": "c1"}]))
    assert llm_smoke.main([], make=lambda settings, **_: model) == 0
    out = capsys.readouterr().out
    assert ("WARNING: the API returned model 'deepseek-v4.1-flash-1214', "
            "but PELAGIS_LLM_MODEL is 'deepseek-chat'") in out
    assert out.rstrip().endswith("PASS")


def test_main_does_not_warn_when_the_model_matches(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    for name, value in {"PELAGIS_AGENT_PROVIDER": "openai_compatible", "PELAGIS_LLM_API_KEY": KEY,
                        "PELAGIS_LLM_BASE_URL": "https://gateway.invalid/v1",
                        "PELAGIS_LLM_MODEL": "deepseek-v4.1-flash-1214"}.items():
        monkeypatch.setenv(name, value)
    model = _Model(_reply(tool_calls=[{"name": "search_lots", "args": {}, "id": "c1"}]))
    assert llm_smoke.main([], make=lambda settings, **_: model) == 0
    assert "WARNING" not in capsys.readouterr().out
