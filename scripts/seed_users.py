"""Provision selected accounts using ADMIN_PASSWORD, OPERATOR_PASSWORD or AUDITOR_PASSWORD."""
import argparse
import os
import bcrypt
from sqlalchemy import delete, select
from database.connection import SessionLocal
from database.models import OperatorSession, SystemUser


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="Rotate supplied passwords and revoke existing sessions")
    args = parser.parse_args()
    supplied = {role: os.getenv(role.upper() + "_PASSWORD") for role in ("admin", "operator", "auditor")}
    if not any(supplied.values()):
        parser.error("Supply at least one account password in the environment.")
    with SessionLocal.begin() as db:
        for role, password in supplied.items():
            if not password:
                continue
            username = "insa_" + role
            user = db.scalar(select(SystemUser).where(SystemUser.username == username))
            if user and not args.force:
                continue
            if not 12 <= len(password.encode()) <= 72:
                parser.error("Use a 12–72 byte password for each supplied account.")
            if user is None:
                user = SystemUser(username=username, role=role, display_name="INSA " + role.title())
                db.add(user)
            else:
                db.execute(delete(OperatorSession).where(OperatorSession.user_id == user.id))
            user.password_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    print("Account provisioning complete.")


if __name__ == "__main__":
    main()
