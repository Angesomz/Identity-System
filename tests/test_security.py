from datetime import timedelta
import jwt
import pytest
from gateway.auth import _create_token, settings
from database.models import SystemUser


def test_expiration():
    token = _create_token({"sub": "test"}, settings.SECRET_KEY, timedelta(seconds=-1))
    with pytest.raises(jwt.ExpiredSignatureError):
        jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])


def test_rotation_logout_and_revocation(client, sessions):
    old = client.cookies.get("insa_refresh")
    refreshed = client.post("/auth/refresh")
    assert refreshed.status_code == 200
    assert client.post("/auth/refresh", json={"refresh_token": old}).status_code == 401
    with sessions.begin() as db:
        db.query(SystemUser).update({"role": "auditor"})
    assert client.post("/verify", json={"image_base64": "x", "national_id": "id"}).status_code == 403
    assert client.post("/auth/logout").status_code == 200
    assert client.get("/auth/me").status_code == 401
