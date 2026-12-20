from datetime import datetime
from decimal import Decimal

from pgvector.sqlalchemy import Vector
from sqlalchemy import Boolean, CheckConstraint, DateTime, Float, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from apps.main_api.db.base import Base


class FishSpecies(Base):
    __tablename__ = "fish_species"
    __table_args__ = (UniqueConstraint("normalized_label", name="uq_fish_species_normalized_label"),)

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    normalized_label: Mapped[str] = mapped_column(String(80), index=True)
    common_name_id: Mapped[str] = mapped_column(String(120), nullable=False)
    scientific_name: Mapped[str | None] = mapped_column(String(160))
    taxonomic_rank: Mapped[str] = mapped_column(String(40), nullable=False)
    taxonomy_status: Mapped[str] = mapped_column(String(80), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)


class KnowledgeSource(Base):
    __tablename__ = "knowledge_sources"
    __table_args__ = (
        CheckConstraint("verification_status IN ('candidate', 'verified')", name="ck_knowledge_sources_verification_status"),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    source_type: Mapped[str] = mapped_column(String(40), nullable=False)
    url: Mapped[str | None] = mapped_column(Text)
    publisher: Mapped[str | None] = mapped_column(String(160))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verification_status: Mapped[str] = mapped_column(String(20), nullable=False)


class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunks"
    __table_args__ = (
        CheckConstraint(
            "category IN ('identity', 'physical_characteristics', 'taste_texture', "
            "'processing_methods', 'commercial_uses', 'substitutes')",
            name="ck_knowledge_chunks_category",
        ),
        CheckConstraint("verification_status IN ('candidate', 'verified')", name="ck_knowledge_chunks_verification_status"),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    species_id: Mapped[str] = mapped_column(ForeignKey("fish_species.id"), index=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("knowledge_sources.id"), index=True)
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float]] = mapped_column(Vector(768), nullable=False)
    embedding_model: Mapped[str] = mapped_column(String(160), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Prediction(Base):
    __tablename__ = "predictions"
    __table_args__ = (
        CheckConstraint("verification_status IN ('pending', 'confirmed', 'corrected')", name="ck_predictions_verification_status"),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    image_reference: Mapped[str] = mapped_column(Text, nullable=False)
    predicted_species_id: Mapped[str] = mapped_column(ForeignKey("fish_species.id"), index=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    top_candidates: Mapped[list[dict[str, object]]] = mapped_column(JSONB, nullable=False)
    model_version: Mapped[str] = mapped_column(String(40), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(20), nullable=False)
    verified_species_id: Mapped[str | None] = mapped_column(ForeignKey("fish_species.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LandingPoint(Base):
    __tablename__ = "landing_points"

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)


class Lot(Base):
    __tablename__ = "lots"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'active', 'closed', 'allocated')",
            name="ck_lots_status",
        ),
        CheckConstraint("quantity_kg > 0", name="ck_lots_quantity_positive"),
        CheckConstraint("starting_price_per_kg > 0", name="ck_lots_price_positive"),
        CheckConstraint("auction_ends_at > auction_starts_at", name="ck_lots_auction_window"),
        CheckConstraint("size_category IN ('S', 'M', 'L')", name="ck_lots_size_category"),
        UniqueConstraint("public_slug", name="uq_lots_public_slug"),
        # One catch publishes once, as a batch of lots numbered 1..batch_size,
        # each its own auction. A second publish of the catch collides on lot 1.
        UniqueConstraint("prediction_id", "batch_index", name="uq_lots_prediction_batch"),
        CheckConstraint("batch_index BETWEEN 1 AND batch_size", name="ck_lots_batch_index"),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    # No index=True: uq_lots_prediction_batch leads with this column.
    prediction_id: Mapped[str] = mapped_column(ForeignKey("predictions.id"), nullable=False)
    operator_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    species_id: Mapped[str] = mapped_column(ForeignKey("fish_species.id"), nullable=False, index=True)
    landing_point_id: Mapped[str] = mapped_column(ForeignKey("landing_points.id"), nullable=False)
    quantity_kg: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    size_category: Mapped[str] = mapped_column(String(1), nullable=False)
    starting_price_per_kg: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    auction_starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    auction_ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    knowledge_snapshot: Mapped[dict | None] = mapped_column(JSONB)
    public_slug: Mapped[str] = mapped_column(String(160), nullable=False)
    allocated_buyer_id: Mapped[str | None] = mapped_column(String(120))
    seller_fisher_group: Mapped[str | None] = mapped_column(String(160))
    batch_index: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    batch_size: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    # When the catch came ashore; None when the operator did not know.
    landed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Bid(Base):
    __tablename__ = "bids"
    __table_args__ = (
        CheckConstraint("amount_per_kg > 0", name="ck_bids_amount_positive"),
        Index("ix_bids_lot_id_created_at", "lot_id", text("created_at DESC")),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    lot_id: Mapped[str] = mapped_column(ForeignKey("lots.id"), nullable=False)
    buyer_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    amount_per_kg: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BuyerPreference(Base):
    __tablename__ = "buyer_preferences"

    buyer_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    business_type: Mapped[str] = mapped_column(String(80), nullable=False)
    intended_uses: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    characteristics: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    max_price_per_kg: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    min_quantity_kg: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)


class KnowledgeJob(Base):
    __tablename__ = "knowledge_jobs"
    __table_args__ = (
        CheckConstraint("status IN ('processing', 'completed', 'failed')", name="ck_knowledge_jobs_status"),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    prediction_id: Mapped[str] = mapped_column(ForeignKey("predictions.id", ondelete="CASCADE"), nullable=False, index=True)
    species_id: Mapped[str] = mapped_column(ForeignKey("fish_species.id"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    expert_outputs: Mapped[dict | None] = mapped_column(JSONB)
    critic_feedback: Mapped[str | None] = mapped_column(Text)
    final_card: Mapped[dict | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    trace: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CommercialBuyerReview(Base):
    __tablename__ = "commercial_buyer_reviews"
    __table_args__ = (
        CheckConstraint(
            "processing_suitability BETWEEN 1 AND 5",
            name="ck_reviews_suitability_range",
        ),
        # One review per buyer per lot: post-use feedback, not a comment thread.
        UniqueConstraint("lot_id", "buyer_id", name="uq_reviews_lot_buyer"),
        # Reviews are read by species so one buyer's experience reaches every
        # auction for that fish, including lots from a different fisher group.
        Index("ix_reviews_species_created_at", "species_id", text("created_at DESC")),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    lot_id: Mapped[str] = mapped_column(ForeignKey("lots.id"), nullable=False, index=True)
    species_id: Mapped[str] = mapped_column(ForeignKey("fish_species.id"), nullable=False)
    buyer_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    actual_use: Mapped[str] = mapped_column(String(120), nullable=False)
    processing_suitability: Mapped[int] = mapped_column(Integer, nullable=False)
    substitute_acceptance: Mapped[bool | None] = mapped_column(Boolean)
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('operator', 'buyer')", name="ck_users_role"),
        UniqueConstraint("username", name="uq_users_username"),
    )

    # Lots, bids and preferences store this id as a plain string, not a foreign
    # key: the seeded demo ids (op_rian, buyer_dewi) predate this table.
    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    username: Mapped[str] = mapped_column(String(32), nullable=False)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# --- Buyer procurement agent (docs/agent-plan.md) --------------------------

MANDATE_STATUSES = ("draft", "active", "completed", "expired", "paused", "cancelled")
AGENT_EVENT_TYPES = ("mandate_approved", "mandate_resumed", "outbid", "new_lot", "proposal_rejected", "recheck_failed",
                     "substitute_approved", "proposal_expired")
AGENT_RUN_STATUSES = ("skipped_by_gate", "running", "completed", "failed")
RUN_FAILURE_KINDS = ("provider", "internal")
TERMINAL_ACTIONS = ("proposed", "wait", "ask_user", "escalate", "done", "forced_escalate")
PROPOSAL_STATUSES = ("pending", "placed", "rejected_by_user", "failed_recheck", "expired")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Mandate(Base):
    """What a buyer has asked the agent to buy. The agent reads these fields,
    never the free-text instruction."""

    __tablename__ = "mandates"
    __table_args__ = (
        CheckConstraint(_in("status", MANDATE_STATUSES), name="ck_mandates_status"),
        CheckConstraint("target_kg > 0", name="ck_mandates_target_positive"),
        CheckConstraint("max_price_per_kg > 0", name="ck_mandates_price_positive"),
        CheckConstraint("budget_total > 0", name="ck_mandates_budget_positive"),
        CheckConstraint("max_turns > 0", name="ck_mandates_max_turns_positive"),
        Index("ix_mandates_buyer_status", "buyer_id", "status"),
        Index("ix_mandates_species_status", "species_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    buyer_id: Mapped[str] = mapped_column(String(120), nullable=False)
    species_id: Mapped[str] = mapped_column(ForeignKey("fish_species.id"), nullable=False)
    instruction_text: Mapped[str | None] = mapped_column(Text)
    target_kg: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    max_price_per_kg: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    budget_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    allow_substitutes: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    max_turns: Mapped[int] = mapped_column(Integer, nullable=False, default=20, server_default="20")
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class MandateSubstitute(Base):
    """A substitute species the buyer approved. Written only by a buyer action."""

    __tablename__ = "mandate_substitutes"

    mandate_id: Mapped[str] = mapped_column(ForeignKey("mandates.id", ondelete="CASCADE"), primary_key=True)
    species_id: Mapped[str] = mapped_column(ForeignKey("fish_species.id"), primary_key=True)
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AgentEvent(Base):
    """Outbox: written in the same transaction as the change it reports."""

    __tablename__ = "agent_events"
    __table_args__ = (
        CheckConstraint(_in("type", AGENT_EVENT_TYPES), name="ck_agent_events_type"),
        Index("ix_agent_events_unprocessed", "created_at", postgresql_where=text("processed_at IS NULL")),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    mandate_id: Mapped[str] = mapped_column(ForeignKey("mandates.id", ondelete="CASCADE"), nullable=False, index=True)
    type: Mapped[str] = mapped_column(String(40), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Lease: a worker claims in a short transaction and processes outside it.
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AgentRun(Base):
    __tablename__ = "agent_runs"
    __table_args__ = (
        CheckConstraint(_in("status", AGENT_RUN_STATUSES), name="ck_agent_runs_status"),
        CheckConstraint(
            f"terminal_action IS NULL OR {_in('terminal_action', TERMINAL_ACTIONS)}",
            name="ck_agent_runs_terminal_action",
        ),
        CheckConstraint(f"failure_kind IS NULL OR {_in('failure_kind', RUN_FAILURE_KINDS)}",
                        name="ck_agent_runs_failure_kind"),
        # One run in progress per mandate (gate check 7). Replaces an advisory
        # lock, which would hold a transaction open across every LLM call.
        Index("uq_agent_runs_one_running", "mandate_id", unique=True, postgresql_where=text("status = 'running'")),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    mandate_id: Mapped[str] = mapped_column(ForeignKey("mandates.id", ondelete="CASCADE"), nullable=False, index=True)
    event_id: Mapped[str | None] = mapped_column(ForeignKey("agent_events.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    gate_result: Mapped[dict | None] = mapped_column(JSONB)
    terminal_action: Mapped[str | None] = mapped_column(String(20))
    message_to_user: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(String(80))
    prompt_version: Mapped[str | None] = mapped_column(String(40))
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 6))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    # provider: an outage, timeout or 5xx, which does not use a turn; internal: anything else.
    failure_kind: Mapped[str | None] = mapped_column(String(20))


class AgentStep(Base):
    __tablename__ = "agent_steps"
    __table_args__ = (
        CheckConstraint("kind IN ('model_call', 'tool_call', 'screener')", name="ck_agent_steps_kind"),
        CheckConstraint("status IN ('ok', 'rejected', 'error')", name="ck_agent_steps_status"),
        UniqueConstraint("run_id", "step_index", name="uq_agent_steps_run_index"),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("agent_runs.id", ondelete="CASCADE"), nullable=False)
    step_index: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    tool_name: Mapped[str | None] = mapped_column(String(60))
    args: Mapped[dict | None] = mapped_column(JSONB)
    result: Mapped[dict | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    rejection_code: Mapped[str | None] = mapped_column(String(60))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BidProposal(Base):
    """A bid the agent suggests. Only the buyer's approval turns it into a bid."""

    __tablename__ = "bid_proposals"
    __table_args__ = (
        CheckConstraint(_in("status", PROPOSAL_STATUSES), name="ck_bid_proposals_status"),
        CheckConstraint("kind IN ('bid', 'substitute')", name="ck_bid_proposals_kind"),
        # A bid proposal carries every bid field; a substitute proposal names a species instead.
        CheckConstraint(
            "(kind = 'bid' AND lot_id IS NOT NULL AND price_per_kg IS NOT NULL AND quantity_kg IS NOT NULL "
            "AND total IS NOT NULL) OR (kind = 'substitute' AND substitute_species_id IS NOT NULL)",
            name="ck_bid_proposals_kind_fields",
        ),
        CheckConstraint("price_per_kg IS NULL OR price_per_kg > 0", name="ck_bid_proposals_price_positive"),
        Index("uq_bid_proposals_pending_lot", "mandate_id", "lot_id", unique=True,
              postgresql_where=text("status = 'pending' AND lot_id IS NOT NULL")),
        Index("ix_bid_proposals_buyer_status", "buyer_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    mandate_id: Mapped[str] = mapped_column(ForeignKey("mandates.id", ondelete="CASCADE"), nullable=False, index=True)
    run_id: Mapped[str | None] = mapped_column(ForeignKey("agent_runs.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="bid", server_default="bid")
    lot_id: Mapped[str | None] = mapped_column(ForeignKey("lots.id"))
    substitute_species_id: Mapped[str | None] = mapped_column(ForeignKey("fish_species.id"))
    buyer_id: Mapped[str] = mapped_column(String(120), nullable=False)
    price_per_kg: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    quantity_kg: Mapped[Decimal | None] = mapped_column(Numeric(12, 3))
    total: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    evidence: Mapped[dict | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    failure_code: Mapped[str | None] = mapped_column(String(60))
    placed_bid_id: Mapped[str | None] = mapped_column(ForeignKey("bids.id"))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PushSubscription(Base):
    __tablename__ = "push_subscriptions"
    __table_args__ = (UniqueConstraint("endpoint", name="uq_push_subscriptions_endpoint"),)

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    buyer_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    endpoint: Mapped[str] = mapped_column(Text, nullable=False)
    keys: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
