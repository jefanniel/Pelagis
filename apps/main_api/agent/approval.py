"""Gate 2: the buyer approves or rejects a proposal (spec section 8).

The store runs approval as one transaction: lock the proposal (a second
approval of the same proposal waits, then sees it is no longer pending and
gets 409), lock the mandate and the lot, recheck, then place the bid through
the same `_place_bid_in` as POST /lots/{id}/bids. A failed recheck stores
`failed_recheck` with its code and writes a `recheck_failed` event, so the
agent can re-plan.

The recheck itself is pure, here, so the SQL store and the in-memory twin
apply the same rules. Its messages are shown to the buyer, so they are
Indonesian.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from apps.main_api.agent.accounting import may_cover
from apps.main_api.agent.records import LotView, MandateRecord, ProposalRecord

MANDATE_STATUS_ID = {
    "draft": "masih draf", "active": "aktif", "completed": "sudah selesai", "expired": "lewat tenggat",
    "paused": "sedang dijeda", "cancelled": "dibatalkan",
}


class ProposalNotFound(Exception):
    """No proposal with this id for this buyer. Maps to HTTP 404 (another buyer's looks the same)."""

    def __init__(self, proposal_id: str):
        super().__init__(f"proposal {proposal_id!r} not found")
        self.proposal_id = proposal_id


class ProposalNotPending(Exception):
    """Already approved, rejected, failed or expired. Maps to HTTP 409."""

    def __init__(self, proposal_id: str, status: str):
        super().__init__(f"proposal {proposal_id!r} is {status}, not pending")
        self.proposal_id = proposal_id
        self.status = status


@dataclass(frozen=True)
class Decision:
    proposal: ProposalRecord
    outcome: str  # placed | failed_recheck | rejected
    failure_code: str | None = None
    message: str | None = None


def rupiah(value: Decimal | int | float) -> str:
    """Rp86.000, or Rp86.000,50 when there are cents."""
    amount = Decimal(value).quantize(Decimal("0.01"))
    whole, cents = divmod(abs(amount), 1)
    text = f"{int(whole):,}".replace(",", ".")
    if cents:
        text += "," + f"{cents:.2f}"[2:]
    return ("-" if amount < 0 else "") + "Rp" + text


def kg_text(value: Decimal) -> str:
    """5 kg, 14,9 kg: no trailing zeros, decimal comma."""
    text = f"{Decimal(value):f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(".", ",") + " kg"


def recheck_bid(mandate: MandateRecord, lot: LotView | None, proposal: ProposalRecord, status,
                now: datetime) -> tuple[str, str] | None:
    """(code, message for the buyer), or None when the bid may be placed.

    `status` is the mandate's accounting with this proposal still pending, so
    its total is already in `committed`. Other pending proposals are left out of
    the kg check: only lots won or led count, so approving one at a time works."""
    if proposal.expires_at is not None and proposal.expires_at <= now:
        return "PROPOSAL_EXPIRED", "Waktu usulan sudah habis."
    if mandate.status != "active":
        return "MANDATE_NOT_ACTIVE", f"Mandat {MANDATE_STATUS_ID.get(mandate.status, mandate.status)}."
    if now >= mandate.deadline:
        return "MANDATE_EXPIRED", "Tenggat mandat sudah lewat."
    if lot is None or lot.status != "active" or now >= lot.auction_ends_at:
        return "LOT_CLOSED", "Lelang lot ini sudah selesai."
    if lot.leader_buyer_id == proposal.buyer_id:
        return "ALREADY_LEADING", "Anda sudah memimpin di lot ini."
    if lot.highest_per_kg is not None and proposal.price_per_kg <= lot.highest_per_kg:
        return "OUTBID", f"Keduluan bid lain {rupiah(lot.highest_per_kg)}/kg."
    if lot.highest_per_kg is None and proposal.price_per_kg < lot.starting_price_per_kg:
        return "BID_TOO_LOW", f"Di bawah harga awal {rupiah(lot.starting_price_per_kg)}/kg."
    if proposal.price_per_kg > mandate.max_price_per_kg:
        return "PRICE_ABOVE_CAP", f"Di atas batas harga mandat {rupiah(mandate.max_price_per_kg)}/kg."
    if status.committed > mandate.budget_total:
        return "BUDGET_EXCEEDED", (f"Anggaran mandat tidak cukup: sisa {rupiah(mandate.budget_total - status.committed + proposal.total)}, "
                                   f"usulan ini {rupiah(proposal.total)}.")
    remaining = mandate.target_kg - status.kg_won - status.kg_leading
    if not may_cover(lot.quantity_kg, remaining):
        if remaining <= 0:
            return "TARGET_EXCEEDED", "Target mandat sudah tercakup oleh lot yang Anda menangkan atau pimpin."
        return "TARGET_EXCEEDED", (f"Target mandat tinggal {kg_text(remaining)}, lot {kg_text(lot.quantity_kg)} ini "
                                   "terlalu jauh melebihinya.")
    return None


def recheck_substitute(mandate: MandateRecord, proposal: ProposalRecord, now: datetime) -> tuple[str, str] | None:
    if mandate.status != "active":
        return "MANDATE_NOT_ACTIVE", f"Mandat {MANDATE_STATUS_ID.get(mandate.status, mandate.status)}."
    if now >= mandate.deadline:
        return "MANDATE_EXPIRED", "Tenggat mandat sudah lewat."
    if not mandate.allow_substitutes:
        return "SUBSTITUTES_NOT_ALLOWED", "Mandat ini tidak mengizinkan spesies pengganti."
    return None
