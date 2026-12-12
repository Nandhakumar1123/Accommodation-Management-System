import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.api.routers import health
from app.core.config import DatabaseConfigurationError, get_database_url, settings
from app.database.session import check_database_connection
from app.main import app

client = TestClient(app)


def test_health_endpoint_returns_ok() -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_database_health_endpoint_returns_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(health, "check_database_connection", lambda: None)

    response = client.get("/api/health/database")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_database_health_endpoint_hides_connection_details(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_connection() -> None:
        raise SQLAlchemyError("password=private-value")

    monkeypatch.setattr(health, "check_database_connection", fail_connection)

    response = client.get("/api/health/database")

    assert response.status_code == 503
    assert response.json() == {"detail": "Database connection unavailable"}
    assert "private-value" not in response.text


def test_database_url_is_required_for_connections(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "database_url", None)

    with pytest.raises(DatabaseConfigurationError, match="DATABASE_URL"):
        get_database_url()


def test_database_connection_when_configured() -> None:
    if settings.database_url is None:
        pytest.skip("Set DATABASE_URL to run the PostgreSQL integration check")

    check_database_connection()