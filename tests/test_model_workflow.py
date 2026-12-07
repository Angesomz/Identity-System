"""Offline smoke test with a packaged public reference image and the real model."""
import base64
from importlib.resources import files
import cv2
import numpy as np
import pytest


@pytest.mark.model
def test_recapture_with_real_inference(client):
    asset = files("skimage").joinpath("data", "astronaut.png")
    image = cv2.imdecode(np.frombuffer(asset.read_bytes(), dtype=np.uint8), cv2.IMREAD_COLOR)
    def encode(photo):
        return base64.b64encode(cv2.imencode(".jpg", photo)[1]).decode()
    registration = client.post("/enroll", json={"national_id": "public-fixture", "full_name": "Model fixture",
                                                 "image_base64": encode(image)})
    assert registration.status_code == 200, registration.text
    altered = cv2.convertScaleAbs(cv2.resize(image, (430, 430)), alpha=.94, beta=7)
    probe = {"image_base64": encode(altered)}
    verified = client.post("/verify", json={**probe, "national_id": "public-fixture"})
    identified = client.post("/search/identify", json=probe)
    assert verified.json()["verified"] and identified.json()["person"]["national_id"] == "public-fixture"
    assert verified.json()["confidence"] == pytest.approx(identified.json()["confidence"])
    both = client.post("/search/identify", json={"image_base64": encode(np.hstack([image, image]))})
    assert both.status_code == 400 and "Multiple faces" in both.json()["detail"]
