"""Pre-model gate (spec section 6): decides, without calling the model, whether
an event may start an agent run.

Checks run in order; the first failure records a `skipped_by_gate` run and
the model is not called. Two checks also move the mandate: past its deadline
it becomes `expired`, with nothing left to buy it becomes `completed`.

An event's age no longer stops a run. A busy queue, a lease wait or a retry
after a model outage can delay an event by many minutes, and the turn reads
current lots, bids and status through its tools anyway. The age is recorded
(`event_age`, marked delayed past `agent_event_max_age_seconds`) and the
runner tells the model the event waited, so it checks before acting.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from apps.main_api.agent.accounting import mandate_status
from apps.main_api.agent.records import EventRecord, RunRecord


@dataclass(frozen=True)
class GateOutcome:
    passed: bool
    run: RunRecord
    result: dict

    @property
    def failed_check(self) -> str | None:
        return self.result.get("failed")


def event_delay_threshold(settings) -> timedelta:
    """Past this age an event is marked delayed (it still runs)."""
    return timedelta(seconds=getattr(settings, "agent_event_max_age_seconds", 600))


def run_gate(repo, settings, event: EventRecord, now: datetime) -> GateOutcome:
    """Evaluate the gate for one event. Always records a run: `running` when
    the gate passes (the caller then runs the model), `skipped_by_gate` otherwise."""
    checks: list[dict] = []

    def check(name: str, ok: bool, detail: str = "") -> bool:
        checks.append({"check": name, "ok": ok, **({"detail": detail} if detail else {})})
        return ok

    def skip(name: str) -> GateOutcome:
        result = {"passed": False, "failed": name, "checks": checks}
        return GateOutcome(False, repo.record_run(event.mandate_id, event.id, "skipped_by_gate", result), result)

    if not check("kill_switch", bool(getattr(settings, "agent_enabled", False)),
                 "" if getattr(settings, "agent_enabled", False) else "PELAGIS_AGENT_ENABLED is off"):
        return skip("kill_switch")

    mandate = repo.get_mandate(event.mandate_id)
    if not check("mandate_active", mandate is not None and mandate.status == "active",
                 "mandate not found" if mandate is None else f"status is {mandate.status}"):
        return skip("mandate_active")

    status = mandate_status(
        mandate, repo.touched_lots(mandate.id, mandate.buyer_id), repo.proposals(mandate.id),
        repo.count_counted_runs(mandate.id), now,
    )
    if not check("deadline", now < mandate.deadline, f"deadline {mandate.deadline.isoformat()}"):
        ended = "completed" if status.kg_won >= mandate.target_kg else "expired"
        repo.set_mandate_status(mandate.id, ended, expected=("active",))
        return skip("deadline")
    if not check("remaining_kg", status.remaining_kg > 0, f"remaining_kg {status.remaining_kg}"):
        # Completed only once the target is won. Leading lots can be outbid
        # and pending proposals rejected, and the events that report that
        # (outbid, proposal_rejected) must still get through this gate.
        if status.kg_won >= mandate.target_kg:
            repo.set_mandate_status(mandate.id, "completed", expected=("active",))
        return skip("remaining_kg")

    if not check("budget_remaining", status.budget_remaining > 0, f"budget_remaining {status.budget_remaining}"):
        return skip("budget_remaining")

    if not check("max_turns", status.turns_left > 0, f"turns_left {status.turns_left} of {mandate.max_turns}"):
        return skip("max_turns")

    age = now - event.created_at
    delayed = ", delayed" if age > event_delay_threshold(settings) else ""
    check("event_age", True, f"event age {int(age.total_seconds())}s{delayed}")

    timeout = timedelta(seconds=getattr(settings, "agent_run_timeout_seconds", 300))
    reaped = repo.reap_stale_runs(mandate.id, now - timeout)
    checks.append({"check": "single_run", "ok": True, **({"detail": f"reaped {reaped} stale run(s)"} if reaped else {})})
    result = {"passed": True, "failed": None, "checks": checks, "status": status.as_dict()}
    run = repo.try_start_run(mandate.id, event.id, result)
    if run is None:
        checks[-1] = {"check": "single_run", "ok": False, "detail": "another run is in progress"}
        result = {"passed": False, "failed": "single_run", "checks": checks}
        return GateOutcome(False, repo.record_run(mandate.id, event.id, "skipped_by_gate", result), result)
    return GateOutcome(True, run, result)
