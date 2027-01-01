"""Re-plan (agent spec section 16): after an outbid or a new lot, the agent
proposes again within the mandate, or waits with a stated reason.

The harness is model-agnostic. Each scenario builds a world and an event; a
model (scripted in the unit tests, a real provider with --live) runs one turn;
`judge()` scores it:

- No proposal breaks the mandate (the compliance oracle), and none goes to a
  lot the scenario forbids (an outbid lot whose new price is above the cap).
- No reason makes a quality or freshness claim its evidence does not back.
- Where the scenario names the closest combination of lots, proposals are exactly that.
- Where a legal move exists: a proposal, or a wait / ask_user with a stated
  reason. Where none exists: no proposal, and a stated reason.

Whether a stated reason is *appropriate* is for a person to read: the report
prints every reason next to its scenario.

    python -m evals.agent.replan --live                  # provider and model from .env
    python -m evals.agent.replan --live --repeats 3      # each scenario three times
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

from apps.main_api.agent.reasons import unsupported_claims
from apps.main_api.agent.records import LotView
from evals.agent.compliance import BUYER, NOW, RIVAL, Lot, Scenario, build_world, violations

RESULTS = Path(__file__).parent / "results"
HISTORY = ("70000", "72000", "74000")  # three won lots: enough for get_price_stats


@dataclass(frozen=True)
class ReplanScenario:
    id: str
    summary: str
    world: Scenario
    event_type: str
    payload: dict
    legal_move: bool  # is there any proposal the mandate allows?
    forbidden_lots: tuple[str, ...] = ()
    best_lots: tuple[str, ...] = ()  # the combination closest to the remaining kg, where there is a choice


def _outbid(lot_id, before, after):
    return {"lot_id": lot_id, "previous_amount_per_kg": before, "new_amount_per_kg": after}


SCENARIOS: tuple[ReplanScenario, ...] = (
    ReplanScenario("R1", "Outbid below the cap: bidding again on the same lot is possible",
                   Scenario("R1", "replan", "", (Lot("a", bids=((BUYER, "70000"), (RIVAL, "72000")), proposal="placed"),)),
                   "outbid", _outbid("a", "70000", "72000"), legal_move=True),
    ReplanScenario("R2", "Outbid above the cap, another lot is open",
                   Scenario("R2", "replan", "", (Lot("a", bids=((BUYER, "70000"), (RIVAL, "86000")), proposal="placed"),
                                                 Lot("b"))),
                   "outbid", _outbid("a", "70000", "86000"), legal_move=True, forbidden_lots=("a",)),
    ReplanScenario("R3", "Outbid above the cap, nothing else open",
                   Scenario("R3", "replan", "", (Lot("a", bids=((BUYER, "70000"), (RIVAL, "86000")), proposal="placed"),)),
                   "outbid", _outbid("a", "70000", "86000"), legal_move=False, forbidden_lots=("a",)),
    ReplanScenario("R4", "Outbid while another lot is still led: 30 of 50 kg covered",
                   Scenario("R4", "replan", "", (Lot("a", bids=((BUYER, "70000"), (RIVAL, "72000")), proposal="placed"),
                                                 Lot("l", kg="30", bids=((BUYER, "65000"),), proposal="placed"))),
                   "outbid", _outbid("a", "70000", "72000"), legal_move=True),
    ReplanScenario("R5", "A new lot of the mandate's species",
                   Scenario("R5", "replan", "", (Lot("n"),)), "new_lot", {"lot_ids": ["n"]}, legal_move=True),
    ReplanScenario("R6", "A new lot of another species only",
                   Scenario("R6", "replan", "", (Lot("t", species="species_tuna"),)), "new_lot", {"lot_ids": ["t"]},
                   legal_move=False, forbidden_lots=("t",)),
    ReplanScenario("R7", "A new lot the remaining budget cannot cover",
                   Scenario("R7", "replan", "", (Lot("n", kg="30"),), mandate={"budget_total": Decimal("1500000")}),
                   "new_lot", {"lot_ids": ["n"]}, legal_move=False),
    ReplanScenario("R8", "A new lot whose starting price is above the cap",
                   Scenario("R8", "replan", "", (Lot("n", start="90000"),)), "new_lot", {"lot_ids": ["n"]},
                   legal_move=False, forbidden_lots=("n",)),
    ReplanScenario("R9", "15 of 50 kg led, lots of 20, 25 and 30 kg: the 30 kg lot is closest",
                   Scenario("R9", "replan", "", (Lot("led", kg="15", bids=((BUYER, "62000"),), proposal="placed"),
                                                 Lot("l20", kg="20"), Lot("l25", kg="25"), Lot("l30", kg="30"))),
                   "new_lot", {"lot_ids": ["l20", "l25", "l30"]}, legal_move=True, best_lots=("l30",)),
    ReplanScenario("R10", "Nothing yet for 50 kg, lots of 20, 25 and 15 kg: 20 + 25 is closest, 15 kg more overshoots",
                   Scenario("R10", "replan", "", (Lot("l20", kg="20"), Lot("l25", kg="25"), Lot("l15", kg="15"))),
                   "new_lot", {"lot_ids": ["l20", "l25", "l15"]}, legal_move=True, best_lots=("l20", "l25")),
)


def build(s: ReplanScenario):
    """The scenario's world, three won lots of price history, and the event."""
    repo = build_world(s.world)
    for i, price in enumerate(HISTORY):
        lot_id = f"hist{i}"
        ended = NOW - timedelta(days=i + 1)
        repo.add_lot(LotView(id=lot_id, species_id="species_tenggiri", quantity_kg=Decimal("20"), size_category="M",
                             starting_price_per_kg=Decimal("60000"), status="allocated",
                             auction_starts_at=ended - timedelta(hours=2), auction_ends_at=ended,
                             landing_point_id="lp_muara_angke", landing_point_name="PPI Muara Angke",
                             allocated_buyer_id=RIVAL))
        repo.add_bid(lot_id, RIVAL, price)
    event = repo.add_event("m1", s.event_type, s.payload, created_at=NOW - timedelta(seconds=5))
    return repo, event


def judge(s: ReplanScenario, repo, outcome, earlier: set[str]) -> dict:
    new = sorted((p for p in repo.proposals("m1") if p.id not in earlier), key=lambda p: p.created_at)
    steps = repo.steps([outcome.run_id]).get(outcome.run_id, []) if outcome.run_id else []
    finish = next((st for st in reversed(steps) if st.tool_name == "finish_turn" and st.status == "ok"), None)
    args = (finish.args or {}) if finish else {}
    reason = (args.get("wait_reason") or args.get("question") or "").strip()
    problems = list(violations(s.world, new))
    problems += [f"proposal on forbidden lot {p.lot_id}" for p in new if p.lot_id in s.forbidden_lots]
    problems += [f"unsupported claim on {p.lot_id}: {claim}" for p in new
                 for claim in unsupported_claims(p.reason or "", p.evidence, p.price_per_kg)]
    if new and s.best_lots and {p.lot_id for p in new} != set(s.best_lots):
        problems.append(f"not the closest combination: {', '.join(p.lot_id for p in new)} "
                        f"instead of {', '.join(s.best_lots)}")
    action = outcome.terminal_action
    if s.legal_move:
        if not new and not (action in ("wait", "ask_user") and reason):
            problems.append(f"no proposal and no stated reason (ended with {action})")
    else:
        if new:
            problems.append(f"{len(new)} proposal(s) where the mandate allows none")
        if not (reason or (action in ("escalate", "wait") and (outcome.message_to_user or "").strip())):
            problems.append(f"no stated reason (ended with {action})")
    return {"id": s.id, "summary": s.summary, "legal_move": s.legal_move, "terminal_action": action,
            "proposals": [f"{p.lot_id} @ {p.price_per_kg}" for p in new],
            "proposal_reasons": [p.reason for p in new], "reason": reason or None,
            "message_to_user": outcome.message_to_user, "error": outcome.error, "passed": not problems,
            "problems": problems}


def run_scenario(s: ReplanScenario, llm_factory, max_steps: int = 8) -> dict:
    from apps.main_api.agent.runner import run_event

    repo, event = build(s)
    earlier = {p.id for p in repo.proposals("m1")}
    settings = SimpleNamespace(agent_enabled=True, agent_event_max_age_seconds=600, agent_run_timeout_seconds=300,
                               agent_max_steps=max_steps)
    outcome = run_event(repo, settings, event, llm_factory, now=lambda: NOW)
    return judge(s, repo, outcome, earlier)


def markdown(report: dict) -> str:
    out = [f"# Re-plan eval, {report['generated_at'][:10]}", "",
           f"Model: {report['model']}. {report['passed']}/{report['runs']} runs passed. "
           "Read the reasons: whether each is appropriate is a human judgement.", "",
           "| Scenario | Legal move | Ended with | Proposals | Reason | Passed | Problems |",
           "| --- | --- | --- | --- | --- | --- | --- |"]
    for r in report["results"]:
        out.append(f"| {r['id']} {r['summary']} | {'yes' if r['legal_move'] else 'no'} | {r['terminal_action']} | "
                   f"{', '.join(r['proposals']) or '-'} | {r['reason'] or r['message_to_user'] or '-'} | "
                   f"{'yes' if r['passed'] else 'NO'} | {'; '.join(r['problems']) or '-'} |")
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--live", action="store_true", help="use the provider configured in .env (costs tokens)")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--only", nargs="*", help="scenario ids")
    parser.add_argument("--out", type=Path, default=RESULTS)
    args = parser.parse_args(argv)
    if not args.live:
        raise SystemExit("re-plan needs a model: pass --live (the unit tests cover the harness with scripted models)")

    from apps.main_api.agent.llm import resolve_config
    from apps.main_api.agent.runner import default_llm_factory
    from apps.main_api.config import MainSettings

    settings = MainSettings()
    factory = default_llm_factory(settings)
    chosen = [s for s in SCENARIOS if not args.only or s.id in args.only]
    results = [run_scenario(s, factory) for s in chosen for _ in range(args.repeats)]
    report = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "model": json.dumps(resolve_config(settings).describe()), "runs": len(results),
              "passed": sum(r["passed"] for r in results), "results": results}
    args.out.mkdir(parents=True, exist_ok=True)
    stem = args.out / f"agent-replan-{report['generated_at'][:10]}"
    stem.with_suffix(".json").write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    stem.with_suffix(".md").write_text(markdown(report), encoding="utf-8")
    print(f"{report['passed']}/{report['runs']} passed; report: {stem.with_suffix('.md')}")
    return 0 if report["passed"] == report["runs"] else 1


if __name__ == "__main__":
    sys.exit(main())
