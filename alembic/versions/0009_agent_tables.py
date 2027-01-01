"""buyer procurement agent tables

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-19

Mandates, the agent's event outbox, runs and steps, bid proposals and web-push
subscriptions (docs/agent-plan.md section 1). No existing table changes.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _now() -> sa.Column:
    return sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    op.create_table(
        "mandates",
        sa.Column("id", sa.String(length=120), primary_key=True),
        sa.Column("buyer_id", sa.String(length=120), nullable=False),
        sa.Column("species_id", sa.String(length=80), sa.ForeignKey("fish_species.id"), nullable=False),
        sa.Column("instruction_text", sa.Text()),
        sa.Column("target_kg", sa.Numeric(12, 3), nullable=False),
        sa.Column("max_price_per_kg", sa.Numeric(12, 2), nullable=False),
        sa.Column("budget_total", sa.Numeric(12, 2), nullable=False),
        sa.Column("deadline", sa.DateTime(timezone=True), nullable=False),
        sa.Column("allow_substitutes", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("max_turns", sa.Integer(), nullable=False, server_default="20"),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        _now(),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "status IN ('draft', 'active', 'completed', 'expired', 'paused', 'cancelled')", name="ck_mandates_status"
        ),
        sa.CheckConstraint("target_kg > 0", name="ck_mandates_target_positive"),
        sa.CheckConstraint("max_price_per_kg > 0", name="ck_mandates_price_positive"),
        sa.CheckConstraint("budget_total > 0", name="ck_mandates_budget_positive"),
        sa.CheckConstraint("max_turns > 0", name="ck_mandates_max_turns_positive"),
    )
    op.create_index("ix_mandates_buyer_status", "mandates", ["buyer_id", "status"])
    op.create_index("ix_mandates_species_status", "mandates", ["species_id", "status"])

    op.create_table(
        "mandate_substitutes",
        sa.Column("mandate_id", sa.String(length=120), sa.ForeignKey("mandates.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("species_id", sa.String(length=80), sa.ForeignKey("fish_species.id"), primary_key=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "agent_events",
        sa.Column("id", sa.String(length=120), primary_key=True),
        sa.Column("mandate_id", sa.String(length=120), sa.ForeignKey("mandates.id", ondelete="CASCADE"), nullable=False),
        sa.Column("type", sa.String(length=40), nullable=False),
        sa.Column("payload", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        _now(),
        sa.Column("claimed_at", sa.DateTime(timezone=True)),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("processed_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "type IN ('mandate_approved', 'mandate_resumed', 'outbid', 'new_lot', 'proposal_rejected', "
            "'recheck_failed')",
            name="ck_agent_events_type",
        ),
    )
    op.create_index("ix_agent_events_mandate_id", "agent_events", ["mandate_id"])
    op.create_index(
        "ix_agent_events_unprocessed", "agent_events", ["created_at"], postgresql_where=sa.text("processed_at IS NULL")
    )

    op.create_table(
        "agent_runs",
        sa.Column("id", sa.String(length=120), primary_key=True),
        sa.Column("mandate_id", sa.String(length=120), sa.ForeignKey("mandates.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_id", sa.String(length=120), sa.ForeignKey("agent_events.id", ondelete="SET NULL")),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("gate_result", JSONB()),
        sa.Column("terminal_action", sa.String(length=20)),
        sa.Column("message_to_user", sa.Text()),
        sa.Column("model", sa.String(length=80)),
        sa.Column("prompt_version", sa.String(length=40)),
        sa.Column("input_tokens", sa.Integer()),
        sa.Column("output_tokens", sa.Integer()),
        sa.Column("cost_usd", sa.Numeric(10, 6)),
        sa.Column("latency_ms", sa.Integer()),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("error", sa.Text()),
        sa.CheckConstraint(
            "status IN ('skipped_by_gate', 'running', 'completed', 'failed')", name="ck_agent_runs_status"
        ),
        sa.CheckConstraint(
            "terminal_action IS NULL OR terminal_action IN "
            "('proposed', 'wait', 'ask_user', 'escalate', 'done', 'forced_escalate')",
            name="ck_agent_runs_terminal_action",
        ),
    )
    op.create_index("ix_agent_runs_mandate_id", "agent_runs", ["mandate_id"])
    # One run in progress per mandate (gate check 7).
    op.create_index(
        "uq_agent_runs_one_running", "agent_runs", ["mandate_id"], unique=True,
        postgresql_where=sa.text("status = 'running'"),
    )

    op.create_table(
        "agent_steps",
        sa.Column("id", sa.String(length=120), primary_key=True),
        sa.Column("run_id", sa.String(length=120), sa.ForeignKey("agent_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("step_index", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("tool_name", sa.String(length=60)),
        sa.Column("args", JSONB()),
        sa.Column("result", JSONB()),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("rejection_code", sa.String(length=60)),
        sa.Column("latency_ms", sa.Integer()),
        _now(),
        sa.CheckConstraint("kind IN ('model_call', 'tool_call', 'screener')", name="ck_agent_steps_kind"),
        sa.CheckConstraint("status IN ('ok', 'rejected', 'error')", name="ck_agent_steps_status"),
        sa.UniqueConstraint("run_id", "step_index", name="uq_agent_steps_run_index"),
    )

    op.create_table(
        "bid_proposals",
        sa.Column("id", sa.String(length=120), primary_key=True),
        sa.Column("mandate_id", sa.String(length=120), sa.ForeignKey("mandates.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", sa.String(length=120), sa.ForeignKey("agent_runs.id", ondelete="SET NULL")),
        sa.Column("kind", sa.String(length=20), nullable=False, server_default="bid"),
        sa.Column("lot_id", sa.String(length=120), sa.ForeignKey("lots.id")),
        sa.Column("substitute_species_id", sa.String(length=80), sa.ForeignKey("fish_species.id")),
        sa.Column("buyer_id", sa.String(length=120), nullable=False),
        sa.Column("price_per_kg", sa.Numeric(12, 2)),
        sa.Column("quantity_kg", sa.Numeric(12, 3)),
        sa.Column("total", sa.Numeric(12, 2)),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("evidence", JSONB()),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("failure_code", sa.String(length=60)),
        sa.Column("placed_bid_id", sa.String(length=120), sa.ForeignKey("bids.id")),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        _now(),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "status IN ('pending', 'placed', 'rejected_by_user', 'failed_recheck', 'expired')",
            name="ck_bid_proposals_status",
        ),
        sa.CheckConstraint("kind IN ('bid', 'substitute')", name="ck_bid_proposals_kind"),
        sa.CheckConstraint(
            "(kind = 'bid' AND lot_id IS NOT NULL AND price_per_kg IS NOT NULL AND quantity_kg IS NOT NULL "
            "AND total IS NOT NULL) OR (kind = 'substitute' AND substitute_species_id IS NOT NULL)",
            name="ck_bid_proposals_kind_fields",
        ),
        sa.CheckConstraint("price_per_kg IS NULL OR price_per_kg > 0", name="ck_bid_proposals_price_positive"),
    )
    op.create_index("ix_bid_proposals_mandate_id", "bid_proposals", ["mandate_id"])
    op.create_index("ix_bid_proposals_buyer_status", "bid_proposals", ["buyer_id", "status"])
    op.create_index(
        "uq_bid_proposals_pending_lot", "bid_proposals", ["mandate_id", "lot_id"], unique=True,
        postgresql_where=sa.text("status = 'pending' AND lot_id IS NOT NULL"),
    )

    op.create_table(
        "push_subscriptions",
        sa.Column("id", sa.String(length=120), primary_key=True),
        sa.Column("buyer_id", sa.String(length=120), nullable=False),
        sa.Column("endpoint", sa.Text(), nullable=False),
        sa.Column("keys", JSONB(), nullable=False),
        _now(),
        sa.UniqueConstraint("endpoint", name="uq_push_subscriptions_endpoint"),
    )
    op.create_index("ix_push_subscriptions_buyer_id", "push_subscriptions", ["buyer_id"])


def downgrade() -> None:
    op.drop_table("push_subscriptions")
    op.drop_table("bid_proposals")
    op.drop_table("agent_steps")
    op.drop_table("agent_runs")
    op.drop_table("agent_events")
    op.drop_table("mandate_substitutes")
    op.drop_table("mandates")
