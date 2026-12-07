"""Commit identity, evidence and protected template together."""
import json

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from database.models import UserIdentity, Embedding
from services.identity_resolver.identifiers import canonical_id, find_identity
from services.matching.gallery import make_template


def enroll(db, national_id, full_name, metadata, vector, model, cipher):
    national_id = canonical_id(national_id)
    if find_identity(db, national_id):
        raise HTTPException(409, "National ID already exists. Review the existing enrollment.")
    person = UserIdentity(national_id=national_id, full_name=full_name)
    if metadata:
        person.metadata_blob = cipher.encrypt(json.dumps(metadata, ensure_ascii=False).encode())
    try:
        db.add(person)
        db.flush()
        template = make_template(person, model, vector, cipher)
        db.add(template)
        db.add(Embedding(identity_id=person.id, vector_index_id=person.id, vector_hash=template.digest))
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "This ID or exact facial template is already enrolled.") from exc
    return person
