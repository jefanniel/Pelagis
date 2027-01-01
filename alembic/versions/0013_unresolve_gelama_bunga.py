"""gelama bunga: drop the unconfirmed species from stored rows

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-22

The species behind the market name is not confirmed. New cards fail closed in
code (apps/main_api/services/unresolved.py); lots and finished knowledge jobs
stored before that still hold a card about Nibea albiflora, so it is replaced
here with the empty one.
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Written out, not imported: a migration must not change when the code does.
_CARD = {
    "common_name": "Gelama Bunga",
    "scientific_name": None,
    "taxonomy_status": "TAXONOMY_REVIEW_REQUIRED",
    "physical_characteristics": None,
    "taste": None,
    "texture": None,
    "processing_methods": [],
    "commercial_uses": [],
    "similar_or_substitute_species": [],
    "potential_buyer_segments": [],
    "limitations": [
        "Spesies ilmiah belum dipastikan. Keterangan tentang ikan ini dikosongkan "
        "sampai ada ahli yang memastikan spesiesnya."
    ],
    "sources": [],
}


def upgrade() -> None:
    op.execute(
        "UPDATE fish_species SET scientific_name = NULL, taxonomic_rank = 'UNRESOLVED', "
        "taxonomy_status = 'TAXONOMY_REVIEW_REQUIRED' WHERE id = 'species_gelama_bunga'"
    )
    for table, column in (("lots", "knowledge_snapshot"), ("knowledge_jobs", "final_card")):
        op.execute(
            sa.text(
                f"UPDATE {table} SET {column} = CAST(:card AS jsonb) "
                f"WHERE species_id = 'species_gelama_bunga' AND jsonb_typeof({column}) = 'object'"
            ).bindparams(card=json.dumps(_CARD))
        )


def downgrade() -> None:
    # The replaced cards are gone; an older version runs fine on the empty ones.
    pass
