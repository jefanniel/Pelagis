"""Where a mandate stands: kg won, leading and pending, money committed, budget left.

Every number the agent, the gate, approval recheck and the status page show
comes from here, computed from repository rows and never from model text
(spec principle 4). Only lots the mandate touched count: a lot is touched once
one of the mandate's proposals on it was placed. A buyer's manual bids on
other lots never count.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from apps.main_api.agent.records import MandateRecord, ProposalRecord, TouchedLot

CENT = Decimal("0.01")
GRAM = Decimal("0.001")


def money(value: Decimal) -> Decimal:
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def kilos(value: Decimal) -> Decimal:
    return Decimal(value).quantize(GRAM, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class MandateStatus:
    kg_won: Decimal
    kg_leading: Decimal
    kg_pending: Decimal
    committed: Decimal
    budget_remaining: Decimal
    remaining_kg: Decimal
    deadline: datetime
    turns_left: int

    def as_dict(self) -> dict:
        return {
            "kg_won": str(self.kg_won),
            "kg_leading": str(self.kg_leading),
            "kg_pending": str(self.kg_pending),
            "committed": str(self.committed),
            "budget_remaining": str(self.budget_remaining),
            "remaining_kg": str(self.remaining_kg),
            "deadline": self.deadline.isoformat(),
            "turns_left": self.turns_left,
        }


def may_cover(kg: Decimal, remaining_kg: Decimal) -> bool:
    """May one more whole lot of `kg` be taken with `remaining_kg` left to buy?

    Yes when it fits, or when going over lands at least as close to the target
    as stopping short would."""
    return remaining_kg > 0 and kg - remaining_kg <= remaining_kg


def is_won(lot: TouchedLot, buyer_id: str) -> bool:
    return lot.status == "allocated" and lot.allocated_buyer_id == buyer_id


def is_leading(lot: TouchedLot, buyer_id: str) -> bool:
    # An active lot past its end is closed in all but the column; both count.
    return lot.status in ("active", "closed") and lot.leader_buyer_id == buyer_id


def live_pending(proposals: list[ProposalRecord], now: datetime) -> list[ProposalRecord]:
    """Pending bid proposals that can still be approved."""
    return [
        p for p in proposals
        if p.kind == "bid" and p.status == "pending" and (p.expires_at is None or p.expires_at > now)
    ]


def mandate_status(
    mandate: MandateRecord,
    touched: list[TouchedLot],
    proposals: list[ProposalRecord],
    counted_runs: int,
    now: datetime,
) -> MandateStatus:
    """`proposals` may hold any of the mandate's proposals; only live pending ones count."""
    kg_won = kg_leading = committed = Decimal("0")
    for lot in touched:
        won, leading = is_won(lot, mandate.buyer_id), is_leading(lot, mandate.buyer_id)
        if not (won or leading):
            # Lost or never led: the commitment on this lot is released.
            continue
        if won:
            kg_won += lot.quantity_kg
        else:
            kg_leading += lot.quantity_kg
        committed += (lot.buyer_max_bid or Decimal("0")) * lot.quantity_kg
    pending = live_pending(proposals, now)
    kg_pending = sum((p.quantity_kg or Decimal("0") for p in pending), Decimal("0"))
    committed += sum((p.total or Decimal("0") for p in pending), Decimal("0"))
    committed = money(committed)
    return MandateStatus(
        kg_won=kilos(kg_won),
        kg_leading=kilos(kg_leading),
        kg_pending=kilos(kg_pending),
        committed=committed,
        budget_remaining=money(mandate.budget_total - committed),
        # Whole lots can cover more than the target; nothing is left then, not a negative.
        remaining_kg=kilos(max(Decimal("0"), mandate.target_kg - kg_won - kg_leading - kg_pending)),
        deadline=mandate.deadline,
        turns_left=max(0, mandate.max_turns - counted_runs),
    )


def percentile(sorted_values: list[Decimal], q: float) -> Decimal:
    """Linear interpolation between closest ranks, as PostgreSQL percentile_cont."""
    if not sorted_values:
        raise ValueError("no values")
    position = (len(sorted_values) - 1) * Decimal(str(q))
    lower = int(position)
    upper = min(lower + 1, len(sorted_values) - 1)
    fraction = position - lower
    return sorted_values[lower] + (sorted_values[upper] - sorted_values[lower]) * fraction


def price_stats(prices: list[Decimal]) -> dict:
    """n, median, p25, p75 of winning prices per kg. Below 3 lots: no numbers."""
    values = sorted(Decimal(p) for p in prices)
    if len(values) < 3:
        return {"n": len(values), "insufficient_data": True}
    return {
        "n": len(values),
        "insufficient_data": False,
        "median_per_kg": str(money(percentile(values, 0.5))),
        "p25_per_kg": str(money(percentile(values, 0.25))),
        "p75_per_kg": str(money(percentile(values, 0.75))),
    }
