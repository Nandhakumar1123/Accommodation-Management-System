from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

import app.bootstrap_admin as admin_bootstrap_cli
from app.api.dependencies import require_roles
from app.core.security import create_access_token, verify_password
from app.models import User, UserRole
from app.services.admin_bootstrap import (
    AdminAlreadyProvisionedError,
    AdminBootstrapEmailInUseError,
    provision_first_admin,
)
from tests.conftest import TEST_JWT_SECRET


def registration_payload(email: str = "resident@example.com") -> dict[str, str]:
    return {
        "full_name": "Sample Resident",
        "email": email,
        "mobile_number": "+1 202-555-0142",
        "password": "Correct-Horse-Battery-42",
    }


def test_registration_creates_resident_and_hashes_password(
    client: TestClient,
    database_session: Session,
) -> None:
    response = client.post("/api/auth/register", json=registration_payload())

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "resident@example.com"
    assert body["role"] == UserRole.RESIDENT.value
    assert body["mobile_number"] == registration_payload()["mobile_number"]
    assert "hashed_password" not in body
    assert "password" not in body

    user = database_session.query(User).filter_by(email="resident@example.com").one()
    assert user.hashed_password != registration_payload()["password"]
    assert verify_password(registration_payload()["password"], user.hashed_password)


def test_registration_rejects_duplicate_email_case_insensitively(
    client: TestClient,
) -> None:
    assert client.post("/api/auth/register", json=registration_payload()).status_code == 201

    response = client.post(
        "/api/auth/register",
        json=registration_payload("RESIDENT@example.com"),
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "An account with this email already exists"


def test_public_registration_rejects_role_assignment(client: TestClient) -> None:
    payload = registration_payload()
    payload["role"] = UserRole.ADMIN.value

    response = client.post("/api/auth/register", json=payload)

    assert response.status_code == 422


def test_admin_bootstrap_creates_hashed_admin_once(
    database_session: Session,
) -> None:
    admin = provision_first_admin(
        database_session,
        full_name="Initial Operator",
        email="operator@example.com",
        password="Secure-Admin-Password-42",
    )

    assert admin.role is UserRole.ADMIN
    assert admin.is_active is True
    assert admin.hashed_password != "Secure-Admin-Password-42"
    assert verify_password("Secure-Admin-Password-42", admin.hashed_password)

    with pytest.raises(AdminAlreadyProvisionedError):
        provision_first_admin(
            database_session,
            full_name="Another Operator",
            email="another@example.com",
            password="Different-Admin-Password-42",
        )

    assert database_session.query(User).filter_by(role=UserRole.ADMIN).count() == 1
    assert database_session.query(User).filter_by(email="another@example.com").count() == 0


def test_admin_bootstrap_does_not_promote_existing_account(
    database_session: Session,
) -> None:
    resident = User(
        full_name="Existing Account",
        email="existing@example.com",
        hashed_password="unchanged-hash",
        role=UserRole.RESIDENT,
    )
    database_session.add(resident)
    database_session.commit()

    with pytest.raises(AdminBootstrapEmailInUseError):
        provision_first_admin(
            database_session,
            full_name="Different Name",
            email="existing@example.com",
            password="Secure-Admin-Password-42",
        )

    database_session.refresh(resident)
    assert resident.role is UserRole.RESIDENT
    assert resident.hashed_password == "unchanged-hash"
    assert database_session.query(User).filter_by(role=UserRole.ADMIN).count() == 0


def test_public_registration_stays_resident_when_role_is_omitted(
    client: TestClient,
    database_session: Session,
) -> None:
    response = client.post("/api/auth/register", json=registration_payload())

    assert response.status_code == 201
    assert response.json()["role"] == UserRole.RESIDENT.value
    assert database_session.query(User).filter_by(role=UserRole.ADMIN).count() == 0


def test_admin_password_confirmation_preserves_exact_matching_input() -> None:
    raw_password = "  Correct-Horse-Battery-42  "
    entries = iter((raw_password, raw_password))
    prompts: list[str] = []

    password = admin_bootstrap_cli.read_confirmed_password(
        lambda prompt: prompts.append(prompt) or next(entries)
    )

    assert password == raw_password
    assert prompts == [
        "New Admin password (12-128 characters): ",
        "Confirm Admin password: ",
    ]


def test_admin_password_confirmation_rejects_mismatched_input() -> None:
    entries = iter(("First-Correct-Horse-42", "Second-Correct-Horse-42"))

    with pytest.raises(admin_bootstrap_cli.PasswordConfirmationError):
        admin_bootstrap_cli.read_confirmed_password(lambda _prompt: next(entries))


def test_admin_password_reader_uses_hidden_getpass_without_echoing(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    password = "Correct-Horse-Battery-42"
    prompts: list[str] = []

    def fake_getpass(prompt: str) -> str:
        prompts.append(prompt)
        return password

    monkeypatch.setattr(admin_bootstrap_cli.sys, "stdin", admin_bootstrap_cli.sys.__stdin__)
    monkeypatch.setattr(admin_bootstrap_cli, "getpass", fake_getpass)

    assert admin_bootstrap_cli.read_confirmed_password() == password
    captured = capsys.readouterr()

    assert prompts == [
        "New Admin password (12-128 characters): ",
        "Confirm Admin password: ",
    ]
    assert password not in captured.out
    assert password not in captured.err


def test_admin_password_reader_refuses_echoing_windows_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(admin_bootstrap_cli, "IS_WINDOWS", True)
    monkeypatch.setattr(admin_bootstrap_cli.sys, "stdin", object())
    getpass_called = False

    def fake_getpass(_prompt: str) -> str:
        nonlocal getpass_called
        getpass_called = True
        return "Correct-Horse-Battery-42"

    monkeypatch.setattr(admin_bootstrap_cli, "getpass", fake_getpass)

    with pytest.raises(admin_bootstrap_cli.HiddenPasswordInputUnavailableError):
        admin_bootstrap_cli.read_hidden_password("Password: ")

    assert not getpass_called


def test_login_returns_bearer_token_and_public_user(client: TestClient) -> None:
    client.post("/api/auth/register", json=registration_payload())

    response = client.post(
        "/api/auth/login",
        json={"email": "resident@example.com", "password": registration_payload()["password"]},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert body["user"]["role"] == UserRole.RESIDENT.value
    assert "hashed_password" not in body["user"]


def test_login_rejects_incorrect_password(client: TestClient) -> None:
    client.post("/api/auth/register", json=registration_payload())

    response = client.post(
        "/api/auth/login",
        json={"email": "resident@example.com", "password": "incorrect-password"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password"


def test_me_requires_and_validates_jwt(client: TestClient) -> None:
    response = client.get("/api/auth/me", headers={"Authorization": "Bearer invalid-token"})

    assert response.status_code == 401


def test_me_returns_authenticated_public_user(client: TestClient) -> None:
    client.post("/api/auth/register", json=registration_payload())
    login_response = client.post(
        "/api/auth/login",
        json={"email": "resident@example.com", "password": registration_payload()["password"]},
    )
    token = login_response.json()["access_token"]

    response = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["email"] == "resident@example.com"
    assert response.json()["role"] == UserRole.RESIDENT.value
    assert "hashed_password" not in response.json()


def test_expired_jwt_is_rejected(client: TestClient) -> None:
    expired_token = jwt.encode(
        {
            "sub": "1",
            "iat": datetime.now(timezone.utc) - timedelta(minutes=5),
            "exp": datetime.now(timezone.utc) - timedelta(minutes=1),
            "iss": "accommodation-management-system",
        },
        TEST_JWT_SECRET,
        algorithm="HS256",
    )

    response = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {expired_token}"},
    )

    assert response.status_code == 401


def test_inactive_user_cannot_login_or_use_existing_token(
    client: TestClient,
    database_session: Session,
) -> None:
    client.post("/api/auth/register", json=registration_payload())
    user = database_session.query(User).filter_by(email="resident@example.com").one()
    user.is_active = False
    database_session.commit()
    token = create_access_token(user.id)

    login_response = client.post(
        "/api/auth/login",
        json={"email": "resident@example.com", "password": registration_payload()["password"]},
    )
    me_response = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert login_response.status_code == 403
    assert me_response.status_code == 403


def test_role_dependencies_enforce_manager_and_resident_boundaries(
    database_session: Session,
) -> None:
    admin_guard = require_roles(UserRole.ADMIN)
    admin = User(full_name="Admin", email="admin@example.com", hashed_password="x", role=UserRole.ADMIN)
    manager = User(full_name="Manager", email="manager@example.com", hashed_password="x", role=UserRole.ACCOMMODATION_MANAGER)
    resident = User(full_name="Resident", email="user@example.com", hashed_password="x", role=UserRole.RESIDENT)

    assert admin_guard(admin) is admin
    for user in (manager, resident):
        with pytest.raises(HTTPException) as error:
            admin_guard(user)
        assert error.value.status_code == 403


def test_password_change_requires_current_password_and_updates_hash(
    client: TestClient,
) -> None:
    client.post("/api/auth/register", json=registration_payload())
    login_response = client.post(
        "/api/auth/login",
        json={"email": "resident@example.com", "password": registration_payload()["password"]},
    )
    token = login_response.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    response = client.post(
        "/api/auth/change-password",
        headers=headers,
        json={
            "current_password": registration_payload()["password"],
            "new_password": "New-Correct-Horse-43",
        },
    )

    assert response.status_code == 200
    assert "password" not in response.json()
    old_password_response = client.post(
        "/api/auth/login",
        json={"email": "resident@example.com", "password": registration_payload()["password"]},
    )
    new_password_response = client.post(
        "/api/auth/login",
        json={"email": "resident@example.com", "password": "New-Correct-Horse-43"},
    )
    assert old_password_response.status_code == 401
    assert new_password_response.status_code == 200


def test_password_change_rejects_role_mutation(client: TestClient) -> None:
    client.post("/api/auth/register", json=registration_payload())
    login_response = client.post(
        "/api/auth/login",
        json={"email": "resident@example.com", "password": registration_payload()["password"]},
    )
    token = login_response.json()["access_token"]

    response = client.post(
        "/api/auth/change-password",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "current_password": registration_payload()["password"],
            "new_password": "New-Correct-Horse-43",
            "role": UserRole.ADMIN.value,
        },
    )

    assert response.status_code == 422
