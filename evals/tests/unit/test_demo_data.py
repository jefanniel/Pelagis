"""Demo data (review findings 1 and 16): the public demo accounts and lots exist
only when PELAGIS_DEMO_DATA is on, and a demo deployment can be reset to its
seed state on a schedule or from the demo panel."""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from apps.main_api.config import MainSettings
from apps.main_api.db.models import User
from apps.main_api.db.user_repository import SqlUserRepository
from apps.main_api.main import create_main_app
from apps.main_api.ports import AppDependencies
from apps.main_api.services.session import COOKIE_NAME, SessionUser
from evals.corpus import species_records
from evals.fakes import FixedCVClient, InMemoryImageStore, InMemorySpeciesRepository

pytestmark = pytest.mark.unit

DEWI = SessionUser(id="buyer_dewi", role="buyer", name="Dewi", username="dewi")
EMBEDDER = type("E5Stub", (), {"model_name": "intfloat/multilingual-e5-base"})()


def _settings(**overrides) -> MainSettings:
    return MainSettings(_env_file=None, database_url="sqlite://", **overrides)


@pytest.mark.parametrize("demo_data,seeded", [(False, False), (True, True)])
def test_startup_seeds_the_demo_accounts_only_with_demo_data_on(demo_data, seeded):
    from apps.main_api.main import _ensure_production_deps

    engine = create_engine("sqlite://")
    User.__table__.create(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    # The prediction repository is left out, so the production wiring runs.
    deps = AppDependencies(session_factory=factory, cv_client=FixedCVClient("nila"),
                           species_repo=InMemorySpeciesRepository(species_records()),
                           image_store=InMemoryImageStore(), embedder=EMBEDDER, landing_point_repo=object())
    app = create_main_app(settings=_settings(demo_data=demo_data), deps=deps)
    _ensure_production_deps(app)
    users = SqlUserRepository(factory)
    assert (users.get_by_username("dewi") is not None) is seeded
    assert (users.get_by_username("rian") is not None) is seeded


def _app(settings, reset):
    from evals.agent_fakes import InMemoryAgentRepository
    from evals.tests.unit.test_agent_core import SPECIES

    deps = AppDependencies(cv_client=FixedCVClient("nila"), species_repo=InMemorySpeciesRepository(species_records()),
                           prediction_repo=object(), image_store=InMemoryImageStore(), embedder=EMBEDDER,
                           agent_repo=InMemoryAgentRepository(SPECIES))
    app = create_main_app(settings=settings, deps=deps)
    app.state.demo_reset = reset
    return app


def _post(app, path, user=DEWI):
    with TestClient(app) as client:
        if user is not None:
            client.cookies.set(COOKIE_NAME, app.state.deps.session_service.dump(user))
        return client.post(path)


def test_reset_is_404_without_demo_data():
    calls = []
    app = _app(_settings(demo_data=False), lambda: calls.append(1) or {})
    assert _post(app, "/api/v1/demo/reset").status_code == 404 and calls == []


def test_reset_needs_a_signed_in_user_and_is_spaced_out():
    calls = []
    app = _app(_settings(demo_data=True), lambda: calls.append(1) or {"lots": 12})
    assert _post(app, "/api/v1/demo/reset", user=None).status_code == 401
    first = _post(app, "/api/v1/demo/reset")
    assert first.status_code == 200 and first.json()["lots"] == 12
    again = _post(app, "/api/v1/demo/reset")
    assert again.status_code == 429 and calls == [1]


def test_settings_tell_the_frontend_whether_reset_exists():
    with TestClient(_app(_settings(demo_data=True), lambda: {})) as client:
        assert client.get("/api/v1/agent/settings").json()["demo_reset"] is True
    with TestClient(_app(_settings(demo_data=False), lambda: {})) as client:
        assert client.get("/api/v1/agent/settings").json()["demo_reset"] is False


def test_init_seeds_lots_only_with_demo_data_on_and_an_empty_marketplace(monkeypatch):
    import scripts.demo_data as demo

    seeded = []
    monkeypatch.setattr(demo, "_seed_accounts", lambda settings: seeded.append("accounts"))
    monkeypatch.setattr(demo, "_lot_count", lambda settings: 0)
    monkeypatch.setattr(demo, "_seed_lots", lambda settings: seeded.append("lots"))
    assert demo.init(SimpleNamespace(demo_data=False)) == "off" and seeded == []
    assert demo.init(SimpleNamespace(demo_data=True)) == "seeded" and seeded == ["accounts", "lots"]
    monkeypatch.setattr(demo, "_lot_count", lambda settings: 3)
    seeded.clear()
    assert demo.init(SimpleNamespace(demo_data=True)) == "kept" and seeded == ["accounts"]


def test_the_schedule_resets_every_interval_and_survives_a_failure(monkeypatch):
    import scripts.demo_data as demo

    runs, waits = [], []
    outcomes = iter([RuntimeError("database restarting"), {"lots": 12}])

    def reset(settings):
        outcome = next(outcomes)
        runs.append(outcome)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(demo, "reset", reset)
    stop = SimpleNamespace(calls=0)

    def wait(seconds):
        waits.append(seconds)
        stop.calls += 1
        return stop.calls > 2  # True ends the loop

    demo.schedule(SimpleNamespace(demo_data=True, demo_reset_hours=6), wait=wait)
    assert waits == [6 * 3600] * 3 and len(runs) == 2

    runs.clear()
    waits.clear()
    demo.schedule(SimpleNamespace(demo_data=False, demo_reset_hours=6), wait=lambda s: waits.append(s) or True)
    assert waits == [] and runs == []  # off: returns at once, so the service exits
