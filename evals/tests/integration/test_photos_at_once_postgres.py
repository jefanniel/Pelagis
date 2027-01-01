"""Three photos at the same moment against a real Postgres: each is saved with its
own species, and every database session stays in the thread that opened it.
Skipped unless PELAGIS_DATABASE_URL is set; it removes its rows."""

import io
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete
from sqlalchemy.orm import Session, sessionmaker

from evals.fakes import FixedCVClient, InMemoryImageStore
from evals.tests.conftest import sign_in

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not os.environ.get("PELAGIS_DATABASE_URL"), reason="needs PELAGIS_DATABASE_URL"),
]
LABELS = ("nila", "mujair", "bandeng")


def _png(shade: int) -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), (shade, 90, 160)).save(buffer, format="PNG")
    return buffer.getvalue()


def test_three_photos_at_once_are_each_saved_from_their_own_thread():
    from apps.main_api.db.models import Prediction
    from apps.main_api.db.sql_repositories import SqlPredictionRepository, SqlSpeciesRepository
    from apps.main_api.main import create_main_app
    from apps.main_api.ports import AppDependencies

    photos = {_png(10 * i): label for i, label in enumerate(LABELS, 1)}
    used, loop_thread = [], []

    class TracedSession(Session):
        """Notes the thread of every database call and of the close."""

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.threads = {threading.get_ident()}
            used.append(self)

        def connection(self, *args, **kwargs):
            self.threads.add(threading.get_ident())
            return super().connection(*args, **kwargs)

        def close(self):
            self.threads.add(threading.get_ident())
            self.closed = True
            super().close()

    class SlowCV:
        def predict(self, image_bytes, **kwargs):
            time.sleep(0.2)  # long enough for the three to overlap
            return FixedCVClient(photos[image_bytes]).predict(image_bytes, **kwargs)

    engine = create_engine(os.environ["PELAGIS_DATABASE_URL"])
    factory = sessionmaker(bind=engine, expire_on_commit=False, class_=TracedSession)
    images = InMemoryImageStore()
    app = create_main_app(deps=AppDependencies(
        cv_client=SlowCV(), species_repo=SqlSpeciesRepository(factory), prediction_repo=SqlPredictionRepository(factory),
        image_store=images, embedder=SimpleNamespace(model_name="unused"),
    ))

    @app.get("/loop-thread")
    async def _loop_thread():
        loop_thread.append(threading.get_ident())

    ids = []
    try:
        with TestClient(app) as client, ThreadPoolExecutor(3) as pool:
            sign_in(client)
            client.get("/loop-thread")
            used.clear()
            together = threading.Barrier(3)

            def send(image):
                together.wait(10)
                return client.post("/api/v1/fish/identify", files={"file": ("f.png", image, "image/png")})

            answers = dict(zip(photos.values(), pool.map(send, photos)))
            ids = [answer.json().get("prediction_id") for answer in answers.values()]
            assert [answer.status_code for answer in answers.values()] == [200, 200, 200]

        assert len(set(ids)) == 3
        assert used and all(session.closed and len(session.threads) == 1 for session in used)
        assert not any(session.threads & set(loop_thread) for session in used)
        with factory() as session:
            for label, answer in answers.items():
                row = session.get(Prediction, answer.json()["prediction_id"])
                assert row.predicted_species_id == f"species_{label}" == answer.json()["prediction"]["species_id"]
    finally:
        with factory() as session:
            session.execute(delete(Prediction).where(Prediction.id.in_([i for i in ids if i])))
            session.commit()
        engine.dispose()
