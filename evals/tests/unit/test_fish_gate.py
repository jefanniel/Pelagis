"""The zero-shot fish gate wraps the species classifier without needing model weights here."""

import pytest
from PIL import Image

from apps.contracts import CVPredictionEnvelope
from apps.cv_service.fish_gate import GatedClassifier

pytestmark = pytest.mark.unit


class FakeClassifier:
    def predict(self, image, top_k=3):
        top = [{"label": "nila", "confidence": 0.7}, {"label": "mujair", "confidence": 0.2},
               {"label": "bandeng", "confidence": 0.1}]
        return {"status": "confident_prediction", "prediction": top[0], "top_candidates": top, "threshold": 0.0}


class FakeGate:
    threshold = 0.9

    def __init__(self, prob):
        self.prob = prob

    def fish_prob(self, image):
        return self.prob


def _predict(prob):
    result = GatedClassifier(FakeClassifier(), FakeGate(prob)).predict(Image.new("RGB", (8, 8)))
    return CVPredictionEnvelope(model_version="test", **result)


def test_below_the_threshold_is_rejected_not_fish():
    envelope = _predict(0.2)
    assert envelope.status == "rejected_not_fish"
    assert envelope.gate.fish_prob == 0.2 and envelope.gate.knn_distance is None


def test_above_the_threshold_keeps_the_species_status():
    envelope = _predict(0.95)
    assert envelope.status == "confident_prediction"
    assert envelope.prediction.label == "nila" and envelope.gate.fish_threshold == 0.9
