"""agent_events: substitute_approved and proposal_expired

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-20

Two changes used to alter what the agent may do without waking it: the buyer
approving a substitute species (new lots to look at) and pending proposals
expiring undecided (their kilos and budget free again). Both now write an
event in the same transaction.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD = "'mandate_approved', 'mandate_resumed', 'outbid', 'new_lot', 'proposal_rejected', 'recheck_failed'"
_NEW = _OLD + ", 'substitute_approved', 'proposal_expired'"


def upgrade() -> None:
    op.drop_constraint("ck_agent_events_type", "agent_events", type_="check")
    op.create_check_constraint("ck_agent_events_type", "agent_events", f"type IN ({_NEW})")


def downgrade() -> None:
    op.execute("DELETE FROM agent_events WHERE type IN ('substitute_approved', 'proposal_expired')")
    op.drop_constraint("ck_agent_events_type", "agent_events", type_="check")
    op.create_check_constraint("ck_agent_events_type", "agent_events", f"type IN ({_OLD})")
