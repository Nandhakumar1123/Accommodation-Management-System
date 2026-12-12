import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from pydantic import SecretStr

from app.database.base import Base
from app.database.session import get_db
from app.main import app
from app.models import User
from app.core.config import settings

TEST_JWT_SECRET = "unit-test-signing-key-that-is-at-least-32-bytes-long"


@pytest.fixture
def database_session() -> Session:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    test_session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    database = test_session_factory()
    try:
        yield database
    finally:
        database.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture
def client(
    database_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> TestClient:
    monkeypatch.setattr(settings, "jwt_secret_key", SecretStr(TEST_JWT_SECRET))

    def override_get_db():
        yield database_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()