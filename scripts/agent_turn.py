"""Run one agent turn against the database and print what happened.

Development tool until the worker exists (Phase 2): writes an event for a
mandate, runs the turn through the same runner the worker will use, marks the
event processed, and prints the gate result, every step, per-call latency,
proposals, tokens and cost. The provider comes from env (agent/llm.py).

    PELAGIS_AGENT_ENABLED=1 python -m scripts.agent_turn --demo-mandate
    PELAGIS_AGENT_ENABLED=1 python -m scripts.agent_turn --mandate <id> --event outbid --lot <lot_id>

--demo-mandate creates (or reuses) an active Tenggiri mandate for the demo
buyer, over the lots from scripts/seed_agent_demo.py. The kill switch is
respected: without PELAGIS_AGENT_ENABLED=1 the gate skips the turn.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from apps.main_api.agent.records import MandateRecord
from apps.main_api.agent.runner import default_llm_factory, run_event
from apps.main_api.config import MainSettings
from apps.main_api.db.agent_repository import SqlAgentRepository
from apps.main_api.db.session import session_factory

DEMO_MANDATE_ID = "demo_agent_mandate_dewi"
EVENT_TYPES = ("mandate_approved", "mandate_resumed", "outbid", "new_lot", "proposal_rejected", "recheck_failed")


def _demo_mandate(repo, substitutes: bool) -> MandateRecord:
    existing = repo.get_mandate(DEMO_MANDATE_ID)
    if existing is not None:
        if existing.status != "active":
            repo.set_mandate_status(DEMO_MANDATE_ID, "active")
        return repo.get_mandate(DEMO_MANDATE_ID)
    now = datetime.now(timezone.utc)
    return repo.create_mandate(MandateRecord(
        id=DEMO_MANDATE_ID, buyer_id="buyer_dewi", species_id="species_tenggiri",
        instruction_text="Butuh 50 kg tenggiri untuk bakso minggu ini, maksimal Rp85.000/kg, anggaran Rp4 juta.",
        target_kg=Decimal("50"), max_price_per_kg=Decimal("85000"), budget_total=Decimal("4000000"),
        deadline=now + timedelta(days=3), status="active", allow_substitutes=substitutes, approved_at=now,
    ))


def main() -> int:
    parser = argparse.ArgumentParser()
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--mandate", help="an existing mandate id")
    target.add_argument("--demo-mandate", action="store_true", help=f"create or reuse {DEMO_MANDATE_ID}")
    parser.add_argument("--substitutes", action="store_true", help="with --demo-mandate on creation: allow substitutes")
    parser.add_argument("--event", choices=EVENT_TYPES, default="mandate_approved")
    parser.add_argument("--lot", help="lot id for the event payload (outbid, new_lot)")
    args = parser.parse_args()

    settings = MainSettings()
    repo = SqlAgentRepository(session_factory(settings))
    mandate = _demo_mandate(repo, args.substitutes) if args.demo_mandate else repo.get_mandate(args.mandate)
    if mandate is None:
        print(f"no mandate {args.mandate}", file=sys.stderr)
        return 2
    event = repo.add_event(mandate.id, args.event, {"lot_id": args.lot} if args.lot else {})
    outcome = run_event(repo, settings, event, default_llm_factory(settings))
    repo.mark_event_processed(event.id)

    run = next(r for r in repo.runs(mandate.id) if r.id == outcome.run_id)
    steps = repo.steps([run.id])[run.id]
    print(f"mandate {mandate.id}  event {event.type}  run {run.id}")
    print(f"gate: {'passed' if run.gate_result.get('passed') else 'FAILED at ' + str(run.gate_result.get('failed'))}")
    if outcome.status == "skipped_by_gate":
        if outcome.gate_failed == "kill_switch":
            print("the kill switch is off: run with PELAGIS_AGENT_ENABLED=1")
        return 1
    print(f"model: {run.model}")
    for step in steps:
        if step.kind == "model_call":
            calls = ", ".join(c["name"] for c in (step.result or {}).get("tool_calls", [])) or "(no tool calls)"
            note = (step.result or {}).get("error", "")
            print(f"  [{step.step_index:2}] model  {step.latency_ms:>6} ms  -> {calls} {note}")
        elif step.kind == "tool_call":
            detail = step.rejection_code or "ok"
            print(f"  [{step.step_index:2}] tool   {step.tool_name}({json.dumps(step.args, ensure_ascii=False)[:90]}) -> {detail}")
        else:
            hit = step.result or {}
            print(f"  [{step.step_index:2}] screen {hit.get('source')} {hit.get('rules')} -> {step.rejection_code}")
    for proposal in [p for p in repo.proposals(mandate.id) if p.id in outcome.proposal_ids]:
        print(f"proposal {proposal.kind} lot={proposal.lot_id} {proposal.quantity_kg} kg x Rp{proposal.price_per_kg} "
              f"= Rp{proposal.total}  [{proposal.evidence['benchmark']['source'] if proposal.evidence and 'benchmark' in proposal.evidence else ''}]")
        print(f"  reason: {proposal.reason}")
    calls_ms = outcome.model_calls_ms
    print(f"terminal: {outcome.terminal_action}  status: {outcome.status}")
    print(f"message_to_user: {outcome.message_to_user}")
    if outcome.error:
        print(f"error: {outcome.error}")
    if calls_ms:
        print(f"model calls: {len(calls_ms)}  per call ms: {calls_ms}  mean {sum(calls_ms) // len(calls_ms)} ms")
    print(f"tokens in/out: {outcome.input_tokens}/{outcome.output_tokens}  "
          f"cost: {'unknown (no list price)' if outcome.cost_usd is None else f'${outcome.cost_usd}'}  "
          f"run wall time: {outcome.latency_ms} ms")
    return 0 if outcome.status == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
