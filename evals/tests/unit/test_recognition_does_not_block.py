"""A slow recognition must not hold up other requests, photos take turns, and a
full line is refused at once. Every wait is on an event, not on a clock: if the
event loop were blocked, the other requests could not answer while the CV fake waits."""

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from apps.main_api.contracts import SpeciesRecord
from apps.main_api.errors import RecognitionBusy
from apps.main_api.main import create_main_app
from apps.main_api.ports import AppDependencies
from apps.main_api.services.recognition_gate import RecognitionGate
from evals.fakes import (
    FixedCVClient, InMemoryImageStore, InMemoryJobRepository, InMemoryPredictionRepository, InMemorySpeciesRepository,
)
from evals.tests.conftest import png_bytes, sign_in
from evals.tests.unit.test_auctions import LandingPoints, Lots, _lot

pytestmark = pytest.mark.unit
SPECIES = [SpeciesRecord(f"species_{label}", label, label.title(), None, "species", "VERIFIED_TAXONOMY", None)
           for label in ("nila", "mujair", "bandeng")]
PATIENCE = 10  # seconds before a stuck request fails the test; a passing run never waits this long


class HeldCV(FixedCVClient):
    """Recognises nothing until `release` is set, and records how many calls overlap."""

    def __init__(self):
        super().__init__("nila")
        self.started, self.release, self.lock = threading.Semaphore(0), threading.Event(), threading.Lock()
        self.now = self.most = 0

    def predict(self, *args, **kwargs):
        with self.lock:
            self.now += 1
            self.most = max(self.most, self.now)
        self.started.release()
        try:
            assert self.release.wait(3 * PATIENCE)
            return super().predict(*args, **kwargs)
        finally:
            with self.lock:
                self.now -= 1


@pytest.fixture
def held():
    cv, lots = HeldCV(), Lots()
    lots.create_many([_lot("live", ends_in=timedelta(minutes=5))])
    deps = AppDependencies(
        cv_client=cv, species_repo=InMemorySpeciesRepository(SPECIES), prediction_repo=InMemoryPredictionRepository(),
        image_store=InMemoryImageStore(), embedder=SimpleNamespace(model_name="unused"), lot_repo=lots,
        landing_point_repo=LandingPoints(), job_repo=InMemoryJobRepository(),
    )
    with TestClient(create_main_app(deps=deps)) as client, ThreadPoolExecutor(8) as pool:
        sign_in(client)
        try:
            yield SimpleNamespace(cv=cv, deps=deps, client=client, pool=pool)
        finally:
            cv.release.set()


def _photo(world):
    return world.pool.submit(world.client.post, "/api/v1/fish/identify",
                             files={"file": ("f.png", png_bytes(), "image/png")})


def _wait_for_line(world, length):
    """Until `length` photos hold a place, one of them in progress."""
    places = world.client.app.state.recognition_gate._places
    for _ in range(PATIENCE * 100):
        if 3 - places._value >= length:
            return
        threading.Event().wait(0.01)
    raise AssertionError("the photos never joined the line")


def test_health_and_a_lot_page_answer_during_a_slow_recognition(held):
    photo = _photo(held)
    assert held.cv.started.acquire(timeout=PATIENCE)
    for path in ("/health", "/api/v1/lots/live"):
        assert held.pool.submit(held.client.get, path).result(PATIENCE).status_code == 200
    assert not photo.done()
    held.cv.release.set()
    assert photo.result(PATIENCE).status_code == 200


def test_confirming_and_naming_by_hand_work_during_a_slow_recognition(held):
    photo = _photo(held)
    assert held.cv.started.acquire(timeout=PATIENCE)
    manual = held.pool.submit(held.client.post, "/api/v1/fish/manual", data={"species_id": "species_nila"},
                              files={"file": ("f.png", png_bytes(), "image/png")}).result(PATIENCE)
    assert manual.status_code == 200
    verify = held.pool.submit(held.client.post, "/api/v1/fish/verify", json={
        "prediction_id": manual.json()["prediction_id"], "verified_species_id": "species_mujair"}).result(PATIENCE)
    assert verify.status_code == 200 and not photo.done()


def test_three_photos_take_turns_and_a_fourth_is_told_it_is_busy(held):
    photos = [_photo(held)]
    assert held.cv.started.acquire(timeout=PATIENCE)
    photos += [_photo(held), _photo(held)]
    _wait_for_line(held, 3)

    fourth = _photo(held).result(PATIENCE)
    assert fourth.status_code == 503 and fourth.headers["retry-after"]
    assert fourth.json() == {"detail": "fish identification is busy"}  # lib/api/errors.ts reads this

    held.cv.release.set()
    answers = [photo.result(PATIENCE) for photo in photos]
    assert [answer.status_code for answer in answers] == [200, 200, 200]
    assert held.cv.most == 1
    assert len({answer.json()["prediction_id"] for answer in answers}) == len(held.deps.prediction_repo.rows) == 3
    assert _photo(held).result(PATIENCE).status_code == 200  # the line is free again


def test_a_turn_that_does_not_come_in_time_is_busy_and_gives_its_place_back():
    gate = RecognitionGate(max_waiting=1, max_wait_seconds=0.01)
    with ThreadPoolExecutor(1) as pool, gate.turn():
        for _ in range(3):  # a leaked place would also refuse, so the last check is the one that tells
            with pytest.raises(RecognitionBusy):
                pool.submit(gate.turn().__enter__).result(PATIENCE)
    with gate.turn():
        assert gate._places._value == 1


def test_a_failed_recognition_gives_its_turn_back():
    gate = RecognitionGate(max_waiting=0, max_wait_seconds=0.01)
    with pytest.raises(ValueError):
        with gate.turn():
            raise ValueError
    with gate.turn():
        pass


def test_the_page_waits_longer_than_the_api(monkeypatch):
    import re
    from pathlib import Path

    from apps.main_api.config import MainSettings

    source = (Path(__file__).resolve().parents[3] / "apps/frontend/lib/api/fish.ts").read_text(encoding="utf-8")
    page = int(re.search(r"IDENTIFY_TIMEOUT_MS = ([\d_]+)", source)[1].replace("_", "")) / 1000
    fields = MainSettings.model_fields
    assert page > fields["cv_max_wait_seconds"].default + fields["cv_timeout_seconds"].default
    assert fields["cv_max_waiting"].default + 1 >= 3
