"""Idempotent schema bootstrap and v3 additive migration.

The migration creates the protected gallery, decision log and operator sessions.
Historical rows and biometric assignments are preserved for explicit recovery.
"""
from sqlalchemy import inspect, text

from database.connection import Base, engine
from database import models  # register the application tables


def init_db(bind=None):
    target = bind if bind is not None else engine
    with target.begin() as connection:
        if connection.dialect.name == "postgresql":
            connection.execute(text("SELECT pg_advisory_xact_lock(47102933)"))
        Base.metadata.create_all(connection)
        inspector = inspect(connection)
        for table in (models.FaceTemplate.__table__, models.OperatorSession.__table__, models.DecisionRecord.__table__):
            columns = {col["name"] for col in inspector.get_columns(table.name)}
            if not set(table.columns.keys()) <= columns:
                raise RuntimeError(f"Incompatible schema for {table.name}. Review migration before starting.")
    print("Identity schema v3 ready.")


if __name__ == "__main__":
    init_db()
