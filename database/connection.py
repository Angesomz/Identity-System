"""
database/connection.py — Production-Grade SQLAlchemy Engine

Key improvements over the previous version:
- Connection pool configured for high concurrency (pool_size, max_overflow)
- Pool health pre-ping enabled (pool_pre_ping catches stale connections)
- Explicit connection timeout
- SQLite gets the check_same_thread=False arg required for FastAPI threading
- PostgreSQL path documented and ready to activate via .env DATABASE_URL
"""
import logging
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, declarative_base
from sqlalchemy.pool import StaticPool
from configs.settings import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


def _build_engine():
    url = settings.DATABASE_URL

    # SQLite — used in development / testing
    if url.startswith("sqlite"):
        logger.info("[DB] Using SQLite engine (development mode).")
        engine = create_engine(
            url,
            connect_args={"check_same_thread": False},  # Required for FastAPI's threadpool
            **({"poolclass": StaticPool} if url in ("sqlite://", "sqlite:///:memory:") else {}),
            hide_parameters=True,
            pool_pre_ping=True,
        )

        # Enable WAL mode for better concurrent read performance on SQLite
        @event.listens_for(engine, "connect")
        def set_sqlite_pragma(dbapi_connection, connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return engine

    # PostgreSQL / production configuration
    logger.info("[DB] Using PostgreSQL engine (production mode).")
    return create_engine(
        url,
        pool_size=settings.DB_POOL_SIZE,           # base connection pool size
        max_overflow=settings.DB_MAX_OVERFLOW,     # extra connections under load
        pool_timeout=settings.DB_POOL_TIMEOUT,     # seconds to wait for a free connection
        hide_parameters=True,
        pool_pre_ping=True,                        # discard stale/dead connections
        pool_recycle=1800,                         # recycle connections every 30 min
        echo=False,                       # SQL query logging in dev
    )


engine = _build_engine()

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
    bind=engine,
)

Base = declarative_base()


def get_db():
    """FastAPI dependency: yields a SQLAlchemy session and closes it when done."""
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
