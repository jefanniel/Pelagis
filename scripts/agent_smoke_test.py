"""Smoke test: does the agent's model do tool calling, on each provider?

The buyer agent (docs/agent-plan.md) is a tool-calling loop. Before the runner
is built, this checks the three things it depends on, per provider and path:

1. tool_calls: the model answers a bound-tool request with a structured call
   (name and JSON arguments), here search_lots.
2. continues: a ToolMessage with the result goes back and the model carries
   on, here by calling the terminal tool finish_turn.
3. usage: usage_metadata carries input and output tokens (agent_runs cost).

Providers are tested when their key is present and skipped otherwise:

- opencode_go (OPENCODE_GO_API_KEY): Responses API, then chat completions.
- gemini (GEMINI_API_KEY, model from PELAGIS_GEMINI_MODEL or, when gemini is
  the selected provider, PELAGIS_AGENT_MODEL): langchain-google-genai (the
  adapter's default), then the OpenAI-compatible endpoint through ChatOpenAI on
  chat completions, kept to show when Google fixes thought signatures there.
  Its Responses API answers 404 and is not tested.

Clients come from apps/main_api/agent/llm.py, the adapter the runner will use.
Keys are read from the environment or .env and never printed. No database.

    python -m scripts.agent_smoke_test [--provider opencode_go|gemini]
"""

from __future__ import annotations

import argparse
import json
import sys
import time

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from pydantic import BaseModel, Field

from apps.main_api.agent.llm import KEY_ENV, PROVIDERS, AgentLLMUnavailable, api_key, make_agent_llm, resolve_config
from apps.main_api.config import MainSettings


class search_lots(BaseModel):
    """Search active auction lots of a species."""

    species_id: str = Field(description="Species id, e.g. species_tenggiri")
    limit: int = Field(default=5, ge=1, le=20)


class finish_turn(BaseModel):
    """End the turn. Always the last call."""

    action: str = Field(description="One of: proposed, wait, ask_user, escalate, done")
    message_to_user: str = Field(max_length=300)


SYSTEM = (
    "You are a procurement agent. Use the tools. First call search_lots for species_tenggiri. "
    "After you get the result, call finish_turn with action 'wait' and a one-sentence message."
)
FAKE_LOTS = {"ok": True, "data": [{"lot_id": "demo_lot_1", "kg": 120, "starting_price_per_kg": 68000,
                                   "highest_per_kg": None, "minutes_left": 300}]}
PATHS = {
    "opencode_go": ["responses", "chat_completions"],
    "gemini": ["google_genai", "chat_completions"],
}


def _progress(text: str) -> None:
    # stderr, so the JSON report on stdout stays clean; each call can take up to a minute.
    print(f"[smoke] {text}", file=sys.stderr, flush=True)


def _error_text(exc: Exception) -> str:
    """The provider's own error message, not just the status line."""
    body = getattr(exc, "body", None)
    if body is None and getattr(exc, "response", None) is not None:
        try:
            body = exc.response.text
        except Exception:
            body = None
    text = f"{type(exc).__name__}: {exc}"
    if body and str(body) not in text:
        text += f" | body: {json.dumps(body, default=str) if not isinstance(body, str) else body}"
    return text[:1200]


def _calls(message) -> list[dict]:
    return [{"name": c["name"], "args": c["args"]} for c in message.tool_calls]


def exercise(llm, label: str = "") -> dict:
    """Two turns against a tool-bound model; the three checks, each reported on its own."""
    result: dict = {"checks": {"tool_calls": False, "continues": False, "usage": False}}
    bound = llm.bind_tools([search_lots, finish_turn])
    messages = [SystemMessage(SYSTEM), HumanMessage("Event: mandate_approved. Start.")]
    try:
        _progress(f"{label} step 1: asking for a search_lots call")
        t0 = time.perf_counter()
        first = bound.invoke(messages)
        result["step1_ms"] = round((time.perf_counter() - t0) * 1000)
        result["step1_tool_calls"] = _calls(first)
        result["step1_usage"] = first.usage_metadata
        result["checks"]["usage"] = bool(first.usage_metadata and first.usage_metadata.get("input_tokens")
                                         and first.usage_metadata.get("output_tokens") is not None)
        if not first.tool_calls:
            result["error"] = f"no tool_calls; text={str(first.content)[:200]!r}"
            return result
        call = first.tool_calls[0]
        result["checks"]["tool_calls"] = call["name"] == "search_lots" and isinstance(call["args"], dict)
        messages += [first, ToolMessage(json.dumps(FAKE_LOTS), tool_call_id=call["id"])]
        _progress(f"{label} step 2: sending the tool result, expecting finish_turn")
        t0 = time.perf_counter()
        second = bound.invoke(messages)
        result["step2_ms"] = round((time.perf_counter() - t0) * 1000)
        result["step2_tool_calls"] = _calls(second)
        result["step2_usage"] = second.usage_metadata
        result["checks"]["continues"] = any(c["name"] == "finish_turn" for c in second.tool_calls)
        if not result["checks"]["continues"]:
            result["error"] = f"no finish_turn after the tool result; text={str(second.content)[:200]!r}"
    except Exception as exc:  # report every path; one failure must not hide the others
        result["error"] = _error_text(exc)
    return result


def _gemini_models(settings) -> list[str]:
    """Model ids the Gemini key can call, from the OpenAI-compatible /models."""
    from openai import OpenAI

    client = OpenAI(api_key=api_key(settings, "gemini"), base_url=settings.gemini_base_url, timeout=30)
    return sorted(m.id.removeprefix("models/") for m in client.models.list() if "gemini" in m.id)


def test_provider(settings, provider: str, only_paths: list[str] | None = None) -> dict:
    report: dict = {"provider": provider}
    if not api_key(settings, provider):
        report["skipped"] = f"{KEY_ENV[provider]} is not set; nothing was sent to {provider}."
        return report
    try:
        config = resolve_config(settings, provider)
    except AgentLLMUnavailable as exc:
        report["skipped"] = str(exc)
        if provider == "gemini":
            try:
                report["models_this_key_can_use"] = _gemini_models(settings)
            except Exception as list_exc:
                report["models_error"] = f"{type(list_exc).__name__}: {str(list_exc)[:300]}"
        return report
    report["model"] = config.model
    report["base_url"] = config.base_url
    report["reasoning_effort"] = config.reasoning_effort
    report["paths"] = []
    for path in PATHS[provider]:
        if only_paths and path not in only_paths:
            continue
        entry: dict = {"path": path}
        try:
            llm = make_agent_llm(settings, provider=provider, transport=path)
        except AgentLLMUnavailable as exc:
            entry["skipped"] = str(exc)
            report["paths"].append(entry)
            continue
        entry.update(exercise(llm, f"{provider}/{path}"))
        entry["ok"] = all(entry["checks"].values())
        _progress(f"{provider}/{path}: {entry['checks']}" + (f" error: {entry['error'][:160]}" if entry.get("error") else ""))
        report["paths"].append(entry)
    report["ok"] = any(p.get("ok") for p in report["paths"])
    if provider == "gemini":
        # Which path the adapter should use when gemini is selected.
        report["working_paths"] = [p["path"] for p in report["paths"] if p.get("ok")]
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", choices=PROVIDERS, help="test only this provider")
    parser.add_argument("--path", action="append", choices=sorted({p for ps in PATHS.values() for p in ps}),
                        help="test only this path (repeatable); saves free-tier quota when re-running one path")
    args = parser.parse_args()
    # Reads .env as the app does. The database URL is required by the settings
    # but unused here, so a machine without one can still run the smoke test.
    settings = MainSettings(database_url="postgresql://unused-by-smoke-test")
    reports = [test_provider(settings, p, args.path) for p in ([args.provider] if args.provider else PROVIDERS)]
    print(json.dumps({"selected_provider": settings.agent_provider, "providers": reports}, indent=2, default=str))
    tested = [r for r in reports if "skipped" not in r]
    if not tested:
        return 2
    return 0 if all(r["ok"] for r in tested) else 1


if __name__ == "__main__":
    sys.exit(main())
