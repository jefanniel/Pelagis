"""Demo data (review findings 1 and 16): the public demo accounts and lots exist
only when PELAGIS_DEMO_DATA is on, and a demo deployment can be reset to its
seed state on a schedule or from the demo panel."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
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


def test_init_seeds_lots_only_with_demo_data_on_and_no_open_demo_lot(monkeypatch):
    import scripts.demo_data as demo

    seeded = []
    monkeypatch.setattr(demo, "_seed_accounts", lambda settings: seeded.append("accounts"))
    monkeypatch.setattr(demo, "_open_demo_lots", lambda settings: 0)
    monkeypatch.setattr(demo, "_seed_lots", lambda settings: seeded.append("lots"))
    assert demo.init(SimpleNamespace(demo_data=False)) == "off" and seeded == []
    assert demo.init(SimpleNamespace(demo_data=True)) == "seeded" and seeded == ["accounts", "lots"]
    monkeypatch.setattr(demo, "_open_demo_lots", lambda settings: 3)
    seeded.clear()
    assert demo.init(SimpleNamespace(demo_data=True)) == "kept" and seeded == ["accounts"]


class _Clock:
    """Time that only moves when the schedule waits; stops it at `until`."""

    def __init__(self, start: str, until: str):
        self.now = datetime.fromisoformat(start)
        self.until = datetime.fromisoformat(until)

    def wait(self, seconds):
        self.now += timedelta(seconds=seconds)
        return self.now >= self.until


def _run_schedule(monkeypatch, settings, clock, outcomes=None, open_lots=lambda _settings: 18):
    import scripts.demo_data as demo

    runs, results = [], iter(outcomes or [])

    def reset(_settings):
        runs.append(clock.now.astimezone(timezone(timedelta(hours=7))).isoformat(timespec="minutes"))
        outcome = next(results, {"lots": 12})
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    monkeypatch.setattr(demo, "reset", reset)
    monkeypatch.setattr(demo, "_open_demo_lots", open_lots)
    demo.schedule(settings, wait=clock.wait, now=lambda: clock.now)
    return runs


def test_the_schedule_resets_once_a_day_at_three_in_jakarta(monkeypatch):
    # Starts at 14:00 WIB: a redeploy in the afternoon must not wipe the demo.
    clock = _Clock("2026-12-20T07:00:00+00:00", until="2026-12-22T07:00:00+00:00")
    assert _run_schedule(monkeypatch, _settings(demo_data=True), clock) == [
        "2026-12-21T03:00+07:00", "2026-12-22T03:00+07:00"]


def test_the_reset_time_and_zone_are_configurable(monkeypatch):
    settings = _settings(demo_data=True, demo_reset_at="04:30", demo_reset_timezone="Asia/Makassar")
    clock = _Clock("2026-12-20T07:00:00+00:00", until="2026-12-21T07:00:00+00:00")
    assert _run_schedule(monkeypatch, settings, clock) == ["2026-12-21T03:30+07:00"]


@pytest.mark.parametrize("bad", [{"demo_reset_at": "25:00"}, {"demo_reset_at": "3"},
                                 {"demo_reset_timezone": "Asia/Nowhere"}])
def test_a_wrong_reset_time_or_zone_is_refused_at_startup(bad):
    with pytest.raises(ValidationError):
        _settings(**bad)


def test_a_failed_reset_is_tried_again_the_same_night(monkeypatch):
    clock = _Clock("2026-12-20T19:00:00+00:00", until="2026-12-21T19:00:00+00:00")
    runs = _run_schedule(monkeypatch, _settings(demo_data=True), clock, [RuntimeError("database restarting")])
    assert runs == ["2026-12-21T03:00+07:00", "2026-12-21T03:10+07:00"]


def test_a_failed_reset_is_tried_every_ten_minutes_until_it_works(monkeypatch, caplog):
    # SystemExit is what the seed raises for a missing species; it must not end the service.
    failures = [RuntimeError("database restarting")] * 6 + [SystemExit("species not seeded")]
    clock = _Clock("2026-12-20T19:00:00+00:00", until="2026-12-21T21:00:00+00:00")
    with caplog.at_level("INFO", logger="demo_data"):
        runs = _run_schedule(monkeypatch, _settings(demo_data=True), clock, failures)
    assert runs == ["2026-12-21T03:00+07:00", "2026-12-21T03:10+07:00", "2026-12-21T03:20+07:00",
                    "2026-12-21T03:30+07:00", "2026-12-21T03:40+07:00", "2026-12-21T03:50+07:00",
                    "2026-12-21T04:00+07:00", "2026-12-21T04:10+07:00",  # works; then the next night as usual
                    "2026-12-22T03:00+07:00"]
    errors = [r for r in caplog.records if r.levelname == "ERROR"]
    assert len(errors) == 7 and all(r.exc_info for r in errors)
    assert errors[0].getMessage() == ("demo reset FAILED (attempt 1). Its changes were rolled back. "
                                      "Trying again in 10 minutes.")


def test_a_stop_during_the_retries_ends_the_service(monkeypatch):
    clock = _Clock("2026-12-20T19:00:00+00:00", until="2026-12-20T20:15:00+00:00")
    runs = _run_schedule(monkeypatch, _settings(demo_data=True), clock, [RuntimeError("down")] * 99)
    assert runs == ["2026-12-21T03:00+07:00", "2026-12-21T03:10+07:00"]


@pytest.mark.parametrize("open_lots,seeded", [(0, 1), (1, 0)])
def test_the_service_start_seeds_only_when_no_demo_lot_is_open(monkeypatch, open_lots, seeded):
    import scripts.demo_data as demo

    seeds = []
    monkeypatch.setattr(demo, "_seed_lots", lambda settings: seeds.append("lots"))
    clock = _Clock("2026-12-20T07:00:00+00:00", until="2026-12-20T08:00:00+00:00")
    runs = _run_schedule(monkeypatch, _settings(demo_data=True), clock, open_lots=lambda _settings: open_lots)
    assert len(seeds) == seeded and runs == []  # a start never runs the full reset


def test_a_failing_start_check_is_retried_and_does_not_skip_the_nightly_reset(monkeypatch):
    # Starts at 02:45 WIB with the database down until 03:05.
    clock = _Clock("2026-12-20T19:45:00+00:00", until="2026-12-21T19:00:00+00:00")
    back = clock.now + timedelta(minutes=20)

    def open_lots(_settings):
        if clock.now < back:
            raise RuntimeError("database down")
        return 18

    assert _run_schedule(monkeypatch, _settings(demo_data=True), clock, open_lots=open_lots) == [
        "2026-12-21T03:05+07:00"]


def test_a_wait_that_ends_early_does_not_reset_twice(monkeypatch):
    clock = _Clock("2026-12-20T19:00:00+00:00", until="2026-12-21T19:00:00+00:00")
    full, early = clock.wait, iter([True])
    clock.wait = lambda s: full(s - 5 if next(early, False) else s)
    assert _run_schedule(monkeypatch, _settings(demo_data=True), clock) == ["2026-12-21T03:00+07:00"]


def test_with_demo_data_off_the_schedule_idles_and_never_resets(monkeypatch):
    # It must not exit: the service restarts unless stopped, to survive a reboot.
    waits = []
    clock = SimpleNamespace(now=datetime.now(timezone.utc), wait=lambda s: waits.append(s) or True)
    assert _run_schedule(monkeypatch, _settings(demo_data=False), clock) == [] and waits == [None]


def _live_windows() -> list[tuple[str, float]]:
    """(species, hours until close) for every lot a reset seeds as active."""
    from scripts.seed_agent_demo import LIVE_LOTS
    from scripts.seed_demo_lots import DEMO_LOTS

    return [(spec[0], spec[6]) for spec in [*DEMO_LOTS, *LIVE_LOTS]]


def test_every_seeded_live_lot_outlasts_the_day_until_the_next_reset():
    # 25 h, not 24: a failed reset has an hour of retries before the first lot closes.
    hours = [h for _, h in _live_windows()]
    assert min(hours) >= 25 and max(hours) <= 48


def test_a_few_lots_close_soon_after_the_next_reset_and_the_rest_are_spread_out():
    hours = [h for _, h in _live_windows()]
    assert 2 <= sum(h <= 27 for h in hours) <= 4
    assert len(set(hours)) == len(hours) and max(hours) >= 44
