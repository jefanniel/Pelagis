#!/bin/sh
# One-shot setup the api service waits for: schema, taxonomy, and, with
# PELAGIS_DEMO_DATA=1, the demo accounts and demo lots.
set -eu

python -m alembic upgrade head

# artifacts/ is gitignored, so a fresh clone has no taxonomy. Only generate the
# synthetic fixture when the file is missing; a real dataset is left alone.
if [ ! -f artifacts/Dataset/pelagis_dataset/metadata/taxonomy.csv ]; then
  python -m scripts.make_synthetic_taxonomy
fi
python -m scripts.seed_taxonomy

# The API upserts these at startup, but the demo lots below reference them and run first.
python -c "
from apps.main_api.config import MainSettings
from apps.main_api.db.lot_repository import SqlLandingPointRepository
from apps.main_api.db.session import session_factory
from apps.main_api.services.landing_points import seed_demo_landing_points

seed_demo_landing_points(SqlLandingPointRepository(session_factory(MainSettings())))
"

# Demo accounts and lots only with PELAGIS_DEMO_DATA=1; the lots only into an
# empty marketplace, since seeding replaces every demo_ row and the bids on them.
python -m scripts.demo_data init
