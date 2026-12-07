"""Prepare and fingerprint the same ONNX model pair used by the gateway."""
from services.face_processing.engine import BiometricEngine

if __name__ == "__main__":
    print(BiometricEngine().model_id)
