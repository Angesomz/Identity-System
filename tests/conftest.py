"""All automated tests use disposable SQL, credentials and request limits."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import bcrypt
from cryptography.fernet import Fernet
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient

_sandbox = TemporaryDirectory()
os.environ.update(DATABASE_URL="sqlite:///" + str(Path(_sandbox.name) / "bootstrap.db"),
                  SECRET_KEY="test-access-signing-key-used-only-in-isolated-tests",
                  REFRESH_SECRET_KEY="test-refresh-signing-key-used-only-in-isolated-tests",
                  ENCRYPTION_KEY=Fernet.generate_key().decode(), ENV="test", GEMINI_API_KEY="",
                  ALLOW_EXTERNAL_OCR="false", NO_ALBUMENTATIONS_UPDATE="1",
                  MATCH_THRESHOLD="0.40", VERIFY_ACCEPT="0.55", IDENTIFY_ACCEPT="0.55",
                  IDENTIFY_MARGIN="0.05", REQUIRE_LIVE_CAPTURE="false")
from database.connection import Base, get_db
from database.models import SystemUser
from gateway.main import app
from gateway.rate_limit import check_rate_limit, check_biometric_rate_limit, check_verify_rate_limit


@pytest.fixture
def sessions(tmp_path):
    engine = create_engine("sqlite:///" + str(tmp_path / "gallery.db"))
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    yield factory
    engine.dispose()


@pytest.fixture
def client(sessions):
    def db():
        with sessions() as session:
            yield session
    with sessions() as session:
        session.add(SystemUser(username="reviewer", role="admin",
                               password_hash=bcrypt.hashpw(b"fixture-password", bcrypt.gensalt(4)).decode()))
        session.commit()
    app.dependency_overrides[get_db] = db
    for limiter in (check_rate_limit, check_biometric_rate_limit, check_verify_rate_limit):
        app.dependency_overrides[limiter] = lambda: None
    try:
        with TestClient(app) as http:
            login = http.post("/auth/login", json={"username": "reviewer", "password": "fixture-password"})
            assert login.status_code == 200
            http.headers["Authorization"] = "Bearer " + login.json()["access_token"]
            yield http
    finally:
        app.dependency_overrides.clear()
