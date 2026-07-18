import os
import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest
from app.database import SessionLocal, reset_db
from app.models import User, Brand


@pytest.fixture()
def session():
    reset_db()
    s = SessionLocal()
    yield s
    s.close()
    SessionLocal.remove()


@pytest.fixture()
def john(session):
    user = User(external_id="john_doe", name="John Doe")
    session.add(user)
    session.commit()
    return user


@pytest.fixture()
def brand1(session):
    brand = Brand(name="brand_1")
    session.add(brand)
    session.commit()
    return brand
