import hashlib
from pathlib import Path
from threading import Lock


class BiometricEngine:
    _instance = None
    _lock = Lock()

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                from insightface.app import FaceAnalysis
                instance = super().__new__(cls)
                instance.app = FaceAnalysis(name="buffalo_l", allowed_modules=["detection", "recognition"])
                instance.app.prepare(ctx_id=0, det_size=(640, 640))
                digest = hashlib.sha256()
                for name in ("detection", "recognition"):
                    with Path(instance.app.models[name].model_file).open("rb") as weights:
                        for block in iter(lambda: weights.read(1024 * 1024), b""):
                            digest.update(block)
                instance.model_id = "buffalo_l:" + digest.hexdigest()
                cls._instance = instance
        return cls._instance

    def analyze_face(self, image_np):
        return self.app.get(image_np)
