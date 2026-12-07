"""Legacy liveness interface. Single-image quality is handled by capture_template."""


class SpoofClassifier:
    def is_live(self, image_np, face_obj=None):
        # No validated presentation-attack detector is installed.
        return False
