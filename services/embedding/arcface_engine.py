from services.face_processing.engine import BiometricEngine
from services.matching.gallery import unit_vector


class ArcFaceEngine:
    def __init__(self):
        self.engine = BiometricEngine()

    def get_embedding(self, face_image, face_obj=None):
        if face_obj is None:
            faces = self.engine.analyze_face(face_image)
            if len(faces) != 1:
                raise ValueError("Exactly one face is required")
            face_obj = faces[0]
        return unit_vector(face_obj.embedding)
