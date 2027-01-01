"""One call to the configured agent model, with one tool bound.

Run it after filling in the env, before any eval:

    python -m scripts.llm_smoke [--provider openai_compatible|opencode_go|gemini]

It builds the client exactly as the agent does (agent/llm.py), without the
Gemini fallback, so a pass means the configured model itself answered. It
reports the model id the API says served the call, whether a tool call came
back, the latency and the token usage. When the returned id differs from the
configured one (an alias that moved, or a gateway that renames models), it
prints a WARNING with both values; the run still passes. The key is never
printed: any error text is scrubbed of it first. Exit code 0 on pass, 1 on
failure.
"""

from __future__ import annotations

import argparse
import sys
import time
from urllib.parse import urlparse

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from apps.main_api.agent.llm import MODEL_ENV, PROVIDERS, AgentLLMUnavailable, api_key, make_agent_llm, resolve_config
from apps.main_api.config import MainSettings


class search_lots(BaseModel):
    """Search active auction lots of a species."""

    species_id: str = Field(description="Species id, e.g. species_tenggiri")
    limit: int = Field(default=5, ge=1, le=20)


MESSAGES = [
    SystemMessage("You are a procurement agent. Answer only with a tool call."),
    HumanMessage("Find active lots of species_tenggiri."),
]


def smoke(llm, *, clock=time.perf_counter) -> dict:
    """Call `llm` once with search_lots bound and describe what came back."""
    bound = llm.bind_tools([search_lots])
    start = clock()
    reply = bound.invoke(MESSAGES)
    latency_ms = round((clock() - start) * 1000)
    meta = getattr(reply, "response_metadata", None) or {}
    calls = getattr(reply, "tool_calls", None) or []
    usage = getattr(reply, "usage_metadata", None) or None
    result = {
        "ok": bool(calls),
        "model_returned": meta.get("model_name") or meta.get("model"),
        "tool_call": {"name": calls[0]["name"], "args": calls[0].get("args", {})} if calls else None,
        "latency_ms": latency_ms,
        "usage": dict(usage) if usage else None,
    }
    if not calls:
        text = reply.content if isinstance(reply.content, str) else str(reply.content)
        result["error"] = f"no tool call; the model answered text: {text[:200]!r}"
    return result


def _scrub(text: str, secret: str) -> str:
    return text.replace(secret, "[key hidden]") if secret else text


def _report(lines: list[str], result: dict) -> None:
    call = result["tool_call"]
    usage = result["usage"]
    lines.append(f"model returned: {result['model_returned'] or 'not reported by the API'}")
    lines.append(f"tool call: yes ({call['name']}) args={call['args']}" if call else "tool call: no")
    lines.append(f"latency: {result['latency_ms']} ms")
    if usage:
        details = "".join(f", {k}={v}" for k, v in usage.items()
                          if k not in ("input_tokens", "output_tokens", "total_tokens"))
        lines.append(f"tokens: input={usage.get('input_tokens')} output={usage.get('output_tokens')} "
                     f"total={usage.get('total_tokens')}{details}")
    else:
        lines.append("tokens: not reported by the API")


def main(argv: list[str] | None = None, *, make=make_agent_llm) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--provider", choices=PROVIDERS, default=None,
                        help="default: PELAGIS_AGENT_PROVIDER")
    args = parser.parse_args(argv)
    settings = MainSettings(database_url="postgresql://unused-by-llm-smoke")  # no database
    lines: list[str] = []
    secret = ""
    code = 1
    try:
        config = resolve_config(settings, args.provider)
        secret = api_key(settings, config.provider)
        host = urlparse(config.base_url).netloc or config.base_url or "(provider SDK)"
        lines.append(f"provider: {config.provider}  endpoint: {host}  transport: {config.transport}")
        lines.append(f"model configured: {config.model}")
        llm = make(settings, provider=config.provider, session_id="pelagis-llm-smoke", fallback=False)
        result = smoke(llm)
        _report(lines, result)
        if result["ok"]:
            returned = result["model_returned"]
            if returned and returned != config.model:
                source = ("PELAGIS_AGENT_MODEL" if settings.agent_model and config.provider == settings.agent_provider
                          else MODEL_ENV[config.provider])
                lines.append(f"WARNING: the API returned model {returned!r}, but {source} is {config.model!r}")
            lines.append("PASS")
            code = 0
        else:
            lines.append(f"FAIL: {result['error']}")
    except AgentLLMUnavailable as exc:
        lines.append(f"FAIL: not configured: {exc}")
    except Exception as exc:  # the provider's error, reported rather than raised
        lines.append(f"FAIL: {type(exc).__name__}: {str(exc)[:500]}")
    print("\n".join(_scrub(line, secret) for line in lines))
    return code


if __name__ == "__main__":
    sys.exit(main())
