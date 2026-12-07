"""Compatibility interface for internal callers of the identity resolver."""
from sqlalchemy import select
from database.encryption import get_encryption_service
from database.models import UserIdentity
from services.face_processing.engine import BiometricEngine
from services.matching.decision_engine import DecisionEngine
from services.matching.gallery import identify, unit_vector


class IdentityResolver:
    def __init__(self, db, shard_router=None):
        self.db = db
        self.policy = DecisionEngine()

    def _rank(self, query_vector, top_k):
        if not 1 <= top_k <= 20:
            raise ValueError("top_k must be between 1 and 20")
        ranked, _ = identify(self.db, unit_vector(query_vector), BiometricEngine().model_id,
                              get_encryption_service(), top_k)
        return ranked

    def search_similar_faces(self, query_vector, top_k=5):
        return [{"id": person.id, "score": score}
                for score, _, person in self._rank(query_vector, top_k)[:top_k]]

    def get_person_record(self, identity_id):
        return self.db.scalar(select(UserIdentity).where(UserIdentity.id == identity_id,
                                                        UserIdentity.is_active.is_(True)))

    def resolve_identity(self, query_vector, top_k=5, security_level="HIGH"):
        ranked = self._rank(query_vector, top_k)
        if not ranked:
            return []
        score, _, person = ranked[0]
        decision, _ = self.policy.decide(score, identification=True,
                                         runner_up=ranked[1][0] if len(ranked) > 1 else None)
        if decision != "MATCH_FOUND":
            return []
        return [{"national_id": person.national_id, "full_name": person.full_name, "score": score,
                 "confidence": decision, "metadata": {"full_name": person.full_name, "national_id": person.national_id}}]
