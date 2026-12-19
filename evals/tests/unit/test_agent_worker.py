"""Worker ticks on the in-memory store: one turn per mandate for its whole
backlog, newest event drives the gate, busy mandates are released not lost,
poisoned events are set aside, expiries happen on every tick."""

from dataclasses import replace
from datetime import timedelta

import pytest
from langchain_core.messages import AIMessage

from apps.main_api.agent.worker import MAX_ATTEMPTS, tick
from evals.agent_fakes import InMemoryAgentRepository
from evals.tests.unit.test_agent_core import NOW, SETTINGS, SPECIES, _lot, _mandate
from evals.tests.unit.test_agent_runner import ScriptedLLM, factory

pytestmark = pytest.mark.unit


def _finish(action="wait", message="Belum ada lot yang cocok."):
    return AIMessage(content="", tool_calls=[{"name": "finish_turn", "id": "f",
                                              "args": {"action": action, "message_to_user": message,
                                                       "wait_reason": "Lot tersisa di atas median."}}])


@pytest.fixture
def repo():
    repo = InMemoryAgentRepository(SPECIES, start=NOW)
    repo.create_mandate(_mandate())
    repo.add_lot(_lot("a", kg="20"))
    return repo


def _clock():
    return lambda: NOW + timedelta(minutes=1)


def test_one_turn_answers_the_whole_backlog(repo):
    repo.add_event("m1", "mandate_approved", created_at=NOW)
    repo.add_event("m1", "new_lot", {"lot_ids": ["a"]}, created_at=NOW + timedelta(seconds=5))
    repo.add_event("m1", "new_lot", {"lot_ids": ["b"]}, created_at=NOW + timedelta(seconds=9))
    llm = ScriptedLLM([_finish()])
    report = tick(repo, SETTINGS, factory(llm), _clock())
    [outcome] = report.outcomes
    assert outcome.terminal_action == "wait"
    [run] = repo.runs("m1")
    newest = repo.events("m1")[-1]
    assert run.event_id == newest.id
    context = llm.seen[0][1].content
    assert '"earlier_events"' in context and '"mandate_approved"' in context
    assert all(e.processed_at is not None for e in repo.events("m1"))
    assert tick(repo, SETTINGS, factory(ScriptedLLM([])), _clock()).outcomes == []  # nothing left


def test_mandates_are_processed_separately(repo):
    repo.create_mandate(replace(_mandate(), id="m2"))
    repo.add_event("m1", "mandate_approved", created_at=NOW)
    repo.add_event("m2", "mandate_approved", created_at=NOW)
    report = tick(repo, SETTINGS, factory(ScriptedLLM([_finish(), _finish()])), _clock())
    assert sorted(o.status for o in report.outcomes) == ["completed", "completed"]
    assert len(repo.runs("m1")) == len(repo.runs("m2")) == 1


def test_a_busy_mandate_is_released_not_lost(repo):
    repo.record_run("m1", None, "running", {})  # another worker's turn, still in progress
    event = repo.add_event("m1", "new_lot", {"lot_ids": ["a"]}, created_at=NOW)
    report = tick(repo, SETTINGS, factory(ScriptedLLM([])), _clock())
    assert report.released == 1
    current = repo.get_event(event.id)
    assert current.processed_at is None and current.claimed_at is None and current.attempts == 0


def test_a_leased_mandate_is_skipped_by_another_worker(repo):
    repo.add_event("m1", "new_lot", {"lot_ids": ["a"]}, created_at=NOW)
    first = repo.claim_events(NOW, 360)
    repo.add_event("m1", "outbid", {"lot_id": "a"}, created_at=NOW + timedelta(seconds=1))
    assert len(first) == 1 and repo.claim_events(NOW + timedelta(seconds=2), 360) == []
    # The lease expires (a crashed worker): both events are claimable again.
    [again] = repo.claim_events(NOW + timedelta(minutes=7), 360)
    assert [e.type for e in again] == ["new_lot", "outbid"]


def test_a_crashing_event_is_retried_then_set_aside(repo, monkeypatch):
    import apps.main_api.agent.worker as worker

    def boom(*args, **kwargs):
        raise RuntimeError("database went away")

    monkeypatch.setattr(worker, "run_event", boom)
    event = repo.add_event("m1", "new_lot", {"lot_ids": ["a"]}, created_at=NOW)
    for attempt in range(MAX_ATTEMPTS):
        later = NOW + timedelta(minutes=7 * attempt)
        assert tick(repo, SETTINGS, factory(ScriptedLLM([])), lambda: later).crashed == 1
    assert repo.get_event(event.id).attempts == MAX_ATTEMPTS
    tick(repo, SETTINGS, factory(ScriptedLLM([])), lambda: NOW + timedelta(minutes=30))
    assert repo.get_event(event.id).processed_at is not None


def test_a_failed_gate_still_consumes_the_events(repo):
    repo.set_mandate_status("m1", "paused")
    repo.add_event("m1", "outbid", {"lot_id": "a"}, created_at=NOW)
    [outcome] = tick(repo, SETTINGS, factory(ScriptedLLM([])), _clock()).outcomes
    assert outcome.gate_failed == "mandate_active"
    assert repo.events("m1")[0].processed_at is not None


def test_each_tick_expires_proposals_and_mandates(repo):
    from apps.main_api.agent.tools import ToolContext, call_tool
    from apps.main_api.agent.write_tools import AGENT_TOOLS

    ctx = ToolContext(repo=repo, mandate=repo.get_mandate("m1"), now=NOW)
    pid = call_tool(ctx, AGENT_TOOLS, "propose_bid",
                    {"lot_id": "a", "price_per_kg": 70000, "reason": "Cocok."})["data"]["proposal_id"]
    report = tick(repo, SETTINGS, factory(ScriptedLLM([])), lambda: NOW + timedelta(days=10))
    assert report.expired_proposals == 1 and repo.get_proposal(pid).status == "expired"
    assert report.expired_mandates == ["m1"] and repo.get_mandate("m1").status == "expired"


# --- liveness: outages, delays ---------------------------------------------------

def test_a_model_outage_is_retried_not_dropped(repo):
    event = repo.add_event("m1", "mandate_approved", created_at=NOW)
    llm = ScriptedLLM([RuntimeError("503 Service Unavailable"), _finish()])
    [failed] = tick(repo, SETTINGS, factory(llm), lambda: NOW + timedelta(minutes=1)).outcomes
    assert failed.status == "failed"
    assert repo.get_event(event.id).processed_at is None  # kept for a retry
    assert tick(repo, SETTINGS, factory(llm), lambda: NOW + timedelta(minutes=1, seconds=20)).outcomes == []
    [retried] = tick(repo, SETTINGS, factory(llm), lambda: NOW + timedelta(minutes=5)).outcomes
    assert retried.status == "completed" and retried.terminal_action == "wait"
    assert repo.get_event(event.id).processed_at is not None


def test_after_the_last_failed_attempt_the_buyer_is_told(repo):
    from apps.main_api.agent.worker import RUN_FAILED_MESSAGE
    from evals.tests.unit.test_agent_push import FakeSender, _subscribe

    _subscribe(repo)
    sender = FakeSender()
    event = repo.add_event("m1", "mandate_approved", created_at=NOW)
    llm = ScriptedLLM([RuntimeError("503")] * MAX_ATTEMPTS)
    statuses = []
    for minute in range(1, 60):
        report = tick(repo, SETTINGS, factory(llm), lambda: NOW + timedelta(minutes=minute), sender=sender)
        statuses += [o.status for o in report.outcomes]
    assert statuses == ["failed"] * MAX_ATTEMPTS
    assert repo.get_event(event.id).processed_at is not None
    last = repo.runs("m1")[-1]
    assert last.status == "failed" and last.message_to_user == RUN_FAILED_MESSAGE
    assert [payload["body"] for _, payload in sender.sent] == [RUN_FAILED_MESSAGE]


def test_a_delayed_event_still_runs_against_current_state(repo):
    # Thirty mandates matched one lot: this one waited 15 minutes in the queue.
    repo.add_event("m1", "new_lot", {"lot_ids": ["a"]}, created_at=NOW)
    llm = ScriptedLLM([_finish()])
    [outcome] = tick(repo, SETTINGS, factory(llm), lambda: NOW + timedelta(minutes=15)).outcomes
    assert outcome.status == "completed"
    assert '"delayed_minutes": 15' in llm.seen[0][1].content


def test_a_crashed_event_gets_its_third_attempt_through_the_real_gate(repo, monkeypatch):
    event = repo.add_event("m1", "new_lot", {"lot_ids": ["a"]}, created_at=NOW)
    real_finish, crashes = repo.finish_run, []

    def flaky_finish(run_id, status, **fields):
        if len(crashes) < 2:
            crashes.append(run_id)
            raise RuntimeError("database went away")
        return real_finish(run_id, status, **fields)

    monkeypatch.setattr(repo, "finish_run", flaky_finish)
    llm = ScriptedLLM([_finish(), _finish(), _finish()])
    reports = [tick(repo, SETTINGS, factory(llm), lambda: NOW + timedelta(minutes=m)) for m in (1, 8, 15)]
    assert [r.crashed for r in reports] == [1, 1, 0]
    [outcome] = reports[-1].outcomes
    assert outcome.status == "completed" and outcome.gate_failed is None
    assert repo.get_event(event.id).processed_at is not None
