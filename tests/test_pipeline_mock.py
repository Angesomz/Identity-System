from types import SimpleNamespace
import numpy as np
import pytest
from fastapi import HTTPException
from services.face_processing.capture import capture_template, decode_image
from services.matching.decision_engine import DecisionEngine


@pytest.mark.parametrize("count", [0, 2])
def test_single_subject_required(count):
    with pytest.raises(HTTPException, match="Capture one person"):
        capture_template(None, SimpleNamespace(detect=lambda _: [{}] * count), None)


def test_invalid_vectors_and_images():
    face = {"score": .9, "bbox": [0, 0, 90, 90], "_face_obj": object()}
    detector = SimpleNamespace(detect=lambda _: [face])
    for v in (np.zeros(512), np.full(512, np.nan), np.ones(4)):
        with pytest.raises(HTTPException):
            capture_template(None, detector, SimpleNamespace(get_embedding=lambda *args: v))
    with pytest.raises(HTTPException):
        decode_image("not an image")


def test_threshold_boundaries():
    policy = DecisionEngine()
    assert policy.evaluate(.39999) == "NO_MATCH"
    assert policy.evaluate(.4) == "UNCERTAIN"
    assert policy.evaluate(.55) == "MATCH_FOUND"
    with pytest.raises(ValueError):
        policy.evaluate(float("nan"))

def test_evaluation_reports_separate_denominators():
    from scripts.evaluate_matching import evaluate
    rows = [
        {"mode": "verify", "genuine_or_enrolled": "1", "score": ".53"},
        {"mode": "identify", "genuine_or_enrolled": "0", "correct_top1": "0", "score": ".60", "runner_up": ".59"}
    ]
    result = evaluate(rows, DecisionEngine())["results"]
    assert result["verify"]["FNMR"] == 1 and result["verify"]["FMR"] is None
    assert result["identify"]["FPIR"] == 0 and result["identify"]["manual_reviews"] == 1
