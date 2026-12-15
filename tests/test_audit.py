from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.models.audit_log import AuditLog
from app.models.billing import BuildingBillingAssignment
from app.models.property import Building
from app.models.user import User, UserRole
from app.services.audit import record


def make_user(db: Session, role: UserRole, name: str) -> User:
    user = User(full_name=name, email=f"{name.lower().replace(' ', '.')}@audit.test", hashed_password="hash", role=role)
    db.add(user); db.commit(); db.refresh(user)
    return user


def headers(user: User):
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


def test_admin_filter_and_resident_denial(client: TestClient, database_session: Session):
    admin = make_user(database_session, UserRole.ADMIN, "Audit Admin")
    resident = make_user(database_session, UserRole.RESIDENT, "Audit Resident")
    database_session.add(AuditLog(actor_user_id=admin.id, action_type="updated", entity_type="property", entity_id=4, description="Building updated", changes={"status": {"before": "Active", "after": "Inactive"}}))
    database_session.commit()
    response = client.get("/api/audit-logs?entity_type=property&page=1", headers=headers(admin))
    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["actor_name"] == admin.full_name
    assert client.get("/api/audit-logs", headers=headers(resident)).status_code == 403
    assert client.get("/api/audit-logs").status_code == 401


def test_manager_sees_only_assigned_building_events(client: TestClient, database_session: Session):
    admin = make_user(database_session, UserRole.ADMIN, "Audit Admin")
    manager = make_user(database_session, UserRole.ACCOMMODATION_MANAGER, "Audit Manager")
    b1 = Building(name="Assigned", building_code="AUD-1", address="A", total_floors=1)
    b2 = Building(name="Other", building_code="AUD-2", address="B", total_floors=1)
    database_session.add_all([b1, b2]); database_session.flush()
    database_session.add(BuildingBillingAssignment(manager_id=manager.id, building_id=b1.id, assigned_by=admin.id))
    database_session.add_all([
        AuditLog(actor_user_id=admin.id, action_type="updated", entity_type="property", entity_id=1, building_id=b1.id, description="Visible"),
        AuditLog(actor_user_id=admin.id, action_type="updated", entity_type="property", entity_id=2, building_id=b2.id, description="Hidden"),
        AuditLog(actor_user_id=admin.id, action_type="updated", entity_type="user", entity_id=3, description="Global event"),
    ])
    database_session.commit()
    result = client.get("/api/audit-logs", headers=headers(manager))
    assert result.status_code == 200
    assert [x["description"] for x in result.json()["items"]] == ["Visible"]


def test_property_write_audit_is_transactional_and_password_not_captured(client: TestClient, database_session: Session):
    admin = make_user(database_session, UserRole.ADMIN, "Audit Admin")
    response = client.post("/api/properties/buildings", headers=headers(admin), json={"name": "New", "building_code": "AUD-3", "address": "Somewhere", "total_floors": 2, "status": "Active"})
    assert response.status_code == 201
    entry = database_session.query(AuditLog).filter_by(entity_type="property").one()
    assert entry.entity_id == response.json()["id"]
    assert entry.actor_user_id == admin.id
    assert "hashed_password" not in (entry.changes or {})


def test_audit_allowlist_excludes_credentials_and_payment_references(database_session: Session):
    admin = make_user(database_session, UserRole.ADMIN, "Audit Admin")
    entry = record(database_session, admin.id, "updated", "billing", 12, "Payment updated", changes={
        "amount": {"before": "10.00", "after": "12.00"},
        "reference_number": {"before": "secret-ref", "after": "new-ref"},
        "card_number": "4111111111111111",
        "password": "private",
        "access_token": "private-token",
    })
    database_session.commit()
    assert entry.changes == {"amount": {"before": "10.00", "after": "12.00"}}
