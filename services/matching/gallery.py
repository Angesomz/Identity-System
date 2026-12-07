"""SQL is the authoritative store. Each query sees one consistent active gallery."""
import hashlib
import heapq
import json

import numpy as np
from fastapi import HTTPException
from sqlalchemy import select

from database.models import FaceTemplate, UserIdentity


def unit_vector(value):
    vector = np.asarray(value, dtype="<f4")
    if vector.shape != (512,) or not np.isfinite(vector).all():
        raise ValueError("Invalid facial template")
    norm = float(np.linalg.norm(vector))
    if not np.isfinite(norm) or norm < 1e-8:
        raise ValueError("Invalid facial template norm")
    return (vector / norm).astype("<f4")


def binding(identity, model):
    return json.dumps([identity.id, identity.national_id, model], ensure_ascii=True).encode("ascii") + b"\n"


def make_template(identity, model, vector, cipher):
    raw = unit_vector(vector).tobytes()
    return FaceTemplate(identity_id=identity.id, digest=hashlib.sha256(raw).hexdigest(),
                        ciphertext=cipher.encrypt(binding(identity, model) + raw))


def unpack(identity, template, model, cipher):
    if template is None:
        raise HTTPException(503, "Template unavailable. An administrator must review this enrollment.")
    try:
        envelope = cipher.decrypt(template.ciphertext)
        header, raw = envelope.split(b"\n", 1)
        if header + b"\n" != binding(identity, model) or len(raw) != 512 * 4:
            raise ValueError("Template ownership or model mismatch")
        if hashlib.sha256(raw).hexdigest() != template.digest:
            raise ValueError("Template integrity mismatch")
        vector = np.frombuffer(raw, dtype="<f4")
        if not np.isclose(np.linalg.norm(vector), 1, atol=1e-5):
            raise ValueError("Invalid template norm")
        return vector
    except (ValueError, TypeError) as exc:
        raise HTTPException(503, "Template integrity check failed. Administrator review required.") from exc


def similarity(probe, target):
    return float(np.clip(np.dot(probe, target), -1, 1))


def active_templates(db, model, cipher):
    rows = db.execute(
        select(UserIdentity, FaceTemplate).outerjoin(FaceTemplate)
        .where(UserIdentity.is_active.is_(True)).order_by(UserIdentity.id)
        .execution_options(yield_per=256)
    )
    for person, template in rows:
        if template is None:
            raise HTTPException(503, "Gallery incomplete. An active enrollment needs a reviewed template.")
        yield person, template, unpack(person, template, model, cipher)


def identify(db, probe, model, cipher, top_k):
    gallery = hashlib.sha256(model.encode())
    best = []
    for person, template, target in active_templates(db, model, cipher):
        gallery.update(f"{person.id}/{template.digest}\n".encode())
        item = (similarity(probe, target), -person.id, person)
        if len(best) < max(top_k, 2):
            heapq.heappush(best, item)
        elif item > best[0]:
            heapq.heapreplace(best, item)
    return sorted(best, reverse=True), gallery.hexdigest()
