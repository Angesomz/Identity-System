"""Compatibility helper for callers that already have raw similarity scores."""
import math


class ReRankingSystem:
    def rerank(self, primary_face_obj, initial_candidates):
        if not initial_candidates:
            return None, 0.0
        for candidate in initial_candidates:
            score = candidate["score"]
            if not math.isfinite(score) or not -1 <= score <= 1:
                raise ValueError("Invalid cosine similarity")
        best = max(initial_candidates, key=lambda row: (row["score"], -row["id"]))
        return best, best["score"]
