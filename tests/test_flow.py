import numpy as np
import pytest
from sqlalchemy import select
from gateway import biometrics
from database.models import DecisionRecord, FaceTemplate, UserIdentity
from services.matching.gallery import make_template
from database.encryption import get_encryption_service


def vector(score, axis=1):
    v = np.zeros(512, dtype=np.float32)
    v[0], v[axis] = score, (1 - score**2)**0.5
    return v


def add_person(db, key, v=None, *, active=True):
    person = UserIdentity(national_id=key, full_name="Synthetic " + key, is_active=active)
    db.add(person)
    db.flush()
    if v is not None:
        db.add(make_template(person, "fixture-v1", v, get_encryption_service()))
    return person


@pytest.fixture(autouse=True)
def probe(monkeypatch):
    monkeypatch.setattr(biometrics, "capture", lambda _: (vector(1), "fixture-v1"))


def search(client, k=5):
    return client.post("/search/identify", json={"image_base64": "fixture", "top_k": k})


def verify(client, key):
    return client.post("/verify", json={"image_base64": "fixture", "national_id": key})


def test_enrollment_is_atomic_and_reopens(client, sessions):
    payload = {"national_id": "TA", "full_name": "Test A", "image_base64": "fixture"}
    assert client.post("/enroll", json=payload).status_code == 200
    assert client.post("/enroll", json=payload).status_code == 409
    assert client.post("/enroll", json={**payload, "national_id": "TB"}).status_code == 409
    with sessions() as db:
        assert db.query(UserIdentity).count() == db.query(FaceTemplate).count() == 1
    assert verify(client, "TA").json()["status"] == "VERIFIED"
    assert search(client).json()["person"]["national_id"] == "TA"


def test_identification_and_verification_use_raw_scores(client, sessions):
    with sessions.begin() as db:
        add_person(db, "first", vector(.53))
    result = search(client).json()
    assert result["status"] == "Uncertain"
    assert result["confidence"] == pytest.approx(.53)
    other = verify(client, "first").json()
    assert other["status"] == "UNCERTAIN" and other["person"] is None
    assert other["confidence"] == result["confidence"]
    assert client.post("/decisions/" + result["request_id"] + "/review",
                       json={"disposition": "insufficient_evidence"}).status_code == 200
    assert client.post("/decisions/" + result["request_id"] + "/review",
                       json={"disposition": "independently_resolved"}).status_code == 409


def test_verify_is_independent_of_gallery_rank_and_missing_templates(client, sessions):
    with sessions.begin() as db:
        add_person(db, "claimed", vector(.67))
        for n in range(11):
            add_person(db, f"neighbor-{n}", vector(.8, n + 2))
        add_person(db, "unavailable")
    assert verify(client, "claimed").json()["confidence"] == pytest.approx(.67)
    assert verify(client, "unavailable").status_code == 503
    assert search(client).status_code == 503
    assert client.get("/ready").status_code == 503


def test_close_candidates_and_inactive_winner(client, sessions):
    with sessions.begin() as db:
        add_person(db, "winner", vector(.80))
        add_person(db, "inactive", vector(.99), active=False)
    assert search(client).json()["person"]["national_id"] == "winner"
    with sessions.begin() as db:
        add_person(db, "runner", vector(.799))
    data = search(client, 1).json()
    assert data["reason"] == "CLOSE_CANDIDATES" and len(data["candidates"]) == 1


def test_swapped_templates_fail_closed(client, sessions):
    with sessions.begin() as db:
        add_person(db, "one", vector(.71))
        add_person(db, "two", vector(.63))
    with sessions.begin() as db:
        a, b = db.scalars(select(FaceTemplate).order_by(FaceTemplate.identity_id)).all()
        a.ciphertext = b.ciphertext
    assert verify(client, "one").status_code == 503
    assert search(client).status_code == 503


def test_reviewed_recovery_and_pagination(client, sessions):
    with sessions.begin() as db:
        for n in range(13): add_person(db, f"record-{n}")
    target = "record-12"
    res = client.get("/identities", params={"search": target, "limit": 1, "active": True})
    assert res.json()["count"] == 1 and res.json()["identities"][0]["national_id"] == target
    source = {"image_base64": "fixture", "national_id": target}
    assert client.post("/identities/recover-template", json=source).status_code == 200
    assert client.post("/identities/recover-template", json=source).status_code == 409
    assert verify(client, target).json()["verified"]
    assert client.delete("/identities/" + target).status_code == 200
    assert verify(client, target).status_code == 403


def test_empty_gallery_and_invalid_query(client):
    assert search(client).json()["reason"] == "EMPTY_GALLERY"
    assert search(client, 0).status_code == 422
