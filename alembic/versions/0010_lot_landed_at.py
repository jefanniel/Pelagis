"""lots.landed_at

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-19

When the catch came ashore, entered by the operator at publication (agent plan
decision 1). Nullable: existing lots and catches with an unknown landing time
show their publish time instead.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("lots", sa.Column("landed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("lots", "landed_at")
