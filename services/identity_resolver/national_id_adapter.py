"""Legacy synchronous adapter for offline consumers."""
import asyncio
from dataclasses import asdict
from database.connection import SessionLocal
from gateway.national_id import get_registry_adapter


class NationalIDAdapter:
    def fetch_details(self, national_id):
        with SessionLocal() as db:
            record = asyncio.run(get_registry_adapter(db).lookup(national_id))
            return asdict(record) if record is not None else {}
