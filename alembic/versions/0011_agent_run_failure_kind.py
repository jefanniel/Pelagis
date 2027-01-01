"""agent_runs.failure_kind

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-20

Why a failed run failed: `provider` (an outage, a timeout, a 5xx from the model
provider) or `internal` (anything else). Provider failures do not count toward
a mandate's max_turns; the worker's three attempts and the buyer notification
already cap them. Null for runs that did not fail, and for runs from before.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("agent_runs", sa.Column("failure_kind", sa.String(20), nullable=True))
    op.create_check_constraint("ck_agent_runs_failure_kind", "agent_runs",
                               "failure_kind IS NULL OR failure_kind IN ('provider', 'internal')")


def downgrade() -> None:
    op.drop_constraint("ck_agent_runs_failure_kind", "agent_runs", type_="check")
    op.drop_column("agent_runs", "failure_kind")
