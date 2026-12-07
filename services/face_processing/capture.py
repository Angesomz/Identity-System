"""Bounded image decoding and subject selection for every biometric route."""
import base64
import binascii
import io

import cv2
import numpy as np
from PIL import Image, UnidentifiedImageError
from fastapi import HTTPException

from configs.settings import get_settings
from services.matching.gallery import unit_vector


def decode_image(encoded):
    try:
        raw = base64.b64decode(encoded.split(",", 1)[-1], validate=True)
        with Image.open(io.BytesIO(raw)) as header:
            width, height = header.size
            if header.format not in {"JPEG", "PNG", "WEBP"}:
                raise ValueError("Upload a JPEG, PNG or WebP image.")
            if width * height > 12_000_000 or max(width, height) > 8192 or max(width, height) > 10 * min(width, height):
                raise ValueError("Image dimensions exceed the supported limits.")
        image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError("Unreadable image.")
        return image
    except (ValueError, OSError, binascii.Error, Image.DecompressionBombError, UnidentifiedImageError) as exc:
        raise HTTPException(400, "Upload a readable JPEG, PNG or WebP within the size limits.") from exc


def capture_template(image, detector, embedder):
    if get_settings().REQUIRE_LIVE_CAPTURE:
        raise HTTPException(503, "Live-presence verification is required and no validated provider is configured.")
    faces = detector.detect(image)
    if len(faces) != 1:
        message = "No face detected." if not faces else "Multiple faces detected."
        raise HTTPException(400, message + " Capture one person and retry.")
    face = faces[0]
    x1, y1, x2, y2 = face["bbox"]
    if not np.isfinite([x1, y1, x2, y2, face["score"]]).all() or face["score"] < 0.60 or min(x2 - x1, y2 - y1) < 40:
        raise HTTPException(400, "Face too small or unclear. Retake the photo.")
    try:
        return unit_vector(embedder.get_embedding(image, face["_face_obj"]))
    except (TypeError, ValueError, FloatingPointError) as exc:
        raise HTTPException(400, "Unable to extract a valid facial template. Retake the photo.") from exc
