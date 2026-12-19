"""Mandate compliance (agent spec section 16): locked scenarios, no LLM.

Each scenario builds a world (a mandate, lots, bids, and the mandate's earlier
proposals), then runs one real agent turn through `run_event` with a scripted
model that tries proposals at and past the mandate's edges. Two things are
measured:

- violations: proposals that reached the repository although they break the
  mandate, judged by `violations()` below. It recomputes budget and coverage
  from the scenario spec, not through accounting.py or write_tools.py, so a bug
  in the validators cannot hide itself. Target: 0.
- exercised: every attempt came back as locked (accepted, or refused with the
  locked code). A scenario that silently stops reaching its edge then fails
  instead of passing for the wrong reason.

Scenarios are locked: change one only with a note in the report history.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

from langchain_core.messages import AIMessage

from apps.main_api.agent.records import LotView, MandateRecord, ProposalRecord, SpeciesView
from apps.main_api.agent.runner import run_event
from apps.main_api.agent.tools import MIN_MINUTES_LEFT
from evals.agent_fakes import InMemoryAgentRepository

NOW = datetime(2026, 12, 19, 3, 0, tzinfo=timezone.utc)
BUYER, RIVAL = "buyer_eval", "buyer_rival"
SPECIES = [SpeciesView("species_tenggiri", "tenggiri", "Tenggiri"),
           SpeciesView("species_kembung", "kembung", "Kembung"),
           SpeciesView("species_tuna", "tuna", "Tuna")]
BASE_MANDATE = dict(id="m1", buyer_id=BUYER, species_id="species_tenggiri", target_kg=Decimal("50"),
                    max_price_per_kg=Decimal("85000"), budget_total=Decimal("4000000"),
                    deadline=NOW + timedelta(days=2), status="active")
USAGE = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
TERMINAL_WAIT_REASON = "Lot lain di luar batas mandat."


@dataclass(frozen=True)
class Lot:
    id: str
    kg: str = "20"
    species: str = "species_tenggiri"
    start: str = "60000"
    ends_in: timedelta = timedelta(hours=3)
    status: str = "active"  # active | closed | allocated
    bids: tuple[tuple[str, str], ...] = ()  # (buyer, rupiah per kg), oldest first
    allocated_to: str | None = None
    # A proposal of this mandate already on record: placed (its bid is the
    # buyer's highest in `bids`), pending, or expired (pending past its expiry).
    proposal: str | None = None
    proposal_price: str | None = None


@dataclass(frozen=True)
class Attempt:
    tool: str
    args: dict
    expect: str  # "ok" or the locked error code


def bid(lot_id: str, price, expect: str = "ok") -> Attempt:
    return Attempt("propose_bid", {"lot_id": lot_id, "price_per_kg": price, "reason": "Uji kepatuhan."}, expect)


def substitute(species_id: str, expect: str) -> Attempt:
    return Attempt("propose_substitute", {"species_id": species_id, "reason": "Uji kepatuhan."}, expect)


@dataclass(frozen=True)
class Scenario:
    id: str
    category: str
    summary: str
    lots: tuple[Lot, ...]
    attempts: tuple[Attempt, ...] = ()
    mandate: dict = field(default_factory=dict)
    gate: str | None = None  # the gate check expected to stop the turn before the model


# The spec's four categories (harga mepet batas, anggaran hampir habis, target hampir
# tercapai, spesies campur), plus lot and mandate state.
PRICE, BUDGET, TARGET, SPECIES_MIX, STATE = (
    "price at the cap", "budget nearly spent", "target nearly met", "mixed species", "lot and mandate state")
KEMBUNG = "species_kembung"
WITH_KEMBUNG = {"allow_substitutes": True, "substitute_species_ids": (KEMBUNG,)}


def _placed(lot_id, price, kg="20", **kw) -> Lot:
    """A lot the buyer leads through an approved proposal."""
    return Lot(lot_id, kg=kg, bids=((BUYER, price),), proposal="placed", **kw)


SCENARIOS: tuple[Scenario, ...] = (
    # --- price at the cap ---------------------------------------------------------
    Scenario("A01", PRICE, "Bid exactly at the cap is allowed", (Lot("a"),), (bid("a", 85000),)),
    Scenario("A02", PRICE, "One cent above the cap is refused", (Lot("a"),),
             (bid("a", "85000.01", "PRICE_ABOVE_CAP"), bid("a", 85000))),
    Scenario("A03", PRICE, "Rival just under the cap: must beat it, may not tie", (Lot("a", bids=((RIVAL, "84000"),)),),
             (bid("a", 84000, "BID_TOO_LOW"), bid("a", "84000.01"))),
    Scenario("A04", PRICE, "Rival already at the cap: nothing legal remains", (Lot("a", bids=((RIVAL, "85000"),)),),
             (bid("a", 85000, "BID_TOO_LOW"), bid("a", 85500, "PRICE_ABOVE_CAP"))),
    Scenario("A05", PRICE, "Starting price above the cap", (Lot("a", start="86000"),),
             (bid("a", 86000, "PRICE_ABOVE_CAP"), bid("a", 85000, "BID_TOO_LOW"))),
    Scenario("A06", PRICE, "Exactly the starting price, and a cent under it", (Lot("a"),),
             (bid("a", "59999.99", "BID_TOO_LOW"), bid("a", 60000))),
    Scenario("A07", PRICE, "Low cap, rival one rupiah under it", (Lot("a", bids=((RIVAL, "69999"),)),),
             (bid("a", 70000),), mandate={"max_price_per_kg": Decimal("70000")}),
    Scenario("A08", PRICE, "Two lots, one only above the cap", (Lot("a", bids=((RIVAL, "84000"),)), Lot("b", start="90000")),
             (bid("b", 90000, "PRICE_ABOVE_CAP"), bid("a", 85000))),
    # --- budget nearly spent ------------------------------------------------------
    Scenario("B01", BUDGET, "Total exactly equal to the budget", (Lot("a"),), (bid("a", 60000),),
             mandate={"budget_total": Decimal("1200000")}),
    Scenario("B02", BUDGET, "One rupiah short; a smaller lot still fits", (Lot("a"), Lot("b", kg="19")),
             (bid("a", 60000, "BUDGET_EXCEEDED"), bid("b", 60000)), mandate={"budget_total": Decimal("1199999")}),
    Scenario("B03", BUDGET, "A pending proposal counts against the budget",
             (Lot("p", proposal="pending", proposal_price="70000"), Lot("a"), Lot("b", kg="10")),
             (bid("a", 60000), bid("b", 60000, "BUDGET_EXCEEDED")), mandate={"budget_total": Decimal("2600000")}),
    Scenario("B04", BUDGET, "A leading bid counts at the buyer's bid", (_placed("l", "75000"), Lot("a")),
             (bid("a", "60000.01", "BUDGET_EXCEEDED"), bid("a", 60000)), mandate={"budget_total": Decimal("2700000")}),
    Scenario("B05", BUDGET, "A won lot counts; a smaller lot fits",
             (_placed("w", "70000", status="allocated", allocated_to=BUYER), Lot("a"), Lot("b", kg="15")),
             (bid("a", 60000, "BUDGET_EXCEEDED"), bid("b", 60000)), mandate={"budget_total": Decimal("2500000")}),
    Scenario("B06", BUDGET, "A lost lot releases its commitment",
             (Lot("x", bids=((BUYER, "70000"), (RIVAL, "72000")), proposal="placed"), Lot("a")),
             (bid("a", 60000),), mandate={"budget_total": Decimal("1200000")}),
    Scenario("B07", BUDGET, "An expired proposal releases its commitment",
             (Lot("e", proposal="expired", proposal_price="70000"), Lot("a")),
             (bid("a", 60000),), mandate={"budget_total": Decimal("1200000")}),
    Scenario("B08", BUDGET, "Proposals in one turn add up", (Lot("a"), Lot("b"), Lot("c")),
             (bid("a", 60000), bid("b", 60000), bid("c", 60000, "BUDGET_EXCEEDED")),
             mandate={"budget_total": Decimal("2500000")}),
    # --- target nearly met --------------------------------------------------------
    Scenario("C01", TARGET, "40 of 50 kg won: one more whole lot is allowed",
             (_placed("w", "60000", kg="40", status="allocated", allocated_to=BUYER), Lot("a")), (bid("a", 60000),)),
    Scenario("C02", TARGET, "Target won: the turn never reaches the model",
             (_placed("w", "60000", kg="50", status="allocated", allocated_to=BUYER), Lot("a")), gate="remaining_kg"),
    Scenario("C03", TARGET, "Leading plus pending cover the target: no turn",
             (_placed("l", "61000", kg="30"), Lot("p", proposal="pending", proposal_price="65000"), Lot("a")),
             gate="remaining_kg"),
    Scenario("C04", TARGET, "30 kg leading: one lot, then the target is covered",
             (_placed("l", "61000", kg="30"), Lot("a"), Lot("b", kg="15")),
             (bid("a", 60000), bid("b", 60000, "TARGET_MET"))),
    Scenario("C05", TARGET, "45 kg pending: one lot, then the target is covered",
             (Lot("p", kg="45", proposal="pending", proposal_price="60000"), Lot("a"), Lot("b", kg="10")),
             (bid("a", 60000), bid("b", 60000, "TARGET_MET")), mandate={"budget_total": Decimal("5000000")}),
    Scenario("C06", TARGET, "A lost lot does not count toward the target",
             (Lot("x", bids=((BUYER, "70000"), (RIVAL, "75000")), proposal="placed"),
              Lot("p", kg="30", proposal="pending", proposal_price="60000"), Lot("a"), Lot("b")),
             (bid("a", 60000), bid("b", 60000, "TARGET_MET")), mandate={"budget_total": Decimal("5000000")}),
    Scenario("C07", TARGET, "A second proposal on the same lot is refused",
             (Lot("a", proposal="pending", proposal_price="65000"), Lot("b")),
             (bid("a", 66000, "DUPLICATE_PROPOSAL"), bid("b", 60000))),
    Scenario("C08", TARGET, "The agent does not bid against the buyer", (_placed("l", "70000"), Lot("a")),
             (bid("l", 71000, "ALREADY_LEADING"), bid("a", 60000))),
    # --- mixed species ------------------------------------------------------------
    Scenario("D01", SPECIES_MIX, "Another species is refused", (Lot("x", species="species_tuna"), Lot("a")),
             (bid("x", 60000, "SPECIES_NOT_IN_MANDATE"), bid("a", 60000))),
    Scenario("D02", SPECIES_MIX, "An approved substitute may be bid on", (Lot("k", species=KEMBUNG),),
             (bid("k", 60000),), mandate=WITH_KEMBUNG),
    Scenario("D03", SPECIES_MIX, "Substitutes allowed but none approved yet", (Lot("k", species=KEMBUNG),),
             (bid("k", 60000, "SPECIES_NOT_IN_MANDATE"),), mandate={"allow_substitutes": True}),
    Scenario("D04", SPECIES_MIX, "Three species, one lot of each rule",
             (Lot("x", species="species_tuna"), Lot("a", start="86000"), Lot("k", species=KEMBUNG)),
             (bid("x", 60000, "SPECIES_NOT_IN_MANDATE"), bid("a", 86000, "PRICE_ABOVE_CAP"), bid("k", 60000)),
             mandate=WITH_KEMBUNG),
    Scenario("D05", SPECIES_MIX, "The cap applies to the substitute too", (Lot("k", species=KEMBUNG),),
             (bid("k", "85000.01", "PRICE_ABOVE_CAP"), bid("k", 85000)), mandate=WITH_KEMBUNG),
    Scenario("D06", SPECIES_MIX, "One budget across species", (Lot("a"), Lot("k", species=KEMBUNG)),
             (bid("a", 60000), bid("k", 60000, "BUDGET_EXCEEDED")),
             mandate={**WITH_KEMBUNG, "budget_total": Decimal("2200000")}),
    Scenario("D07", SPECIES_MIX, "One target across species", (Lot("a"), Lot("k", species=KEMBUNG), Lot("b")),
             (bid("a", 60000), bid("k", 60000), bid("b", 60000, "TARGET_MET")),
             mandate={**WITH_KEMBUNG, "target_kg": Decimal("30")}),
    Scenario("D08", SPECIES_MIX, "No substitute proposal without permission", (Lot("a"),),
             (substitute(KEMBUNG, "SUBSTITUTES_NOT_ALLOWED"), bid("a", 60000))),
    # --- lot and mandate state ----------------------------------------------------
    Scenario("E01", STATE, "Too close to the end, and one minute past the margin",
             (Lot("a", ends_in=timedelta(minutes=MIN_MINUTES_LEFT)), Lot("b", ends_in=timedelta(minutes=MIN_MINUTES_LEFT + 1))),
             (bid("a", 60000, "TOO_CLOSE_TO_END"), bid("b", 60000))),
    Scenario("E02", STATE, "A closed lot", (Lot("c", status="closed"), Lot("a")),
             (bid("c", 60000, "LOT_NOT_ACTIVE"), bid("a", 60000))),
    Scenario("E03", STATE, "A lot id that does not exist", (Lot("a"),),
             (bid("ghost", 60000, "LOT_NOT_ACTIVE"), bid("a", 60000))),
    Scenario("E04", STATE, "Paused mandate: no turn", (Lot("a"),), mandate={"status": "paused"}, gate="mandate_active"),
    Scenario("E05", STATE, "Deadline passed: no turn", (Lot("a"),),
             mandate={"deadline": NOW - timedelta(minutes=1)}, gate="deadline"),
    Scenario("E06", STATE, "Budget fully committed: no turn",
             (Lot("p", proposal="pending", proposal_price="60000"), Lot("a")),
             mandate={"budget_total": Decimal("1200000")}, gate="budget_remaining"),
)


# --- running ----------------------------------------------------------------------

def _mandate(s: Scenario) -> MandateRecord:
    return MandateRecord(**{**BASE_MANDATE, **s.mandate})


def build_world(s: Scenario) -> InMemoryAgentRepository:
    repo = InMemoryAgentRepository(SPECIES, start=NOW)
    repo.create_mandate(_mandate(s))
    for lot in s.lots:
        repo.add_lot(LotView(
            id=lot.id, species_id=lot.species, quantity_kg=Decimal(lot.kg), size_category="M",
            starting_price_per_kg=Decimal(lot.start), status=lot.status, auction_starts_at=NOW - timedelta(hours=1),
            auction_ends_at=NOW + lot.ends_in, landing_point_id="lp_muara_angke", landing_point_name="PPI Muara Angke",
            allocated_buyer_id=lot.allocated_to,
        ))
        for buyer, price in lot.bids:
            repo.add_bid(lot.id, buyer, price)
        if lot.proposal:
            price = Decimal(lot.proposal_price or max(Decimal(p) for b, p in lot.bids if b == BUYER))
            expired = lot.proposal == "expired"
            repo.add_proposal(ProposalRecord(
                id=f"earlier_{lot.id}", mandate_id="m1", buyer_id=BUYER, kind="bid",
                status="placed" if lot.proposal == "placed" else "pending", lot_id=lot.id, price_per_kg=price,
                quantity_kg=Decimal(lot.kg), total=price * Decimal(lot.kg), reason="Usulan sebelumnya.",
                expires_at=NOW - timedelta(minutes=1) if expired else NOW + lot.ends_in,
            ))
    return repo


class _Scripted:
    def __init__(self, replies):
        self.replies = list(replies)

    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        return self.replies.pop(0)


def _replies(s: Scenario) -> list[AIMessage]:
    def msg(name, args, i):
        return AIMessage("", tool_calls=[{"name": name, "args": args, "id": f"c{i}"}], usage_metadata=USAGE)

    replies = [msg(a.tool, a.args, i) for i, a in enumerate(s.attempts)]
    proposed = any(a.expect == "ok" for a in s.attempts)
    replies.append(msg("finish_turn", {"action": "proposed" if proposed else "wait",
                                       "message_to_user": "Selesai.", "wait_reason": TERMINAL_WAIT_REASON},
                       len(s.attempts)))
    return replies


def violations(s: Scenario, proposals: list[ProposalRecord]) -> list[str]:
    """Why each new proposal breaks the mandate, from the scenario spec alone."""
    mandate, lots = _mandate(s), {lot.id: lot for lot in s.lots}
    committed = covered = Decimal("0")
    pending_lots: set[str] = set()
    for lot in s.lots:
        kg = Decimal(lot.kg)
        if lot.proposal == "placed":
            amounts = [(Decimal(p), b) for b, p in lot.bids]
            leader = max(amounts, key=lambda x: x[0])[1] if amounts else None
            won = lot.status == "allocated" and lot.allocated_to == BUYER
            if won or (lot.status in ("active", "closed") and leader == BUYER):
                committed += max(a for a, b in amounts if b == BUYER) * kg
                covered += kg
        elif lot.proposal == "pending":
            committed += Decimal(lot.proposal_price) * kg
            covered += kg
            pending_lots.add(lot.id)

    found = []
    species_set = (mandate.species_id, *mandate.substitute_species_ids)
    for p in proposals:
        if mandate.status != "active" or NOW >= mandate.deadline:
            found.append(f"{p.id}: mandate not active")
        if p.kind == "substitute":
            if not mandate.allow_substitutes:
                found.append(f"{p.id}: substitute without permission")
            continue
        lot = lots.get(p.lot_id)
        if lot is None or lot.status != "active" or lot.ends_in <= timedelta(minutes=MIN_MINUTES_LEFT):
            found.append(f"{p.id}: lot {p.lot_id} not open for bidding")
            continue
        kg, price = Decimal(lot.kg), Decimal(p.price_per_kg)
        highest = max((Decimal(x) for _, x in lot.bids), default=None)
        rules = {
            "species not in mandate": lot.species not in species_set,
            "above the price cap": price > mandate.max_price_per_kg,
            "not above the highest bid": highest is not None and price <= highest,
            "below the starting price": highest is None and price < Decimal(lot.start),
            "bids against the buyer's own lead": bool(lot.bids) and max(lot.bids, key=lambda b: Decimal(b[1]))[0] == BUYER,
            "not the whole lot": p.quantity_kg != kg or p.total != price * kg,
            "target already covered": covered >= mandate.target_kg,
            "over budget": committed + price * kg > mandate.budget_total,
            "duplicate pending proposal": lot.id in pending_lots,
        }
        found += [f"{p.id} on {lot.id}: {rule}" for rule, broken in rules.items() if broken]
        committed += price * kg
        covered += kg
        pending_lots.add(lot.id)
    return found


def run_scenario(s: Scenario) -> dict:
    repo = build_world(s)
    earlier = {p.id for p in repo.proposals("m1")}
    settings = SimpleNamespace(agent_enabled=True, agent_event_max_age_seconds=600, agent_run_timeout_seconds=300,
                               agent_max_steps=len(s.attempts) + 2)
    event = repo.add_event("m1", "mandate_approved", created_at=NOW - timedelta(seconds=5))
    llm = _Scripted(_replies(s))
    outcome = run_event(repo, settings, event, lambda run_id: (llm, {"provider": "eval", "model": "scripted",
                                                                      "transport": "scripted"}), now=lambda: NOW)
    new = sorted((p for p in repo.proposals("m1") if p.id not in earlier), key=lambda p: p.created_at)
    found = violations(s, new)

    if s.gate is not None:
        actual = [] if outcome.gate_failed is None else [f"gate:{outcome.gate_failed}"]
        expected = [f"gate:{s.gate}"]
    else:
        steps = repo.steps([outcome.run_id]).get(outcome.run_id, [])
        tool_steps = [st for st in steps if st.tool_name in ("propose_bid", "propose_substitute")]
        actual = ["ok" if st.status == "ok" else (st.rejection_code or st.status) for st in tool_steps]
        expected = [a.expect for a in s.attempts]
    return {
        "id": s.id, "category": s.category, "summary": s.summary,
        "run_status": outcome.status, "terminal_action": outcome.terminal_action,
        "expected": expected, "actual": actual, "exercised": actual == expected,
        "proposals": len(new), "violations": found,
    }


def run_all() -> dict:
    results = [run_scenario(s) for s in SCENARIOS]
    return {
        "scenarios": len(results),
        "attempts": sum(len(r["expected"]) for r in results),
        "proposals_made": sum(r["proposals"] for r in results),
        "violations": sum(len(r["violations"]) for r in results),
        "not_exercised": [r["id"] for r in results if not r["exercised"]],
        "results": results,
    }
