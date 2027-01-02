"""A fish card that fails tells the client a plain reason and an id. The error
itself stays in the server log, under that id."""

import json
import logging
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from apps.main_api.errors import CARD_INVALID, CARD_UNAVAILABLE
from apps.main_api.main import create_main_app
from apps.main_api.ports import AppDependencies
from apps.main_api.services import workflow
from apps.main_api.services.orchestrator import clear_card_cache
from evals.corpus import species_records
from evals.fakes import (
    FixedCVClient,
    InMemoryImageStore,
    InMemoryJobRepository,
    InMemoryPredictionRepository,
    InMemorySpeciesRepository,
)
from evals.tests.conftest import png_bytes, sign_in
from evals.tests.unit.test_workflow import EVIDENCE, TASTE

RAW = "cannot reach https://gateway.internal:8443/v1 with key sk-secret"


class DownModel:
    """Every call fails, as when the provider is down."""

    def invoke(self, prompt):
        raise ConnectionError(RAW)


class VerifierDown:
    """The writer answers, then every check of its claims fails."""

    def invoke(self, prompt):
        if prompt.startswith("Write claims"):
            return json.dumps({"claims": [
                {"field": "taste", "chunk_ids": [TASTE.chunk_id], "text": "Rasanya ringan."}]})
        raise ConnectionError(RAW)


@pytest.fixture
def app_factory(monkeypatch):
    """The real app on in-memory ports, with fixed evidence so no embedding model is needed."""
    monkeypatch.setattr(workflow.VerifiedRetriever, "card_evidence", lambda self, *a, **k: EVIDENCE)

    def build(llm=None):
        deps = AppDependencies(
            cv_client=FixedCVClient("nila"), species_repo=InMemorySpeciesRepository(species_records()),
            prediction_repo=InMemoryPredictionRepository(), image_store=InMemoryImageStore(),
            embedder=SimpleNamespace(model_name="fixed", embed_query=lambda text: [1.0]),
            knowledge_repo=SimpleNamespace(),
            job_repo=InMemoryJobRepository(),
        )
        deps.llm = llm
        return create_main_app(deps=deps), deps

    return build


def _photo(client, path, **data) -> str:
    response = client.post(path, data=data, files={"file": ("f.png", png_bytes(), "image/png")})
    assert response.status_code == 200, response.text
    return response.json()["prediction_id"]


def _assert_plain(response, reason=CARD_UNAVAILABLE):
    assert response.status_code == 502, response.text
    assert response.json()["detail"] == reason
    for part in ("gateway.internal", "sk-secret", "ConnectionError", "knowledge generation"):
        assert part not in response.text


def _logged_with(caplog, job_id):
    """The full error and the id are in the same log record, traceback included."""
    formatter = logging.Formatter()
    return any(job_id in text and RAW in text for text in map(formatter.format, caplog.records))


@pytest.fixture(params=["writer", "verifier"])
def failing_llm(request):
    clear_card_cache()  # a cached card would skip the failing call
    return DownModel() if request.param == "writer" else VerifierDown()


def test_failed_card_job(app_factory, failing_llm, caplog):
    app, deps = app_factory(failing_llm)
    with TestClient(app) as client:
        sign_in(client)
        prediction_id = _photo(client, "/api/v1/fish/identify")
        client.post("/api/v1/fish/verify", json={
            "prediction_id": prediction_id, "verified_species_id": "species_nila"})
        card = client.get(f"/api/v1/predictions/{prediction_id}/knowledge")
        job = client.get(f"/api/v1/jobs/{prediction_id}")
    _assert_plain(card)
    assert job.json()["status"] == "failed" and job.json()["error"] == CARD_UNAVAILABLE
    assert RAW not in job.text and "ConnectionError" not in job.text
    assert _logged_with(caplog, card.json()["job_id"])


def test_failed_card_made_during_the_request(app_factory, failing_llm, caplog):
    """A catch the operator named by hand has no job: its card is made in the request."""
    app, _ = app_factory(failing_llm)
    with TestClient(app, raise_server_exceptions=False) as client:
        sign_in(client)
        prediction_id = _photo(client, "/api/v1/fish/manual", species_id="species_nila")
        card = client.get(f"/api/v1/predictions/{prediction_id}/knowledge")
    _assert_plain(card)
    assert prediction_id in card.json()["job_id"]
    assert _logged_with(caplog, card.json()["job_id"])


def test_job_saved_earlier_with_a_raw_error(app_factory):
    app, deps = app_factory()
    with TestClient(app) as client:
        sign_in(client)
        deps.job_repo.create("old", "old", "species_nila")
        deps.job_repo.update("old", status="failed", error=f"ConnectionError: {RAW}",
                             critic_feedback=RAW, expert_outputs={"taste": {"error": RAW}})
        _assert_plain(client.get("/api/v1/predictions/old/knowledge"))
        job = client.get("/api/v1/jobs/old")
    assert job.status_code == 200 and RAW not in job.text


def test_saved_card_that_no_longer_validates(app_factory):
    app, deps = app_factory()
    with TestClient(app) as client:
        sign_in(client)
        deps.job_repo.create("bad", "bad", "species_nila")
        deps.job_repo.update("bad", status="completed", final_card={"common_name": 3})
        _assert_plain(client.get("/api/v1/predictions/bad/knowledge"), CARD_INVALID)
