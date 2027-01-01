"""room for configured model names

Revision ID: 0014
Revises: 0013
Create Date: 2027-01-02

predictions.model_version (40) stores PELAGIS_CV_MODEL_VERSION, and the value in
.env.example is 44 characters, so saving any recognised photo failed.
agent_runs.model (80) stores provider/model/transport, whose fixed parts alone
can take 35. scripts/deploy_check.sh holds the same limits.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("predictions", "model_version", existing_type=sa.String(40), type_=sa.String(160),
                    existing_nullable=False)
    op.alter_column("agent_runs", "model", existing_type=sa.String(80), type_=sa.String(200), existing_nullable=True)


def downgrade() -> None:
    # Longer names are cut: Postgres refuses to narrow a column that holds them.
    op.alter_column("agent_runs", "model", existing_type=sa.String(200), type_=sa.String(80), existing_nullable=True,
                    postgresql_using="left(model, 80)")
    op.alter_column("predictions", "model_version", existing_type=sa.String(160), type_=sa.String(40),
                    existing_nullable=False, postgresql_using="left(model_version, 40)")
