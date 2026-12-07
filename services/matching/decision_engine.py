"""Raw-cosine decision policy shared by verification and identification."""
import math
from configs.settings import get_settings


class DecisionEngine:
    def __init__(self, settings=None):
        self.settings = settings or get_settings()

    @property
    def version(self):
        s = self.settings
        return f"cosine-v1/review={s.MATCH_THRESHOLD}/verify={s.VERIFY_ACCEPT}/identify={s.IDENTIFY_ACCEPT}/margin={s.IDENTIFY_MARGIN}"

    def decide(self, score, *, identification=False, runner_up=None):
        if not math.isfinite(score) or not -1 <= score <= 1:
            raise ValueError("Invalid cosine similarity")
        accept = self.settings.IDENTIFY_ACCEPT if identification else self.settings.VERIFY_ACCEPT
        if score < self.settings.MATCH_THRESHOLD:
            return "NO_MATCH", "BELOW_THRESHOLD"
        if score < accept:
            return "UNCERTAIN", "REVIEW_BAND"
        if identification and runner_up is not None and score - runner_up < self.settings.IDENTIFY_MARGIN:
            return "UNCERTAIN", "CLOSE_CANDIDATES"
        return "MATCH_FOUND", "ABOVE_THRESHOLD"

    def evaluate(self, candidate_score):
        return self.decide(candidate_score)[0]
