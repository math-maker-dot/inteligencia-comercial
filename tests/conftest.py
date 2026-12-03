import os
import tempfile

import pytest

_tmp = tempfile.mkdtemp()
os.environ["IC_DATABASE_URL"] = f"sqlite:///{_tmp}/teste.db"
os.environ["IC_SCHEDULER_ENABLED"] = "false"
os.environ["IC_ANTHROPIC_API_KEY"] = ""

from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, SessionLocal, engine, init_db  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def _banco_limpo():
    Base.metadata.drop_all(engine)
    init_db()
    yield


@pytest.fixture
def db():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c
