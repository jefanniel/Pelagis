"""Plain records the agent code works on. Repositories (SQL and in-memory) return
these, so accounting, the gate and the tools never touch the ORM."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True)
class MandateRecord:
    id: str
    buyer_id: str
    species_id: str
    target_kg: Decimal
    max_price_per_kg: Decimal
    budget_total: Decimal
    deadline: datetime
    status: str
    allow_substitutes: bool = False
    max_turns: int = 20
    instruction_text: str | None = None
    approved_at: datetime | None = None
    created_at: datetime | None = None
    substitute_species_ids: tuple[str, ...] = ()

    @property
    def species_set(self) -> tuple[str, ...]:
        """Species the agent may act on: the mandate's own plus approved substitutes."""
        return (self.species_id, *self.substitute_species_ids)


@dataclass(frozen=True)
class EventRecord:
    id: str
    mandate_id: str
    type: str
    payload: dict
    created_at: datetime
    processed_at: datetime | None = None
    claimed_at: datetime | None = None
    attempts: int = 0


@dataclass(frozen=True)
class TouchedLot:
    """A lot the mandate placed a bid on, as accounting needs it."""

    lot_id: str
    quantity_kg: Decimal
    status: str
    auction_ends_at: datetime
    allocated_buyer_id: str | None
    leader_buyer_id: str | None  # highest bid, earliest on a tie
    buyer_max_bid: Decimal | None  # the mandate buyer's own highest bid on the lot


@dataclass(frozen=True)
class ProposalRecord:
    id: str
    mandate_id: str
    buyer_id: str
    kind: str
    status: str
    lot_id: str | None = None
    substitute_species_id: str | None = None
    price_per_kg: Decimal | None = None
    quantity_kg: Decimal | None = None
    total: Decimal | None = None
    reason: str = ""
    evidence: dict | None = None
    run_id: str | None = None
    failure_code: str | None = None
    placed_bid_id: str | None = None
    expires_at: datetime | None = None
    created_at: datetime | None = None
    decided_at: datetime | None = None


@dataclass(frozen=True)
class LotView:
    """An auction lot as the agent's tools read it."""

    id: str
    species_id: str
    quantity_kg: Decimal
    size_category: str
    starting_price_per_kg: Decimal
    status: str
    auction_starts_at: datetime
    auction_ends_at: datetime
    landing_point_id: str
    landing_point_name: str | None = None
    highest_per_kg: Decimal | None = None
    leader_buyer_id: str | None = None
    allocated_buyer_id: str | None = None
    seller_fisher_group: str | None = None
    knowledge_snapshot: dict | None = None
    landed_at: datetime | None = None


@dataclass(frozen=True)
class BidView:
    buyer_id: str
    amount_per_kg: Decimal
    created_at: datetime
    id: str = ""


@dataclass(frozen=True)
class ReviewView:
    processing_suitability: int
    actual_use: str
    comment: str | None = None
    substitute_acceptance: bool | None = None
    created_at: datetime | None = None


@dataclass(frozen=True)
class SpeciesView:
    id: str
    normalized_label: str
    common_name_id: str


@dataclass(frozen=True)
class StepRecord:
    run_id: str
    step_index: int
    kind: str  # model_call | tool_call | screener
    status: str  # ok | rejected | error
    tool_name: str | None = None
    args: dict | None = None
    result: dict | None = None
    rejection_code: str | None = None
    latency_ms: int | None = None
    created_at: datetime | None = None
    id: str = ""


@dataclass
class RunRecord:
    id: str
    mandate_id: str
    event_id: str | None
    status: str
    gate_result: dict | None = None
    terminal_action: str | None = None
    message_to_user: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    extra: dict = field(default_factory=dict)
    model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: Decimal | None = None
    latency_ms: int | None = None
    error: str | None = None
    failure_kind: str | None = None


class MandateTransitionInvalid(Exception):
    """The mandate is not in a status this change starts from. Maps to HTTP 409."""

    def __init__(self, mandate_id: str, status: str, to: str):
        super().__init__(f"mandate {mandate_id!r} is {status}; cannot become {to}")
        self.status = status
        self.to = to


# Which statuses each buyer action starts from, and the event it writes in the
# same transaction (outbox). Cancelling also expires the mandate's pending proposals.
TRANSITIONS = {
    "approve": (("draft",), "active", "mandate_approved"),
    "pause": (("active",), "paused", None),
    "resume": (("paused",), "active", "mandate_resumed"),
    "cancel": (("draft", "active", "paused"), "cancelled", None),
}


class DuplicateProposal(Exception):
    """A pending proposal for this mandate and lot already exists (uq_bid_proposals_pending_lot)."""


class MandateNotActive(Exception):
    """The mandate left `active` (the buyer paused or cancelled it) while the run was going."""

    def __init__(self, mandate_id: str, status: str):
        super().__init__(f"mandate {mandate_id} is {status}")
        self.mandate_id, self.status = mandate_id, status
