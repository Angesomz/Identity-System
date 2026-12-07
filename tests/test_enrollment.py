import sqlite3

import numpy as np
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from database.encryption import get_encryption_service
from database.migrations.init_db import init_db
from database.models import FaceTemplate, UserIdentity
from services.enrollment.engine import enroll
from services.identity_resolver.identifiers import canonical_id, find_identity


def test_uncommitted_enrollment_is_invisible_after_rollback(sessions):
    with sessions() as db:
        enroll(db, "ET 1234 5678", "Fixture", {}, np.ones(512), "model-v1", get_encryption_service())
        db.rollback()
    with sessions() as db:
        assert db.query(UserIdentity).count() == db.query(FaceTemplate).count() == 0


def test_legacy_id_variants_need_unique_binding(sessions):
    with sessions.begin() as db:
        db.add(UserIdentity(national_id="ET/1234/5678", full_name="Fixture"))
    with sessions.begin() as db:
        assert find_identity(db, "et-1234-5678").national_id == "ET/1234/5678"
        db.add(UserIdentity(national_id="ET12345678", full_name="Other fixture"))
    with sessions() as db, pytest.raises(HTTPException, match="Conflicting"):
        find_identity(db, "ET-1234-5678")
    assert canonical_id("001234567890") == "001234567890"


def test_additive_upgrade_of_legacy_database(tmp_path):
    path = tmp_path / "legacy.db"
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE identities (id INTEGER PRIMARY KEY, national_id TEXT, full_name TEXT, "
                     "created_at DATETIME, updated_at DATETIME, is_active BOOLEAN, metadata_blob BLOB, photo_base64 TEXT)")
        conn.execute("INSERT INTO identities (id,national_id,full_name,is_active,photo_base64) VALUES (1,'T','Fixture',1,'legacy-data')")
    engine = create_engine("sqlite:///" + str(path))
    try:
        init_db(engine)
        init_db(engine)
        with sqlite3.connect(path) as conn:
            assert conn.execute("SELECT national_id,photo_base64 FROM identities").fetchall() == [("T", "legacy-data")]
            assert conn.execute("SELECT COUNT(*) FROM face_templates").fetchone()[0] == 0
    finally:
        engine.dispose()
