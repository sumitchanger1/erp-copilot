from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from . import config


def _make_engine(url: str):
    if url.startswith("sqlite"):
        return create_engine(url, connect_args={"check_same_thread": False})
    return create_engine(url, pool_pre_ping=True)


engine = _make_engine(config.DATABASE_URL)
# Used only for LLM-written SQL. Falls back to the main engine in local demos.
ro_engine = _make_engine(config.READONLY_DATABASE_URL) if config.READONLY_DATABASE_URL else engine
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
