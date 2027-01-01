"""The model names from .env reach columns with a length limit, which only a real
Postgres enforces. Skipped unless PELAGIS_DATABASE_URL is set; it removes its rows."""

import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete
from sqlalchemy.orm import sessionmaker

from evals.fakes import FixedCVClient, InMemoryImageStore
from evals.tests.conftest import png_bytes, sign_in

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not os.environ.get("PELAGIS_DATABASE_URL"), reason="needs PELAGIS_DATABASE_URL"),
]


@pytest.fixture
def factory():
    engine = create_engine(os.environ["PELAGIS_DATABASE_URL"])
    yield sessionmaker(bind=engine, expire_on_commit=False)
    engine.dispose()


def _example(key: str) -> str:
    lines = (Path(__file__).resolve().parents[3] / ".env.example").read_text(encoding="utf-8").splitlines()
    return next(line.split("=", 1)[1].strip() for line in lines if line.startswith(f"{key}="))


def test_a_recognised_photo_is_saved_with_the_example_model_version(factory):
    from apps.main_api.db.models import Prediction
    from apps.main_api.db.sql_repositories import SqlPredictionRepository, SqlSpeciesRepository
    from apps.main_api.main import create_main_app
    from apps.main_api.ports import AppDependencies

    version = _example("PELAGIS_CV_MODEL_VERSION")

    class ExampleCV(FixedCVClient):
        def predict(self, *args, **kwargs):
            return super().predict(*args, **kwargs).model_copy(update={"model_version": version})

    app = create_main_app(deps=AppDependencies(
        cv_client=ExampleCV("nila"), species_repo=SqlSpeciesRepository(factory),
        prediction_repo=SqlPredictionRepository(factory), image_store=InMemoryImageStore(),
        embedder=SimpleNamespace(model_name="unused"),
    ))
    with TestClient(app, raise_server_exceptions=False) as client:
        sign_in(client)
        response = client.post("/api/v1/fish/identify", files={"file": ("f.png", png_bytes(), "image/png")})
    assert response.status_code == 200, response.text
    with factory() as session:
        row = session.get(Prediction, response.json()["prediction_id"])
        assert row.model_version == version
        session.delete(row)
        session.commit()


def test_an_agent_run_keeps_the_longest_model_the_deploy_check_allows(factory):
    from apps.main_api.agent.records import MandateRecord
    from apps.main_api.db.agent_repository import SqlAgentRepository
    from apps.main_api.db.models import AgentEvent, AgentRun, Mandate

    repo, key = SqlAgentRepository(factory), f"test_model_{uuid4().hex[:8]}"
    repo.create_mandate(MandateRecord(
        id=key, buyer_id="buyer_model_test", species_id="species_nila", target_kg=Decimal("10"),
        max_price_per_kg=Decimal("50000"), budget_total=Decimal("500000"),
        deadline=datetime.now(timezone.utc) + timedelta(days=1), status="active",
    ))
    try:
        run = repo.try_start_run(key, None, {"passed": True})
        label = f"openai_compatible/{'m' * 165}/chat_completions"
        repo.finish_run(run.id, "completed", model=label)
        assert repo.runs(key)[0].model == label
    finally:
        with factory() as session:
            for table, column in ((AgentRun, AgentRun.mandate_id), (AgentEvent, AgentEvent.mandate_id), (Mandate, Mandate.id)):
                session.execute(delete(table).where(column == key))
            session.commit()
