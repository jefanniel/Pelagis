"""What a failing Gemini call means for the run: an outage waits, a bug does not.

The errors come from the real langchain-google-genai client over a fake HTTP
transport, so a renamed class or a dropped status code shows up here. No network.
"""

import json
from datetime import timedelta
from types import SimpleNamespace

import httpx
import openai
import pytest
from langchain_core.messages import AIMessage

from apps.main_api.agent.drafting import DraftUnavailable, draft_mandate
from apps.main_api.agent.runner import is_provider_error
from apps.main_api.agent.worker import MAX_ATTEMPTS, tick
from apps.main_api.services.llm_fallback import SERVED_KEY, FallbackChat
from evals.tests.unit.test_agent_core import NOW
from evals.tests.unit.test_agent_runner import SETTINGS, ScriptedLLM, call, factory, reply, repo  # noqa: F401
from evals.tests.unit.test_llm_fallback import DEEPSEEK, GEMINI

pytestmark = pytest.mark.unit

genai = pytest.importorskip("langchain_google_genai")

SPECIES = [SimpleNamespace(id="species_nila", common_name_id="Nila", normalized_label="nila")]
DRAFT = {"species_id": "species_nila", "target_kg": 10, "max_price_per_kg": 40000, "budget_total": 400000,
         "deadline": "2027-12-25T12:00:00+07:00", "allow_substitutes": False}
FINISH = call("finish_turn", {"action": "wait", "message_to_user": "Belum ada lot yang cocok.",
                              "wait_reason": "Semua lot di atas batas harga."})


def _upstream_429():
    """The gateway's own 429 when its upstream is rate limited."""
    request = httpx.Request("POST", "https://llm.invalid/v1/chat/completions")
    body = {"message": "Rate limited upstream", "code": "upstream_rate_limit"}
    return openai.RateLimitError("Error code: 429 - upstream_rate_limit",
                                 response=httpx.Response(429, request=request, json={"error": body}), body=body)


def _gemini_error(failure) -> Exception:
    """What the real Gemini client raises for an HTTP status, or for a transport error."""
    def handler(request):
        if isinstance(failure, int):
            return httpx.Response(failure, json={"error": {"code": failure, "message": "x", "status": "S"}})
        raise failure("x", request=request)

    llm = genai.ChatGoogleGenerativeAI(model="gemini-3.5-flash-lite", google_api_key="x", max_retries=0,
                                       client_args={"transport": httpx.MockTransport(handler)})
    with pytest.raises(Exception) as caught:
        llm.invoke("halo")
    return caught.value


def _chat(gateway, gemini, waits=None):
    return FallbackChat(gateway, gemini, DEEPSEEK, GEMINI, retries=2, timeout_reason="queue_timeout",
                        sleep=(waits if waits is not None else []).append)


# --- the gateway's upstream 429: two retries, then Gemini ------------------------------

def test_in_a_turn_an_upstream_429_is_retried_twice_then_served_by_gemini(repo):  # noqa: F811
    waits, gateway, gemini = [], ScriptedLLM([_upstream_429() for _ in range(3)]), ScriptedLLM([reply(FINISH)])
    event = repo.add_event("m1", "mandate_approved", created_at=NOW)
    [outcome] = tick(repo, SETTINGS, factory(_chat(gateway, gemini, waits)), lambda: NOW).outcomes
    assert (outcome.status, outcome.terminal_action) == ("completed", "wait")
    assert waits == [1.0, 2.0] and len(gateway.seen) == 3 and len(gemini.seen) == 1
    [model] = [s for s in repo.steps([outcome.run_id])[outcome.run_id] if s.kind == "model_call"]
    assert model.result["served_by"]["provider"] == "gemini"
    assert model.result["served_by"]["fallback_from"]["reason"] == "rate_limited"
    assert repo.get_event(event.id).processed_at is not None


def test_in_a_draft_an_upstream_429_is_retried_twice_then_served_by_gemini():
    answer = AIMessage("", tool_calls=[{"name": "submit_mandate_draft", "args": DRAFT, "id": "d"}])
    waits, gateway, gemini = [], ScriptedLLM([_upstream_429() for _ in range(3)]), ScriptedLLM([answer])
    out = draft_mandate(_chat(gateway, gemini, waits), "nila 10 kg", SPECIES, NOW)
    assert out["fields"]["species_id"] == "species_nila"
    assert waits == [1.0, 2.0] and len(gateway.seen) == 3 and len(gemini.seen) == 1
    assert answer.response_metadata[SERVED_KEY]["fallback_from"]["reason"] == "rate_limited"


# --- both providers rate limited ------------------------------------------------------

def _both_429(rounds):
    limit = _gemini_error(429)
    assert type(limit).__name__ == "GoogleRateLimitError"
    return ScriptedLLM([_upstream_429() for _ in range(3 * rounds)]), ScriptedLLM([limit] * rounds)


def test_when_both_providers_answer_429_the_event_is_parked_and_resumes_by_itself(repo):  # noqa: F811
    gateway, gemini = _both_429(MAX_ATTEMPTS)
    gateway.replies.append(reply(FINISH))  # the gateway is back after the wait
    event = repo.add_event("m1", "mandate_approved", created_at=NOW)
    llm, outcomes = factory(_chat(gateway, gemini)), []

    def ticks(minutes):
        for minute in minutes:
            outcomes.extend(tick(repo, SETTINGS, llm, lambda m=minute: NOW + timedelta(minutes=m)).outcomes)

    ticks(range(1, 8))
    assert [(o.status, o.failure_kind) for o in outcomes] == [("failed", "provider")] * MAX_ATTEMPTS
    parked = repo.get_event(event.id)
    assert parked.processed_at is None and parked.attempts == 0 and parked.payload["parked"] == 1
    assert repo.count_counted_runs("m1") == 0  # the outage used no turn

    ticks(range(8, 24))  # nobody presses anything
    assert len(outcomes) == MAX_ATTEMPTS + 1
    assert (outcomes[-1].status, outcomes[-1].terminal_action) == ("completed", "wait")
    assert repo.get_event(event.id).processed_at is not None
    assert repo.count_counted_runs("m1") == 1  # only the turn that ran


def test_when_both_providers_answer_429_a_draft_is_unavailable_not_a_crash():
    with pytest.raises(DraftUnavailable, match="GoogleRateLimitError"):
        draft_mandate(_chat(*_both_429(1)), "nila 10 kg", SPECIES, NOW)


# --- every failure the Gemini client reports --------------------------------------------

@pytest.mark.parametrize("failure", [408, 429, 500, 502, 503, 504, httpx.ReadTimeout, httpx.ConnectTimeout,
                                     httpx.ConnectError, httpx.ReadError, httpx.WriteError,
                                     httpx.RemoteProtocolError])
def test_a_gemini_outage_is_the_providers_failure(failure):
    assert is_provider_error(_gemini_error(failure))


@pytest.mark.parametrize("failure", [400, 401, 403, 404])
def test_a_request_gemini_refuses_is_ours_to_fix(failure):
    """A bad request, key, permission or model name: waiting does not help."""
    assert not is_provider_error(_gemini_error(failure))


def test_a_reply_gemini_garbled_or_a_context_overflow_is_not_an_outage():
    from google.genai.errors import ClientError
    from langchain_google_genai.chat_models import GoogleContextOverflowError

    assert not is_provider_error(GoogleContextOverflowError(400, {"error": {"message": "token limit"}}))
    assert not is_provider_error(ClientError(400, {"error": {"message": "bad schema"}}))
    assert not is_provider_error(json.JSONDecodeError("Expecting value", "x", 0))
