"""Summarize the current gallery without exposing identity data."""
from database.connection import SessionLocal
from gateway.main import coverage

if __name__ == "__main__":
    with SessionLocal() as db:
        print(coverage(db))
