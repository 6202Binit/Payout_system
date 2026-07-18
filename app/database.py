import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, scoped_session
from app.models import Base

DB_URL = os.environ.get("PAYOUT_DB_URL", "sqlite:///payout_system.db")

engine = create_engine(DB_URL, connect_args={"check_same_thread": False} if "sqlite" in DB_URL else {})
SessionLocal = scoped_session(sessionmaker(bind=engine, autoflush=False, autocommit=False))


def init_db():
    Base.metadata.create_all(engine)


def reset_db():
    """Drops and recreates all tables. Used by tests."""
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
