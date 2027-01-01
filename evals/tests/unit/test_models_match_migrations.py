"""Indexes and unique constraints: the models declare what the migrations create.

`alembic check` compares the rest against a live database; this part needs none."""

import contextlib
import io
import re
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import UniqueConstraint

from apps.main_api.db import models

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def migration_sql():
    out = io.StringIO()
    config = Config(str(ROOT / "alembic.ini"), output_buffer=out)
    config.set_main_option("script_location", str(ROOT / "alembic"))
    with contextlib.redirect_stdout(io.StringIO()):
        command.upgrade(config, "head", sql=True)
    return out.getvalue()


def test_the_models_declare_the_indexes_the_migrations_create(migration_sql):
    migrated = {}
    for m in re.finditer(r"CREATE (UNIQUE )?INDEX (\w+) ON (\w+)|DROP INDEX (\w+)", migration_sql):
        if m[4]:
            migrated.pop(m[4], None)
        else:
            migrated[m[2]] = (m[3], bool(m[1]))
    declared = {index.name: (table.name, bool(index.unique))
                for table in models.Base.metadata.tables.values() for index in table.indexes}
    assert declared == migrated


def test_the_species_label_is_unique_by_the_constraint_the_migration_names():
    names = {c.name for c in models.FishSpecies.__table__.constraints if isinstance(c, UniqueConstraint)}
    assert names == {"uq_fish_species_normalized_label"}
