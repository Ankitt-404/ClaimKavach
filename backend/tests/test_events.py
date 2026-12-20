import os
import uuid

import pytest
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.events import record_event

load_dotenv()

test_engine = create_engine(
    os.environ["TEST_DATABASE_URL"].replace("postgresql://", "postgresql+psycopg://"),
    pool_pre_ping=True,
)


@pytest.fixture
def stored_claim_id():
    new_claim_id = f"test-{uuid.uuid4()}"
    with Session(test_engine) as database_session:
        record_event(database_session, new_claim_id, "created", {"source": "test"})
        database_session.commit()
    return new_claim_id


def test_event_can_be_inserted(stored_claim_id):
    with Session(test_engine) as database_session:
        stored_count = database_session.execute(
            text("SELECT COUNT(*) FROM claim_events WHERE claim_id = :claim_id"),
            {"claim_id": stored_claim_id},
        ).scalar_one()
    assert stored_count == 1


def test_event_cannot_be_updated(stored_claim_id):
    with pytest.raises(DBAPIError, match="append-only"):
        with test_engine.begin() as connection:
            connection.execute(
                text("UPDATE claim_events SET event_type = 'x' WHERE claim_id = :claim_id"),
                {"claim_id": stored_claim_id},
            )


def test_event_cannot_be_deleted(stored_claim_id):
    with pytest.raises(DBAPIError, match="append-only"):
        with test_engine.begin() as connection:
            connection.execute(
                text("DELETE FROM claim_events WHERE claim_id = :claim_id"),
                {"claim_id": stored_claim_id},
            )


def test_table_cannot_be_truncated():
    with pytest.raises(DBAPIError, match="append-only"):
        with test_engine.begin() as connection:
            connection.execute(text("TRUNCATE claim_events"))