import os

import pytest
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

load_dotenv()


@pytest.fixture(scope="session")
def shared_test_engine():
    return create_engine(
        os.environ["TEST_DATABASE_URL"].replace("postgresql://", "postgresql+psycopg://"),
        pool_pre_ping=True,
    )


@pytest.fixture
def database_session(shared_test_engine):
    with Session(shared_test_engine) as session:
        yield session
        session.rollback()  # nothing from these tests is ever saved