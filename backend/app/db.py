from sqlalchemy  import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import DATABASE_URL

database_engine = create_engine(
    DATABASE_URL.replace("postgresql://", "postgresql+psycopg://"),
    pool_pre_ping=True,
)
SessionLocal = sessionmaker(bind=database_engine)


def get_database_session():
    database_session = SessionLocal()
    try:
        yield database_session
    finally:
        database_session.close()