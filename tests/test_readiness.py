from types import SimpleNamespace
import numpy as np
from database.models import UserIdentity
from database.encryption import get_encryption_service
from services.matching.gallery import make_template
from gateway import main


def test_readiness_checks_template_authenticity(client, sessions, monkeypatch):
    monkeypatch.setattr(main, "components", lambda: (None, SimpleNamespace(engine=SimpleNamespace(model_id="test"))))
    with sessions.begin() as db:
        person = UserIdentity(national_id="fixture", full_name="Fixture")
        db.add(person)
        db.flush()
        template = make_template(person, "test", np.ones(512), get_encryption_service())
        template.ciphertext = b"incompatible"
        db.add(template)
    assert client.get("/service-ready").status_code == 200
    assert client.get("/ready").status_code == 503


def test_input_validation_omits_sensitive_input(client):
    r = client.post("/verify", json={"image_base64": {"private": "sensitive-example"}, "national_id": "fixture"})
    assert r.status_code == 422
    assert "sensitive-example" not in r.text
