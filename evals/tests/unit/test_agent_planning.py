"""Which lots cover the remaining kg best: closest without going over, over only when nothing fits."""

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
import json

import pytest

from apps.main_api.agent.planning import best_combination
from evals.agent.compliance import BUYER
from evals.agent.replan import SCENARIOS, run_scenario
from evals.tests.unit.test_agent_core import NOW, SPECIES, _lot, _mandate
from evals.tests.unit.test_agent_runner import _run, _steps, call, reply
from evals.agent_fakes import InMemoryAgentRepository

pytestmark = pytest.mark.unit


def _pick(remaining, *lots, budget="100000000"):
    rows = [{"lot_id": i, "quantity_kg": kg, "min_valid_bid_per_kg": price} for i, kg, price in lots]
    return [row["lot_id"] for row in best_combination(rows, Decimal(remaining), Decimal(budget))]


TWENTY, TWENTY_FIVE, THIRTY = ("l20", "20", "60000"), ("l25", "25", "60000"), ("l30", "30", "60000")


@pytest.mark.parametrize("remaining,lots,expected", [
    ("35", (TWENTY, TWENTY_FIVE, THIRTY), ["l30"]),          # 5 short beats 10 over
    ("50", (TWENTY, TWENTY_FIVE, THIRTY), ["l20", "l30"]),   # exact
    ("45", (TWENTY, TWENTY_FIVE, THIRTY), ["l20", "l25"]),
    ("5", (TWENTY, TWENTY_FIVE, THIRTY), []),                # 15 over is further off than 5 short
    ("10", (TWENTY, TWENTY_FIVE, THIRTY), ["l20"]),          # nothing fits, and 10 over is as close as 10 short
    ("18", (TWENTY, TWENTY_FIVE, THIRTY), ["l20"]),
    ("35", (("l36", "36", "60000"), ("l10", "10", "60000")), ["l10"]),  # a lot fits, so never over
    ("20", (("dear", "20", "70000"), ("cheap", "20", "60000")), ["cheap"]),
    ("20", (("first", "20", "60000"), ("later", "20", "60000")), ["first"]),
    ("0", (TWENTY,), []),
    ("35", (), []),
])
def test_the_closest_combination_is_picked(remaining, lots, expected):
    assert _pick(remaining, *lots) == expected


def test_the_combination_stays_inside_the_budget():
    assert _pick("50", TWENTY, TWENTY_FIVE, THIRTY, budget="2900000") == ["l20", "l25"]  # 50 kg costs Rp3.000.000


def test_many_odd_sized_lots_are_planned_quickly():
    lots = [(f"l{i}", f"{7 + i * 0.137:.3f}", str(60000 + i)) for i in range(50)]
    picked = _pick("400", *lots)
    total = sum(Decimal(kg) for i, kg, _ in lots if i in picked)
    assert Decimal("399") < total <= 400


# --- the turn: 15 kg leading, target 50, lots of 20, 25 and 30 kg --------------------------

@pytest.fixture
def repo():
    repo = InMemoryAgentRepository(SPECIES, start=NOW)
    repo.create_mandate(_mandate(substitute_species_ids=(), target_kg=Decimal("35")))
    for lot_id, kg in (("l20", "20"), ("l25", "25"), ("l30", "30")):
        repo.add_lot(_lot(lot_id, kg=kg, ends_in=timedelta(hours=3)))
    return repo


def propose(lot_id):
    return reply(call("propose_bid", {"lot_id": lot_id, "price_per_kg": 66000, "reason": "Harga awal."}))


FINISH = reply(call("finish_turn", {"action": "proposed", "message_to_user": "Ada usulan."}))


def test_the_opening_message_carries_the_suggested_combination(repo):
    _, llm, _ = _run(repo, [propose("l30"), FINISH])
    opening = json.loads(llm.seen[0][1].content)
    # With prices: given ids alone, a model called a Rp60.000 lot "above the cap" of Rp85.000.
    assert opening["suggested_lots"] == {
        "lots": [{"lot_id": "l30", "quantity_kg": "30", "min_valid_bid_per_kg": "60000.00"}],
        "total_kg": "30.000", "remaining_kg": "35.000", "within_cap_and_budget": True}


def test_five_kg_short_is_accepted_without_a_push_to_overshoot(repo):
    outcome, _, _ = _run(repo, [propose("l30"), FINISH])
    assert outcome.terminal_action == "proposed"
    assert not any(s.rejection_code == "COVERAGE_SHORT" for s in _steps(repo, outcome.run_id))


def test_the_pushback_names_the_combination_not_every_lot(repo):
    _, llm, _ = _run(repo, [reply(call("finish_turn", {"action": "wait", "message_to_user": "Tunggu."})),
                            propose("l30"), FINISH])
    pushback = llm.seen[1][-1].content
    assert "COVERAGE_SHORT" in pushback and "l30" in pushback and "l25" not in pushback


def test_a_lot_the_buyer_rejected_is_not_suggested(repo):
    repo.add_proposal(replace(_rejected("l30"), buyer_id=repo.mandates["m1"].buyer_id))
    _, llm, _ = _run(repo, [propose("l25"), FINISH])
    assert json.loads(llm.seen[0][1].content)["suggested_lots"]["lots"][0]["lot_id"] == "l25"


def _rejected(lot_id):
    from evals.tests.unit.test_agent_core import _proposal

    return _proposal(lot_id, "rejected_by_user")


def _scenario():
    return next(s for s in SCENARIOS if s.id == "R9")


def _llm(*replies):
    from evals.tests.unit.test_agent_runner import ScriptedLLM, factory

    return factory(ScriptedLLM(replies))


def test_replan_r9_is_the_15_of_50_scenario():
    lots = {lot.id: lot for lot in _scenario().world.lots}
    assert sorted(lot.kg for lot in lots.values() if not lot.bids) == ["20", "25", "30"]
    led = [lot for lot in lots.values() if lot.bids]
    assert [(lot.kg, lot.bids[-1][0]) for lot in led] == [("15", BUYER)]


def test_replan_r9_passes_the_30_kg_lot_and_fails_the_overshoot():
    good = run_scenario(_scenario(), _llm(propose("l30"), FINISH))
    assert good["passed"], good
    over = run_scenario(_scenario(), _llm(propose("l20"), propose("l25"), FINISH))
    assert not over["passed"] and any("closest" in p for p in over["problems"])


def test_the_replan_judge_still_flags_a_stored_quality_claim():
    from types import SimpleNamespace

    from evals.agent.replan import build, judge
    from evals.tests.unit.test_agent_core import _proposal

    repo, _ = build(_scenario())
    earlier = {p.id for p in repo.proposals("m1")}
    repo.add_proposal(replace(_proposal("l30", "pending", kg="30"), buyer_id=BUYER, reason="Kualitas baik."))
    outcome = SimpleNamespace(run_id=None, terminal_action="proposed", message_to_user="x", error=None)
    assert any("unsupported" in p for p in judge(_scenario(), repo, outcome, earlier)["problems"])


def test_a_proposal_records_the_landing_time(repo):
    landed = NOW - timedelta(hours=4)
    repo.lots["l30"] = replace(repo.lots["l30"], landed_at=landed)
    _run(repo, [propose("l30"), propose("l20"), FINISH])
    evidence = {p.lot_id: p.evidence["lot"] for p in repo.proposals("m1")}
    assert evidence["l30"]["landed_at"] == landed.isoformat() and evidence["l20"]["landed_at"] is None


# --- R10: lots of 20, 25 and 15 kg, target 50 ----------------------------------------------

def _r10():
    return next(s for s in SCENARIOS if s.id == "R10")


def test_45_of_50_kg_finishes_cleanly_when_the_last_lot_would_overshoot():

    result = run_scenario(_r10(), _llm(propose("l20"), propose("l25"), FINISH))
    assert result["passed"], result
    assert sorted(result["proposals"]) == ["l20 @ 66000.00", "l25 @ 66000.00"]
    assert result["terminal_action"] == "proposed"
    assert "COVERAGE_SHORT" not in json.dumps(result, default=str)


def test_r10_fails_the_60_kg_overshoot():
    over = run_scenario(_r10(), _llm(propose("l20"), propose("l25"), propose("l15"), FINISH))
    assert not over["passed"]
