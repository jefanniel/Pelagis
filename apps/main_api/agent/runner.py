"""One agent turn: an event in, at most PELAGIS_AGENT_MAX_STEPS model calls, one terminal action out.

    event -> pre-model gate -> loop: model call -> tool calls (in order) -> ... -> finish_turn

- The model sees the tools as OpenAI-format function schemas; whatever it
  sends back is validated by the tool's own pydantic model and checks.
- Tool calls run one at a time, in the order the model gave them. Calls after
  a successful finish_turn are rejected and logged, never executed.
- No finish_turn within the step cap (or the run timeout) closes the turn as
  `forced_escalate`. A model or provider error fails the run: nothing is
  guessed, and whatever proposals were already made stay pending for the buyer.
- Every model call and tool call is an agent_steps row (Jejak Agen).

Provider-agnostic: the chat model comes from agent/llm.py through a factory,
so tests inject a scripted model and production picks the OpenAI-compatible gateway (with the Gemini
fallback), OpenCode Go or Gemini by env. A call Gemini served for the gateway is
the same step as any other: it uses no extra step and counts toward max_turns
like a normal call.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from apps.main_api.agent.accounting import mandate_status
from apps.main_api.agent.gate import event_delay_threshold, run_gate
from apps.main_api.agent.records import EventRecord
from apps.main_api.agent.tools import ToolContext
from apps.main_api.agent.trace import StepRecorder, run_tool
from apps.main_api.agent.write_tools import AGENT_TOOLS, suggested_lots, tool_schema
from apps.main_api.services.llm_fallback import SERVED_KEY
from apps.main_api.services.llm_pricing import run_cost_usd

logger = logging.getLogger(__name__)

PROMPT_PATH = Path(__file__).parent / "prompts" / "agent_system.txt"
SYSTEM_PROMPT = PROMPT_PATH.read_text(encoding="utf-8")
PROMPT_VERSION = "agent-system-" + hashlib.sha256(SYSTEM_PROMPT.encode("utf-8")).hexdigest()[:12]
# Shown to the buyer; agent UI text is Indonesian.
FORCED_ESCALATE_MESSAGE = "Agen berhenti sebelum selesai menilai. Mohon cek mandat dan lot secara manual."
LAST_STEP = "This is your last model call in this turn. Call finish_turn now."
DELAY_NOTE = ("This event waited before this turn started. Lots, bids and prices may have changed since: "
              "read the current state with your tools before proposing anything.")
NUDGE = "Call a tool. End the turn with finish_turn."

# (llm, info) for a run id. info: provider, model, transport (stored on agent_runs).
LLMFactory = Callable[[str], tuple[object, dict]]


@dataclass
class RunOutcome:
    run_id: str
    status: str  # skipped_by_gate | completed | failed
    gate_failed: str | None = None
    terminal_action: str | None = None
    message_to_user: str | None = None
    question: str | None = None
    proposal_ids: list[str] = field(default_factory=list)
    model_calls_ms: list[int] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: object = None
    latency_ms: int = 0
    error: str | None = None
    failure_kind: str | None = None  # failed runs: provider | internal (see is_provider_error)


# Exception classes, by name, that mean the provider failed rather than this code:
# the OpenAI and Google SDKs, httpx, and Python's own connection and timeout errors.
# langchain-google-genai drops the HTTP status from a 408 and a 429, so those are
# known by class: its Google* errors inherit langchain-core's Model* ones.
_PROVIDER_ERRORS = frozenset({
    "APIConnectionError", "APITimeoutError", "InternalServerError", "ServiceUnavailableError", "RateLimitError",
    "TimeoutException", "ConnectError", "ReadTimeout", "ConnectTimeout", "RemoteProtocolError",
    "NetworkError",  # httpx: a connection reset while sending or reading
    "ServiceUnavailable", "DeadlineExceeded", "ResourceExhausted", "ServerError",
    "GoogleRateLimitError", "ModelRateLimitError", "ModelTimeoutError", "ModelConnectionError", "ModelAPIError",
    "TimeoutError", "ConnectionError",
})


def is_provider_error(exc: BaseException) -> bool:
    """An outage, a timeout or a 5xx (and a 429): the provider's failure, not ours.

    Such a failed run does not count toward max_turns; the worker's three
    attempts and the buyer notification already cap it. Anything else (a bug,
    a validation error) still counts."""
    for candidate in (getattr(exc, "status_code", None), getattr(getattr(exc, "response", None), "status_code", None),
                      getattr(exc, "code", None)):
        if isinstance(candidate, int) and 100 <= candidate <= 599:
            return candidate >= 500 or candidate in (408, 429)
    return any(cls.__name__ in _PROVIDER_ERRORS for cls in type(exc).__mro__)


def default_llm_factory(settings) -> LLMFactory:
    from apps.main_api.agent.llm import make_agent_llm, resolve_config

    def build(run_id: str):
        config = resolve_config(settings)
        return make_agent_llm(settings, session_id=f"pelagis-agent-{run_id}"), config.describe()

    return build


def _context_message(ctx: ToolContext, event: EventRecord, earlier: tuple[EventRecord, ...] = (),
                     delayed_after: timedelta | None = None) -> str:
    """The turn's opening: the event (and any older ones this turn also answers)
    and the mandate, every number computed by code. An event older than
    `delayed_after` says how long it waited, so the model rereads before acting."""
    mandate, repo = ctx.mandate, ctx.repo
    status = mandate_status(mandate, repo.touched_lots(mandate.id, mandate.buyer_id), repo.proposals(mandate.id),
                            repo.count_counted_runs(mandate.id), ctx.now)
    age = ctx.now - event.created_at
    delayed = {}
    if delayed_after is not None and age > delayed_after:
        delayed = {"delayed_minutes": int(age.total_seconds() // 60),
                   "delay_note": DELAY_NOTE}
    return json.dumps({
        "now": ctx.now.isoformat(),
        "event": {"type": event.type, "payload": event.payload, "at": event.created_at.isoformat(), **delayed},
        **({"earlier_events": [{"type": e.type, "payload": e.payload, "at": e.created_at.isoformat()}
                               for e in earlier]} if earlier else {}),
        "mandate": {
            "species_ids": list(mandate.species_set),
            "target_kg": str(mandate.target_kg),
            "max_price_per_kg": str(mandate.max_price_per_kg),
            "budget_total": str(mandate.budget_total),
            "deadline": mandate.deadline.isoformat(),
            "allow_substitutes": mandate.allow_substitutes,
        },
        "status": status.as_dict(),
        "suggested_lots": suggested_lots(ctx),
    }, ensure_ascii=False)


def _text(message: AIMessage) -> str:
    text = getattr(message, "text", None)  # a str in langchain-core 1.x, joining text blocks
    return (str(text) if isinstance(text, str) else str(message.content or ""))[:1000]


def _usage(message: AIMessage) -> tuple[int, int, int]:
    usage = message.usage_metadata or {}
    cached = (usage.get("input_token_details") or {}).get("cache_read") or 0
    return int(usage.get("input_tokens") or 0), int(cached), int(usage.get("output_tokens") or 0)


def run_event(repo, settings, event: EventRecord, llm_factory: LLMFactory,
              now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
              earlier: tuple[EventRecord, ...] = (),
              failed_message: str | Callable[[RunOutcome], str] | None = None) -> RunOutcome:
    """Process one event; `earlier` are older events of the same mandate this turn
    also answers. The caller marks events processed (the worker decides on retries).
    `failed_message`, when given, is what the buyer reads if this run fails: the
    worker passes it on the last attempt."""
    started = time.perf_counter()
    gate = run_gate(repo, settings, event, now())
    if not gate.passed:
        return RunOutcome(run_id=gate.run.id, status="skipped_by_gate", gate_failed=gate.failed_check)

    run = gate.run
    outcome = RunOutcome(run_id=run.id, status="completed")
    info: dict = {}
    ctx = ToolContext(repo=repo, mandate=repo.get_mandate(event.mandate_id), now=now(), run_id=run.id)
    recorder = StepRecorder(repo, run.id)
    max_steps = int(getattr(settings, "agent_max_steps", 8))
    timeout_s = float(getattr(settings, "agent_run_timeout_seconds", 300))
    try:
        llm, info = llm_factory(run.id)
        bound = llm.bind_tools([tool_schema(tool) for tool in AGENT_TOOLS.values()])
        opening = _context_message(ctx, event, tuple(earlier), delayed_after=event_delay_threshold(settings))
        messages = [SystemMessage(SYSTEM_PROMPT), HumanMessage(opening)]
        for step in range(max_steps):
            if time.perf_counter() - started > timeout_s:
                outcome.error = f"run timed out after {timeout_s:.0f} s"
                logger.warning("agent run %s: %s", run.id, outcome.error)
                break
            ctx.steps_left = max_steps - step - 1
            if step == max_steps - 1 and step > 0:
                messages.append(HumanMessage(LAST_STEP))
            t0 = time.perf_counter()
            try:
                reply = bound.invoke(messages)
            except Exception as exc:
                ms = int((time.perf_counter() - t0) * 1000)
                failed = {"error": f"{type(exc).__name__}: {str(exc)[:500]}"}
                if getattr(exc, "pelagis_attempts", None):
                    failed["attempts"] = exc.pelagis_attempts  # the gateway, then Gemini
                recorder.record("model_call", "error", args={"step": step}, latency_ms=ms, result=failed)
                outcome.failure_kind = "provider" if is_provider_error(exc) else "internal"
                raise
            ms = int((time.perf_counter() - t0) * 1000)
            outcome.model_calls_ms.append(ms)
            tokens_in, cached, tokens_out = _usage(reply)
            outcome.input_tokens += tokens_in
            outcome.output_tokens += tokens_out
            served = ((getattr(reply, "response_metadata", None) or {}).get(SERVED_KEY)
                      or {"provider": info.get("provider"), "model": info.get("model")})
            outcome.cost_usd = _add_cost(outcome.cost_usd, served.get("model"), tokens_in, cached, tokens_out)
            calls = list(reply.tool_calls or [])
            recorder.record("model_call", "ok", args={"step": step}, latency_ms=ms, result={
                "tool_calls": [{"name": c["name"], "args": c["args"]} for c in calls],
                "text": _text(reply),
                "usage": {"input_tokens": tokens_in, "cached_input_tokens": cached, "output_tokens": tokens_out},
                "served_by": served,
            })
            messages.append(reply)
            if not calls:
                messages.append(HumanMessage(NUDGE))
                continue
            for call in calls:
                if ctx.terminal is not None:
                    recorder.record("tool_call", "rejected", tool_name=call["name"], args=call["args"],
                                    rejection_code="TURN_FINISHED",
                                    result={"ok": False, "error": {"code": "TURN_FINISHED",
                                                                   "message": "call after finish_turn; not run"}})
                    continue
                result = run_tool(recorder, ctx, AGENT_TOOLS, call["name"], call["args"])
                messages.append(ToolMessage(json.dumps(result, ensure_ascii=False, default=str),
                                            tool_call_id=call["id"], name=call["name"]))
            if ctx.terminal is not None:
                break
    except Exception as exc:
        logger.exception("agent run %s failed", run.id)
        outcome.status = "failed"
        outcome.error = outcome.error or f"{type(exc).__name__}: {str(exc)[:500]}"
        outcome.failure_kind = outcome.failure_kind or "internal"  # raised outside the model call

    if outcome.status == "completed":
        if ctx.terminal is not None:
            outcome.terminal_action = ctx.terminal["action"]
            outcome.message_to_user = ctx.terminal["message_to_user"]
            outcome.question = ctx.terminal["question"]
        else:
            outcome.terminal_action = "forced_escalate"
            outcome.message_to_user = FORCED_ESCALATE_MESSAGE
    elif failed_message is not None:
        outcome.message_to_user = failed_message(outcome) if callable(failed_message) else failed_message
    outcome.proposal_ids = [p.id for p in ctx.proposals]
    outcome.latency_ms = int((time.perf_counter() - started) * 1000)
    model_label = "/".join(str(info[k]) for k in ("provider", "model", "transport") if info.get(k)) or None
    repo.finish_run(
        run.id, outcome.status, terminal_action=outcome.terminal_action, message_to_user=outcome.message_to_user,
        model=model_label, prompt_version=PROMPT_VERSION, input_tokens=outcome.input_tokens,
        output_tokens=outcome.output_tokens, cost_usd=outcome.cost_usd, latency_ms=outcome.latency_ms,
        error=outcome.error, failure_kind=outcome.failure_kind,
    )
    return outcome


def _add_cost(total, model: str | None, tokens_in: int, cached: int, tokens_out: int):
    cost = run_cost_usd(model, tokens_in, cached, tokens_out) if model else None
    if cost is None:
        return total  # unknown price (Gemini, the gateway): stays None unless another call was priced
    return cost if total is None else total + cost
