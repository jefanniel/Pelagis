"""The gateway's limits: one call at a time, a 4,096-token output cap, and cards on Gemini.

- An empty reply, or one cut off at the length limit with nothing usable, goes to Gemini.
- A 429 "concurrency limit" goes to Gemini at once, with no retry on the gateway.
- In one process, a call that finds the gateway busy goes to Gemini without trying it;
  without a Gemini key it waits for the gateway instead.
- Two buyers' turns and a mandate draft at the same time: no call fails.

No network: the providers are scripted.
"""

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from types import SimpleNamespace

import httpx
import openai
import pytest
from langchain_core.messages import AIMessage

from apps.main_api.agent.drafting import draft_mandate
from apps.main_api.agent.llm import make_agent_llm, make_card_llm
from apps.main_api.agent.runner import run_event
from apps.main_api.config import MainSettings
from apps.main_api.services.llm_fallback import SERVED_KEY, FallbackChat, GatedChat, fallback_reason
from evals.tests.unit.test_agent_runner import SETTINGS, ScriptedLLM, _event, call, reply, repo  # noqa: F401
from evals.tests.unit.test_llm_fallback import DEEPSEEK, GEMINI, _status, env  # noqa: F401

pytestmark = pytest.mark.unit

_REQUEST = httpx.Request("POST", "https://llm.invalid/v1/chat/completions")
BUSY = openai.RateLimitError("Error code: 429 - Workspace concurrency limit reached.",
                             response=httpx.Response(429, request=_REQUEST), body=None)
NOW = datetime(2026, 12, 19, 5, 0, tzinfo=timezone.utc)


def _cut_off():
    return AIMessage("", response_metadata={"finish_reason": "length"},
                     usage_metadata={"input_tokens": 1000, "output_tokens": 4096, "total_tokens": 5096})


# --- empty and cut-off replies ------------------------------------------------------

@pytest.mark.parametrize("bad,reason", [(_cut_off(), "truncated"), (AIMessage(""), "empty_reply")])
def test_an_unusable_gateway_reply_is_served_by_gemini(bad, reason):
    gemini = ScriptedLLM([AIMessage('{"claims": []}')])
    answer = FallbackChat(ScriptedLLM([bad]), gemini, DEEPSEEK, GEMINI).invoke(["kartu"])
    assert answer.content == '{"claims": []}'
    served = answer.response_metadata[SERVED_KEY]
    assert served["provider"] == "gemini" and served["fallback_from"]["reason"] == reason


@pytest.mark.parametrize("usable", [
    AIMessage("teks", response_metadata={"finish_reason": "length"}),  # cut off, but text came back
    reply(call("finish_turn")),                                         # a tool call, no text
])
def test_a_reply_with_text_or_a_tool_call_stays_on_the_gateway(usable):
    gemini = ScriptedLLM([])
    answer = FallbackChat(ScriptedLLM([usable]), gemini, DEEPSEEK, GEMINI).invoke(["x"])
    assert answer.response_metadata[SERVED_KEY] == DEEPSEEK and gemini.seen == []


def test_a_cut_off_turn_step_says_why_gemini_answered(repo):  # noqa: F811
    finish = call("finish_turn", {"action": "wait", "message_to_user": "Belum ada lot.", "wait_reason": "Di atas batas."})
    chat = FallbackChat(ScriptedLLM([_cut_off()]), ScriptedLLM([reply(finish)]), DEEPSEEK, GEMINI)
    outcome = run_event(repo, SETTINGS, _event(repo), lambda run_id: (chat, dict(DEEPSEEK)), now=lambda: NOW)
    assert outcome.status == "completed"
    [model] = [s for s in repo.steps([outcome.run_id])[outcome.run_id] if s.kind == "model_call"]
    assert model.result["served_by"]["fallback_from"]["reason"] == "truncated"


# --- 429 and retries ------------------------------------------------------------------

def test_a_concurrency_429_is_named_and_goes_to_gemini_without_a_retry():
    assert fallback_reason(BUSY) == "concurrency_limit"
    assert fallback_reason(_status(429)) == "rate_limited"
    gateway, gemini = ScriptedLLM([BUSY, AIMessage("tidak dipakai")]), ScriptedLLM([AIMessage("dari gemini")])
    chat = FallbackChat(gateway, gemini, DEEPSEEK, GEMINI, retries=2, sleep=lambda s: pytest.fail("waited"))
    answer = chat.invoke(["x"])
    assert answer.content == "dari gemini" and len(gateway.seen) == 1
    assert answer.response_metadata[SERVED_KEY]["fallback_from"]["reason"] == "concurrency_limit"


def test_other_retryable_errors_are_retried_on_the_gateway_first():
    waits = []
    gateway = ScriptedLLM([_status(503), _status(429), AIMessage("akhirnya")])
    chat = FallbackChat(gateway, ScriptedLLM([]), DEEPSEEK, GEMINI, retries=2, sleep=waits.append)
    assert chat.invoke(["x"]).content == "akhirnya"
    assert len(gateway.seen) == 3 and len(waits) == 2


def test_with_a_gemini_key_the_gateway_client_leaves_retries_to_the_wrapper(env):  # noqa: F811
    llm = make_agent_llm(env(GEMINI_API_KEY="g", PELAGIS_LLM_API_KEY="a", PELAGIS_LLM_BASE_URL="https://gw.invalid/v1",
                             PELAGIS_LLM_MODEL="deepseek-v4.1-flash-1214"))
    assert isinstance(llm, FallbackChat) and llm.primary.max_retries == 0 and llm.retries == 2
    assert llm.gate is not None


# --- one call at a time ---------------------------------------------------------------

class Gateway:
    """Answers one call at a time and refuses an overlapping one, like the real gateway.

    `replies` is a list popped in order, or a function of the bound tool names."""

    def __init__(self, replies, hold=0.05, tools=(), shared=None, exclusive=True):
        self.replies, self.hold, self.tools, self.exclusive = replies, hold, tools, exclusive
        self.shared = shared or SimpleNamespace(lock=threading.Lock(), count=threading.Lock(), calls=0, refused=0)

    calls = property(lambda self: self.shared.calls)
    refused = property(lambda self: self.shared.refused)

    def bind_tools(self, tools, **kwargs):
        names = tuple((t.get("name") or t.get("function", {}).get("name")) if isinstance(t, dict)
                      else getattr(t, "name", None) or getattr(t, "__name__", "") for t in tools)
        return Gateway(self.replies, self.hold, names, self.shared, self.exclusive)

    def invoke(self, messages, *args, **kwargs):
        if self.exclusive and not self.shared.lock.acquire(blocking=False):
            with self.shared.count:
                self.shared.refused += 1
            raise BUSY
        try:
            time.sleep(self.hold)
            with self.shared.count:
                self.shared.calls += 1
                return self.replies(self.tools) if callable(self.replies) else self.replies.pop(0)
        finally:
            if self.exclusive:
                self.shared.lock.release()


def test_a_call_that_finds_the_gateway_busy_goes_to_gemini_without_trying_it():
    gate = threading.BoundedSemaphore(1)
    gateway = Gateway([AIMessage("gateway")], hold=0.2)
    gemini = ScriptedLLM([AIMessage("gemini")])
    chat = FallbackChat(gateway, gemini, DEEPSEEK, GEMINI, gate=gate)
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(chat.invoke, ["a"])
        time.sleep(0.05)
        second = pool.submit(chat.invoke, ["b"])
        answers = {first.result().content, second.result().content}
    assert answers == {"gateway", "gemini"} and gateway.refused == 0
    reasons = [s.get("fallback_from", {}).get("reason") for s in chat.served]
    assert "concurrency_limit" in reasons


def test_without_gemini_a_busy_gateway_is_waited_for_not_failed():
    gate = threading.BoundedSemaphore(1)
    gateway = Gateway([AIMessage("satu"), AIMessage("dua")], hold=0.1)
    chat = GatedChat(gateway, gate, timeout=5)
    with ThreadPoolExecutor(2) as pool:
        answers = sorted(f.result().content for f in [pool.submit(chat.invoke, ["a"]), pool.submit(chat.invoke, ["b"])])
    assert answers == ["dua", "satu"] and gateway.refused == 0


def _world():
    from evals.agent.compliance import Lot, Scenario, build_world

    world = build_world(Scenario("c", "concurrency", "", (Lot("a"),)))
    return world, world.add_event("m1", "mandate_approved", created_at=NOW)


def test_two_buyers_turns_and_a_draft_at_once_all_succeed():
    """The worker runs one turn at a time per process, but a second API process's worker
    and a buyer's mandate draft can overlap it. One gate per process, Gemini for the overflow."""
    gate = threading.BoundedSemaphore(1)
    finish = call("finish_turn", {"action": "wait", "message_to_user": "Belum ada lot.", "wait_reason": "Menunggu lot."})
    draft = {"species_id": "species_nila", "target_kg": 10, "max_price_per_kg": 40000,
             "budget_total": 400000, "deadline": "2026-12-25T12:00:00+07:00", "allow_substitutes": False}
    drafted = AIMessage("", tool_calls=[{"name": "submit_mandate_draft", "args": draft, "id": "d"}])
    def answer(tools):
        return drafted if "submit_mandate_draft" in tools else reply(finish)

    # Gemini serves calls in parallel; only the gateway refuses an overlapping one.
    gateway, gemini = Gateway(answer, hold=0.15), Gateway(answer, hold=0.01, exclusive=False)
    chat = FallbackChat(gateway, gemini, DEEPSEEK, GEMINI, gate=gate)
    worlds = [_world(), _world()]
    species = [SimpleNamespace(id="species_nila", common_name_id="Nila", normalized_label="nila")]
    with ThreadPoolExecutor(3) as pool:
        turns = [pool.submit(run_event, w, SETTINGS, e, lambda run_id: (chat, dict(DEEPSEEK)), now=lambda: NOW)
                 for w, e in worlds]
        mandate = pool.submit(draft_mandate, chat, "nila 10 kg", species, NOW)
        outcomes = [t.result() for t in turns]
        assert mandate.result()["fields"]["species_id"] == "species_nila"
    assert [o.status for o in outcomes] == ["completed", "completed"]
    assert gateway.refused == 0 and gemini.refused == 0
    assert gateway.calls + gemini.calls == 3


# --- cards on Gemini -------------------------------------------------------------------

def test_cards_can_run_on_gemini_while_the_agent_stays_on_the_gateway(env):  # noqa: F811
    settings = env(PELAGIS_CARD_PROVIDER="gemini", GEMINI_API_KEY="g", PELAGIS_LLM_API_KEY="a",
                   PELAGIS_LLM_BASE_URL="https://gw.invalid/v1", PELAGIS_LLM_MODEL="deepseek-v4.1-flash-1214")
    card = make_card_llm(settings, "pelagis-card-1")
    assert card.model_name == "gemini-3.5-flash-lite"
    assert card.openai_api_base.startswith("https://generativelanguage.googleapis.com")
    assert card.openai_api_key.get_secret_value() == "g" and card.max_retries == 2
    agent = make_agent_llm(settings)
    assert agent.model_name == "deepseek-v4.1-flash-1214"


def test_gemini_is_the_default_card_provider_and_needs_its_key(env):  # noqa: F811
    assert MainSettings(database_url="postgresql://unused").card_provider == "gemini"
    assert make_card_llm(env(), None) is None  # no GEMINI_API_KEY: the reference-notes card
    custom = make_card_llm(env(GEMINI_API_KEY="g", PELAGIS_CARD_GEMINI_MODEL="gemini-x"), None)
    assert custom.model_name == "gemini-x"


# --- the gateway's queue: 5 slots, then a queue of up to 60 s -------------------------------

from evals.tests.unit.test_llm_fallback import TIMEOUT  # noqa: E402


def test_the_defaults_leave_one_gateway_slot_spare_and_stop_waiting_after_25_seconds():
    settings = MainSettings(database_url="postgresql://unused")
    assert (settings.llm_max_concurrency, settings.llm_timeout_seconds) == (4, 25.0)


def test_a_gateway_call_stuck_in_the_queue_goes_to_gemini_at_once():
    gateway = ScriptedLLM([TIMEOUT, AIMessage("tidak dipakai")])
    chat = FallbackChat(gateway, ScriptedLLM([AIMessage("dari gemini")]), DEEPSEEK, GEMINI, retries=2,
                        sleep=lambda s: pytest.fail("waited"), timeout_reason="queue_timeout")
    answer = chat.invoke(["x"])
    assert answer.content == "dari gemini" and len(gateway.seen) == 1
    assert answer.response_metadata[SERVED_KEY]["fallback_from"]["reason"] == "queue_timeout"


def test_the_gateway_client_times_out_per_call_and_names_it_a_queue_timeout(env):  # noqa: F811
    llm = make_agent_llm(env(GEMINI_API_KEY="g", PELAGIS_LLM_API_KEY="a", PELAGIS_LLM_BASE_URL="https://gw.invalid/v1",
                             PELAGIS_LLM_MODEL="deepseek-v4.1-flash-1214"))
    assert llm.primary.request_timeout == 25.0 and llm.timeout_reason == "queue_timeout"
    assert llm.gate._value == 4


def test_a_queue_timeout_in_a_turn_is_logged_in_the_step(repo):  # noqa: F811
    finish = call("finish_turn", {"action": "wait", "message_to_user": "Belum ada lot.", "wait_reason": "Di atas batas."})
    chat = FallbackChat(ScriptedLLM([TIMEOUT]), ScriptedLLM([reply(finish)]), DEEPSEEK, GEMINI,
                        timeout_reason="queue_timeout")
    outcome = run_event(repo, SETTINGS, _event(repo), lambda run_id: (chat, dict(DEEPSEEK)), now=lambda: NOW)
    [model] = [s for s in repo.steps([outcome.run_id])[outcome.run_id] if s.kind == "model_call"]
    assert model.result["served_by"]["fallback_from"]["reason"] == "queue_timeout"


# --- a gateway that refuses the connection --------------------------------------------------

def test_a_refused_connection_goes_to_gemini():
    refused = openai.APIConnectionError(request=_REQUEST)
    assert fallback_reason(refused) == "unreachable"
    assert fallback_reason(openai.APITimeoutError(request=_REQUEST)) == "timeout"  # a subclass, still a timeout
    chat = FallbackChat(ScriptedLLM([refused, refused, refused]), ScriptedLLM([AIMessage("dari gemini")]), DEEPSEEK,
                        GEMINI, retries=2, sleep=lambda s: None)
    answer = chat.invoke(["x"])
    assert answer.content == "dari gemini"
    assert answer.response_metadata[SERVED_KEY]["fallback_from"]["reason"] == "unreachable"
