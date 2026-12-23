"""Creates one demo claimant and one demo adjuster. Safe to run twice."""
import os

from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.auth import hash_password
from app.db import database_engine

DEMO_USERS = [
    ("claimant@example.com", "DEMO_CLAIMANT_PASSWORD", "claimant"),
    ("adjuster@example.com", "DEMO_ADJUSTER_PASSWORD", "adjuster"),
]


def seed_users() -> None:
    load_dotenv()
    with Session(database_engine) as database_session:
        for email, password_variable, role in DEMO_USERS:
            plain_password = os.environ.get(password_variable, "")
            if len(plain_password) < 10:
                raise SystemExit(f"Set {password_variable} in .env (at least 10 characters)")
            result = database_session.execute(
                text(
                    """
                    INSERT INTO users (email, password_hash, role)
                    VALUES (:email, :password_hash, :role)
                    ON CONFLICT ((lower(email))) DO NOTHING
                    """
                ),
                {"email": email, "password_hash": hash_password(plain_password), "role": role},
            )
            print(f"{role}: {email} {'created' if result.rowcount else 'already exists'}")
        database_session.commit()


if __name__ == "__main__":
    seed_users()