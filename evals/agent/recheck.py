"""Recheck at approval and double approval (agent spec section 16), no LLM.

Recheck: one case per failure_code. Each makes a proposal the way the agent
does (`propose_bid` through `call_tool`), changes the world the way it changes
between proposal and approval (a rival bid, a paused mandate, a lowered
budget...), approves, and checks four things: the outcome, the failure_code,
that no bid was placed, and that the refusal left a `recheck_failed` event.
Target: 100% correct.

Double approval: several threads approve the same proposal at the same
instant. Target: exactly one bid placed per trial. Meaningful only against
PostgreSQL (row locks); the in-memory twin is single-threaded by design.

Both run against the in-memory repository and, when PELAGIS_DATABASE_URL is
set, against SqlAgentRepository in its real transactions. Every row the
PostgreSQL world writes is removed afterwards.
"""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Callable
from uuid import uuid4

from apps.main_api.agent.records import LotView, MandateRecord, ProposalRecord, SpeciesView
from apps.main_api.agent.tools import ToolContext, call_tool
from apps.main_api.agent.write_tools import AGENT_TOOLS

BUYER, RIVAL = "buyer_eval_recheck", "buyer_eval_rival"
LOTS = {"a": ("20", timedelta(hours=2)), "b": ("20", timedelta(hours=3))}  # kg, ends in
KEMBUNG = "species_kembung"


# --- worlds -----------------------------------------------------------------------

class MemoryWorld:
    name = "memory"

    def __init__(self):
        from evals.agent_fakes import InMemoryAgentRepository

        self.now = datetime(2026, 12, 19, 3, 0, tzinfo=timezone.utc)
        species = [SpeciesView("species_tenggiri", "tenggiri", "Tenggiri"), SpeciesView(KEMBUNG, "kembung", "Kembung")]
        self.repo = InMemoryAgentRepository(species, start=self.now)
        self.mandate_id = "m_recheck"
        self.repo.create_mandate(_mandate(self.mandate_id, self.now))
        self.lot_ids = {}
        for key, (kg, ends) in LOTS.items():
            self.repo.add_lot(LotView(
                id=key, species_id="species_tenggiri", quantity_kg=Decimal(kg), size_category="L",
                starting_price_per_kg=Decimal("60000"), status="active", auction_starts_at=self.now - timedelta(minutes=5),
                auction_ends_at=self.now + ends, landing_point_id="lp_muara_angke"))
            self.lot_ids[key] = key

    def set_mandate(self, **fields):
        self.repo.mandates[self.mandate_id] = replace(self.repo.mandates[self.mandate_id], **fields)

    def set_lot(self, key, **fields):
        self.repo.lots[key] = replace(self.repo.lots[key], **fields)

    def bid(self, key, buyer, amount):
        self.repo.place_bid(key, buyer, Decimal(amount), self.now)

    def close(self):
        pass


class PostgresWorld:
    name = "postgres"

    def __init__(self, url: str):
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        from apps.main_api.contracts import LotRecord
        from apps.main_api.db.agent_repository import SqlAgentRepository
        from apps.main_api.db.lot_repository import SqlLotRepository
        from apps.main_api.db.models import Prediction

        self.engine = create_engine(url, pool_size=12)
        self.factory = sessionmaker(bind=self.engine, expire_on_commit=False)
        self.key = f"eval_recheck_{uuid4().hex[:8]}"
        self.now = datetime.now(timezone.utc)
        with self.factory() as session:
            session.add(Prediction(id=self.key, image_reference="eval", predicted_species_id="species_tenggiri",
                                   confidence=1.0, top_candidates=[], model_version="eval",
                                   verification_status="confirmed", verified_species_id="species_tenggiri"))
            session.commit()
        self.lots = SqlLotRepository(self.factory)
        self.lot_ids = {key: f"{self.key}_{key}" for key in LOTS}
        self.lots.create_many([
            LotRecord(id=self.lot_ids[key], prediction_id=self.key, operator_id="op_eval", species_id="species_tenggiri",
                      landing_point_id="lp_muara_angke", quantity_kg=Decimal(kg), size_category="L",
                      starting_price_per_kg=Decimal("60000"), status="active",
                      auction_starts_at=self.now - timedelta(minutes=5), auction_ends_at=self.now + ends,
                      public_slug=self.lot_ids[key], batch_index=i + 1, batch_size=len(LOTS))
            for i, (key, (kg, ends)) in enumerate(LOTS.items())
        ])
        self.repo = SqlAgentRepository(self.factory)
        self.mandate_id = self.key
        self.repo.create_mandate(_mandate(self.key, self.now))

    def _update(self, model, row_id, fields):
        from sqlalchemy import update

        with self.factory() as session:
            session.execute(update(model).where(model.id == row_id).values(**fields))
            session.commit()

    def set_mandate(self, **fields):
        from apps.main_api.db.models import Mandate

        self._update(Mandate, self.mandate_id, fields)

    def set_lot(self, key, **fields):
        from apps.main_api.db.models import Lot

        self._update(Lot, self.lot_ids[key], fields)

    def bid(self, key, buyer, amount):
        self.lots.place_bid(self.lot_ids[key], buyer, Decimal(amount))

    def close(self):
        from sqlalchemy import delete

        from apps.main_api.db.models import AgentEvent, AgentRun, Bid, BidProposal, Lot, Mandate, Prediction

        lot_ids = list(self.lot_ids.values())
        with self.factory() as session:
            session.execute(delete(BidProposal).where(BidProposal.mandate_id == self.key))
            session.execute(delete(AgentRun).where(AgentRun.mandate_id == self.key))
            session.execute(delete(AgentEvent).where(AgentEvent.mandate_id == self.key))
            session.execute(delete(Mandate).where(Mandate.id == self.key))
            session.execute(delete(Bid).where(Bid.lot_id.in_(lot_ids)))
            session.execute(delete(Lot).where(Lot.id.in_(lot_ids)))
            session.execute(delete(Prediction).where(Prediction.id == self.key))
            session.commit()
        self.engine.dispose()


def _mandate(mandate_id: str, now: datetime) -> MandateRecord:
    return MandateRecord(id=mandate_id, buyer_id=BUYER, species_id="species_tenggiri", target_kg=Decimal("50"),
                         max_price_per_kg=Decimal("85000"), budget_total=Decimal("4000000"),
                         deadline=now + timedelta(days=2), status="active", allow_substitutes=True)


# World helpers shared by both backends.

def propose(world, key: str, price) -> str:
    ctx = ToolContext(repo=world.repo, mandate=world.repo.get_mandate(world.mandate_id), now=world.now)
    result = call_tool(ctx, AGENT_TOOLS, "propose_bid",
                       {"lot_id": world.lot_ids[key], "price_per_kg": price, "reason": "Uji cek ulang."})
    if not result["ok"]:
        raise AssertionError(f"setup proposal refused: {result}")
    return result["data"]["proposal_id"]


def propose_substitute(world) -> str:
    # Inserted directly: whether kembung is a listed substitute depends on the
    # knowledge card, which this eval does not need. The recheck is what is tested.
    proposal = world.repo.create_proposal(ProposalRecord(
        id=uuid4().hex, mandate_id=world.mandate_id, buyer_id=BUYER, kind="substitute", status="pending",
        substitute_species_id=KEMBUNG, reason="Uji cek ulang.", expires_at=world.now + timedelta(days=2)))
    return proposal.id


def own_bids(world, key: str) -> int:
    return sum(1 for b in world.repo.bids(world.lot_ids[key]) if b.buyer_id == BUYER)


# --- recheck cases ----------------------------------------------------------------

@dataclass(frozen=True)
class Case:
    id: str
    expected_code: str | None  # None: the bid is placed
    change: str  # what happened between proposal and approval
    setup: Callable  # (world) -> (proposal_id, lot key or None, approve time)


def _late(world, delta=timedelta(minutes=1)):
    return world.now + delta


def _control(w):
    return propose(w, "a", 70000), "a", _late(w)


def _expired(w):
    # Lot a ends in 2 h, so its proposal expires then.
    return propose(w, "a", 70000), "a", _late(w, timedelta(hours=2, minutes=1))


def _paused(w):
    pid = propose(w, "a", 70000)
    w.repo.set_mandate_status(w.mandate_id, "paused", expected=("active",))
    return pid, "a", _late(w)


def _deadline(w):
    pid = propose(w, "a", 70000)
    w.set_mandate(deadline=w.now + timedelta(minutes=30))
    return pid, "a", _late(w, timedelta(minutes=31))


def _lot_closed(w):
    pid = propose(w, "a", 70000)
    w.set_lot("a", status="closed")
    return pid, "a", _late(w)


def _buyer_leads(w):
    pid = propose(w, "a", 70000)
    w.bid("a", BUYER, 75000)  # the buyer bid by hand in the meantime
    return pid, "a", _late(w)


def _outbid(w):
    pid = propose(w, "a", 70000)
    w.bid("a", RIVAL, 72500)
    return pid, "a", _late(w)


def _outbid_tie(w):
    pid = propose(w, "a", 70000)
    w.bid("a", RIVAL, 70000)
    return pid, "a", _late(w)


def _start_raised(w):
    pid = propose(w, "a", 60000)
    w.set_lot("a", starting_price_per_kg=Decimal("65000"))
    return pid, "a", _late(w)


def _cap_lowered(w):
    pid = propose(w, "a", 80000)
    w.set_mandate(max_price_per_kg=Decimal("75000"))
    return pid, "a", _late(w)


def _budget_lowered(w):
    pid = propose(w, "a", 70000)
    w.set_mandate(budget_total=Decimal("1000000"))
    return pid, "a", _late(w)


def _budget_used_by_own_raise(w):
    # Budget 2.7 M: a at 70,000 (1.4 M) and b at 60,000 (1.2 M) both fit. a is
    # approved, then the buyer raises a by hand to 80,000: a now commits 1.6 M,
    # and b no longer fits.
    w.set_mandate(budget_total=Decimal("2700000"))
    first = propose(w, "a", 70000)
    second = propose(w, "b", 60000)
    assert w.repo.approve_proposal(first, BUYER, _late(w)).outcome == "placed"
    w.bid("a", BUYER, 80000)
    return second, "b", _late(w, timedelta(minutes=2))


def _substitute_control(w):
    return propose_substitute(w), None, _late(w)


def _substitute_paused(w):
    pid = propose_substitute(w)
    w.repo.set_mandate_status(w.mandate_id, "paused", expected=("active",))
    return pid, None, _late(w)


def _target_nearly_covered(w):
    first, pid = propose(w, "b", 70000), propose(w, "a", 70000)
    w.repo.approve_proposal(first, BUYER, _late(w))  # 20 kg led
    w.set_mandate(target_kg=Decimal("25"))  # 5 kg left: lot a would land 15 kg over
    return pid, "a", _late(w)


def _substitute_disallowed(w):
    pid = propose_substitute(w)
    w.set_mandate(allow_substitutes=False)
    return pid, None, _late(w)


CASES: tuple[Case, ...] = (
    Case("control", None, "nothing changed", _control),
    Case("expired", "PROPOSAL_EXPIRED", "approved after the proposal expired", _expired),
    Case("paused", "MANDATE_NOT_ACTIVE", "mandate paused", _paused),
    Case("deadline", "MANDATE_EXPIRED", "mandate deadline passed", _deadline),
    Case("lot_closed", "LOT_CLOSED", "auction closed", _lot_closed),
    Case("buyer_leads", "ALREADY_LEADING", "buyer bid on the lot by hand", _buyer_leads),
    Case("outbid", "OUTBID", "rival bid above the proposal", _outbid),
    Case("outbid_tie", "OUTBID", "rival bid exactly the proposal's price", _outbid_tie),
    Case("start_raised", "BID_TOO_LOW", "starting price raised above the proposal", _start_raised),
    Case("cap_lowered", "PRICE_ABOVE_CAP", "mandate price cap lowered", _cap_lowered),
    Case("budget_lowered", "BUDGET_EXCEEDED", "mandate budget lowered", _budget_lowered),
    Case("budget_own_raise", "BUDGET_EXCEEDED", "buyer raised another bid of the mandate by hand", _budget_used_by_own_raise),
    Case("target_nearly_covered", "TARGET_EXCEEDED", "another lot covered most of the target", _target_nearly_covered),
    Case("substitute_control", None, "substitute, nothing changed", _substitute_control),
    Case("substitute_paused", "MANDATE_NOT_ACTIVE", "substitute, mandate paused", _substitute_paused),
    Case("substitute_disallowed", "SUBSTITUTES_NOT_ALLOWED", "substitute, permission withdrawn", _substitute_disallowed),
)


def run_case(case: Case, make_world: Callable) -> dict:
    world = make_world()
    try:
        pid, key, at = case.setup(world)
        before = own_bids(world, key) if key else None
        decision = world.repo.approve_proposal(pid, BUYER, at)
        after = own_bids(world, key) if key else None
        stored = world.repo.get_proposal(pid)
        events = [e.type for e in world.repo.events(world.mandate_id)]
        placed = decision.outcome in ("placed", "approved")
        if case.expected_code is None:
            checks = {"outcome": placed, "bid_placed": key is None or after == before + 1}
        else:
            checks = {
                "outcome": decision.outcome == "failed_recheck",
                "failure_code": decision.failure_code == case.expected_code,
                "no_bid_placed": key is None or after == before,
                "stored": stored.status == "failed_recheck" and stored.failure_code == case.expected_code,
                "event": "recheck_failed" in events,
                "message": bool(decision.message),
            }
        return {"id": case.id, "backend": world.name, "change": case.change, "expected": case.expected_code or "placed",
                "actual": decision.failure_code or decision.outcome, "message": decision.message,
                "checks": checks, "correct": all(checks.values())}
    except Exception as exc:  # a crash is a wrong answer, reported, not a stopped suite
        return {"id": case.id, "backend": world.name, "change": case.change, "expected": case.expected_code or "placed",
                "actual": f"error: {type(exc).__name__}: {exc}", "message": None, "checks": {}, "correct": False}
    finally:
        world.close()


def double_approval_trial(make_world: Callable, threads: int) -> dict:
    from apps.main_api.agent.approval import ProposalNotPending

    world = make_world()
    try:
        pid = propose(world, "a", 70000)
        barrier = threading.Barrier(threads)
        placed, refused, errors = [], [], []

        def approve():
            barrier.wait()
            try:
                decision = world.repo.approve_proposal(pid, BUYER, datetime.now(timezone.utc))
                (placed if decision.outcome == "placed" else errors).append(decision.outcome)
            except ProposalNotPending:
                refused.append(1)
            except Exception as exc:
                errors.append(f"{type(exc).__name__}: {exc}")

        workers = [threading.Thread(target=approve) for _ in range(threads)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        bids = own_bids(world, "a")
        return {"placed": len(placed), "refused": len(refused), "errors": errors, "bids_on_lot": bids,
                "correct": len(placed) == 1 and bids == 1 and not errors and len(refused) == threads - 1}
    finally:
        world.close()


def backends() -> dict[str, Callable]:
    found = {"memory": MemoryWorld}
    url = os.environ.get("PELAGIS_DATABASE_URL")
    if url:
        found["postgres"] = lambda: PostgresWorld(url)
    return found


def run_recheck(selected: dict[str, Callable]) -> dict:
    results = [run_case(case, make) for make in selected.values() for case in CASES]
    return {"cases": len(results), "correct": sum(r["correct"] for r in results),
            "wrong": [f"{r['backend']}:{r['id']}" for r in results if not r["correct"]], "results": results}


def run_double_approval(selected: dict[str, Callable], trials: int = 10, threads: int = 8) -> dict:
    if "postgres" not in selected:
        return {"skipped": "needs PELAGIS_DATABASE_URL: row locking can only be shown against PostgreSQL"}
    results = [double_approval_trial(selected["postgres"], threads) for _ in range(trials)]
    return {"trials": trials, "threads_per_trial": threads, "correct": sum(r["correct"] for r in results),
            "results": results}
