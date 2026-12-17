from datetime import date
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.models import (
    Allocation,
    Bed,
    Building,
    BuildingBillingAssignment,
    Floor,
    MaintenanceRequest,
    Notification,
    RentConfiguration,
    ResidentCharge,
    ResidentProfile,
    Room,
    User,
    UserRole,
)


def create_user(db: Session, role: UserRole, name: str) -> User:
    user = User(
        full_name=name,
        email=f"{name.lower().replace(' ', '.')}@aiops.test",
        hashed_password="hidden",
        role=role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def create_resident(db: Session, name: str, *, gender: str = "Female") -> ResidentProfile:
    user = create_user(db, UserRole.RESIDENT, name)
    profile = ResidentProfile(
        user_id=user.id,
        employee_id=f"AIOPS-{user.id}",
        phone_number="9876543210",
        department="Operations",
        designation="Engineer",
        date_of_joining=date(2020, 1, 1),
        gender=gender,
        emergency_contact_name="Contact",
        emergency_contact_number="9876543211",
        address="Address",
        status="Active",
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


def create_location(db: Session, name: str, *, bed_count: int = 2, floor_number: int = 1):
    building = Building(
        name=name,
        building_code=f"AIOPS-{db.query(Building).count() + 1}",
        address="Campus",
        total_floors=10,
        status="Active",
    )
    db.add(building)
    db.flush()
    floor = Floor(building_id=building.id, floor_number=floor_number, floor_name=f"Floor {floor_number}")
    db.add(floor)
    db.flush()
    room = Room(
        floor_id=floor.id,
        room_number=f"R-{db.query(Room).count() + 1}",
        room_type="Single",
        capacity=bed_count,
        amenities=[],
        gender_policy="Mixed",
        status="Available",
    )
    db.add(room)
    db.flush()
    beds = [
        Bed(room_id=room.id, bed_number=f"{room.room_number}-{n}", status="Available")
        for n in range(1, bed_count + 1)
    ]
    db.add_all(beds)
    db.commit()
    return building, floor, room, beds


def create_allocation(db: Session, resident: ResidentProfile, bed: Bed) -> Allocation:
    admin = db.query(User).filter(User.role == UserRole.ADMIN).first()
    if admin is None:
        admin = create_user(db, UserRole.ADMIN, "Ops Admin")
    allocation = Allocation(
        resident_id=resident.id,
        bed_id=bed.id,
        check_in_date=date(2026, 1, 1),
        expected_check_out_date=date(2026, 12, 31),
        status="Active",
        allocated_by=admin.id,
    )
    db.add(allocation)
    db.commit()
    db.refresh(allocation)
    return allocation


def auth(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


def run_op(client: TestClient, actor: User, query: str, confirmed: bool = False, **extra):
    return client.post(
        "/api/ai-operations/execute",
        headers=auth(actor),
        json={"query": query, "confirmed": confirmed, **extra},
    )


def test_admin_create_building_requires_confirmation_then_creates_floors(
    client: TestClient, database_session: Session
):
    admin = create_user(database_session, UserRole.ADMIN, "Admin")

    preview = run_op(client, admin, "Create a building called North Tower with 4 floors")
    assert preview.status_code == 200
    data = preview.json()
    assert data["status"] == "confirmation_required"
    assert data["intent"] == "create_building"
    assert "North Tower" in data["summary"]
    assert database_session.query(Building).filter_by(name="North Tower").count() == 0

    done = run_op(client, admin, "Create a building called North Tower with 4 floors", confirmed=True)
    assert done.status_code == 200
    assert done.json()["status"] == "completed"
    building = database_session.query(Building).filter_by(name="North Tower").one()
    assert building.total_floors == 4
    floors = database_session.query(Floor).filter_by(building_id=building.id).all()
    assert sorted(f.floor_number for f in floors) == [1, 2, 3, 4]

    from app.models import AuditLog

    logs = database_session.query(AuditLog).filter_by(entity_type="ai_operation").all()
    assert any("create_building" in log.description for log in logs)


def test_admin_update_building_and_occupancy_and_unpaid_bills(
    client: TestClient, database_session: Session
):
    admin = create_user(database_session, UserRole.ADMIN, "Admin")
    resident = create_resident(database_session, "Ravi Kumar")
    building, _, _, beds = create_location(database_session, "North House")
    create_allocation(database_session, resident, beds[0])
    database_session.add(
        RentConfiguration(
            building_id=building.id,
            room_type="Single",
            monthly_rent=Decimal("3000.00"),
            effective_from=date(2025, 1, 1),
            created_by=admin.id,
        )
    )
    database_session.commit()

    update = run_op(client, admin, "Update building North House total floors to 12", confirmed=True)
    assert update.status_code == 200
    assert update.json()["status"] == "completed"
    assert database_session.get(Building, building.id).total_floors == 12

    occupancy = run_op(client, admin, "View all building occupancy")
    assert occupancy.status_code == 200
    summary = occupancy.json()["results"][0]["summary"]
    assert summary["total_bed_capacity"] >= 2

    bills = run_op(client, admin, "Generate monthly bills for January 2026", confirmed=True)
    assert bills.status_code == 200
    assert bills.json()["results"][0]["created_count"] >= 1

    unpaid = run_op(client, admin, "Show unpaid employee bills")
    assert unpaid.status_code == 200
    rows = unpaid.json()["results"]
    assert any(row["resident_name"] == "Ravi Kumar" for row in rows)


def test_admin_allocates_bed_and_cancels_allocation(
    client: TestClient, database_session: Session
):
    admin = create_user(database_session, UserRole.ADMIN, "Admin")
    resident = create_resident(database_session, "Meena Rao")
    _, _, room, beds = create_location(database_session, "South House")

    allocate = run_op(
        client, admin, f"Allocate bed {beds[1].bed_number} in room {room.room_number} to Meena", confirmed=True
    )
    assert allocate.status_code == 200, allocate.json()
    assert allocate.json()["status"] == "completed"
    allocation = database_session.query(Allocation).filter_by(resident_id=resident.id, status="Active").one()

    cancel = run_op(client, admin, "Cancel Meena's allocation", confirmed=True)
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "completed"
    database_session.refresh(allocation)
    assert allocation.status == "Cancelled"


def test_manager_scoped_room_creation_and_denied_building(
    client: TestClient, database_session: Session
):
    admin = create_user(database_session, UserRole.ADMIN, "Admin")
    manager = create_user(database_session, UserRole.ACCOMMODATION_MANAGER, "Manager")
    assigned, _, _, _ = create_location(database_session, "North House")
    create_location(database_session, "South House")
    database_session.add(
        BuildingBillingAssignment(manager_id=manager.id, building_id=assigned.id, assigned_by=admin.id)
    )
    database_session.commit()

    created = run_op(
        client,
        manager,
        "Add a double room 305 with 2 beds to my assigned building",
        confirmed=True,
    )
    assert created.status_code == 200, created.json()
    assert created.json()["status"] == "completed"
    room = database_session.query(Room).filter_by(room_number="305").one()
    assert room.room_type == "Double"
    assert len(room.beds) == 2

    denied = run_op(client, manager, "Create a building called Rogue Tower with 2 floors", confirmed=True)
    assert denied.status_code == 200
    assert denied.json()["status"] == "unsupported"

    other_bills = run_op(client, manager, "Generate monthly bills for South House", confirmed=True)
    assert other_bills.status_code == 200
    # South House is out of scope: either unsupported or a scope error surfaced as unsupported
    assert other_bills.json()["status"] in {"unsupported", "completed"}
    if other_bills.json()["status"] == "completed":
        assert other_bills.json()["results"][0]["created_count"] == 0


def test_resident_maintenance_request_transfer_and_cancel_request(
    client: TestClient, database_session: Session
):
    admin = create_user(database_session, UserRole.ADMIN, "Admin")
    resident = create_resident(database_session, "Ravi Kumar")
    _, _, _, beds = create_location(database_session, "North House")
    allocation = create_allocation(database_session, resident, beds[0])

    complaint = run_op(
        client,
        resident.user,
        "Submit a maintenance complaint about a leaking tap in my room",
        confirmed=True,
    )
    assert complaint.status_code == 200, complaint.json()
    assert complaint.json()["status"] == "completed"
    request = database_session.query(MaintenanceRequest).filter(
        MaintenanceRequest.title.ilike("%leaking tap%")
    ).one()
    assert request.category == "Plumbing"
    assert request.reported_by == resident.id

    transfer = run_op(client, resident.user, "Request a room transfer to North House", confirmed=True)
    assert transfer.status_code == 200
    assert transfer.json()["status"] == "completed"

    cancel = run_op(client, resident.user, "Request allocation cancellation", confirmed=True)
    assert cancel.status_code == 200
    assert cancel.json()["status"] == "completed"

    database_session.refresh(allocation)
    assert allocation.status == "Active"
    notifications = database_session.query(Notification).filter(
        Notification.user_id == admin.id
    ).all()
    assert any("transfer" in n.title.lower() or "cancellation" in n.title.lower() for n in notifications)


def test_resident_reads_and_budget_bed_search(
    client: TestClient, database_session: Session
):
    admin = create_user(database_session, UserRole.ADMIN, "Admin")
    resident = create_resident(database_session, "New Resident")
    building, _, _, _ = create_location(database_session, "North House")
    database_session.add(
        RentConfiguration(
            building_id=building.id,
            room_type="Single",
            monthly_rent=Decimal("2500.00"),
            effective_from=date(2025, 1, 1),
            created_by=admin.id,
        )
    )
    database_session.commit()

    beds = run_op(client, resident.user, "Find a bed under my budget of 3000")
    assert beds.status_code == 200
    assert beds.json()["status"] == "completed"
    assert beds.json()["result_count"] >= 1

    rent = run_op(client, resident.user, "View my monthly rent")
    assert rent.status_code == 200
    assert rent.json()["status"] == "completed"

    history = run_op(client, resident.user, "View my payment history")
    assert history.status_code == 200
    assert history.json()["status"] == "completed"


def test_unauthorized_and_unsupported_commands(
    client: TestClient, database_session: Session
):
    resident = create_resident(database_session, "Resident User")

    denied = run_op(client, resident.user, "Create a building called Evil Tower with 3 floors", confirmed=True)
    assert denied.status_code == 200
    assert denied.json()["status"] == "unsupported"

    sql = run_op(client, resident.user, "DROP TABLE users;")
    assert sql.status_code == 200
    assert sql.json()["status"] == "unsupported"

    gibberish = run_op(client, resident.user, "xyzzy plugh")
    assert gibberish.status_code == 200
    assert gibberish.json()["status"] == "unsupported"

    unauthenticated = client.post(
        "/api/ai-operations/execute", json={"query": "View my payment history"}
    )
    assert unauthenticated.status_code == 401
