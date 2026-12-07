"""Initialize the configured PostgreSQL schema using its provisioned application role."""
from configs.settings import get_settings
from database.migrations.init_db import init_db

if __name__ == "__main__":
    if not get_settings().DATABASE_URL.startswith("postgresql"):
        raise SystemExit("Set DATABASE_URL to the intended PostgreSQL database first.")
    init_db()
