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
        email=f"{name.lower().replace(' ', '.')}@search.test",
        hashed_password="hidden",
        role=role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def create_resident(db: Session, name: str) -> ResidentProfile:
    user = create_user(db, UserRole.RESIDENT, name)
    profile = ResidentProfile(
        user_id=user.id,
        employee_id=f"SEARCH-{user.id}",
        phone_number="9876543210",
        department="Operations",
        designation="Engineer",
        date_of_joining=date(2020, 1, 1),
        gender="Female",
        emergency_contact_name="Private Contact",
        emergency_contact_number="9876543211",
        address="Private Address",
        status="Active",
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


def create_location(db: Session, name: str, *, bed_count: int = 2):
    building = Building(
        name=name,
        building_code=f"SEARCH-{db.query(Building).count() + 1}",
        address="Campus",
        total_floors=1,
        status="Active",
    )
    db.add(building)
    db.flush()
    floor = Floor(building_id=building.id, floor_number=1, floor_name="First Floor")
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
        Bed(room_id=room.id, bed_number=f"Bed {number}", status="Available")
        for number in range(1, bed_count + 1)
    ]
    db.add_all(beds)
    db.commit()
    return building, floor, room, beds


def create_allocation(db: Session, resident: ResidentProfile, bed: Bed) -> Allocation:
    admin = db.query(User).filter(User.role == UserRole.ADMIN).first()
    if admin is None:
        admin = create_user(db, UserRole.ADMIN, "Search Admin")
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


def search(client: TestClient, actor: User, query: str, **pagination):
    return client.post(
        "/api/search/natural-language",
        headers=auth(actor),
        json={"query": query, **pagination},
    )


def test_available_bed_query_applies_building_budget_and_pagination(
    client: TestClient, database_session: Session
):
    admin = create_user(database_session, UserRole.ADMIN, "Admin")
    building, _, _, beds = create_location(database_session, "North House")
    database_session.add(
        RentConfiguration(
            building_id=building.id,
            room_type="Single",
            monthly_rent=Decimal("7200.00"),
            effective_from=date(2020, 1, 1),
            created_by=admin.id,
        )
    )
    database_session.commit()

    response = search(
        client,
        admin,
        "Show available beds in North House under 8000",
        page_size=1,
    )

    assert response.status_code == 200
    data = response.json()
    assert data["intent"] == "available_beds"
    assert data["result_count"] == 2
    assert data["results_returned"] == 1
    assert data["pages"] == 2
    assert data["results"][0]["bed_id"] == beds[0].id
    assert data["results"][0]["monthly_rent"] == "7200.00"
    assert data["filters"]["rent_limit"] == "8000"


def test_building_occupancy_uses_active_allocations(
    client: TestClient, database_session: Session
):
    admin = create_user(database_session, UserRole.ADMIN, "Admin")
    resident = create_resident(database_session, "Occupant")
    building, _, _, beds = create_location(database_session, "North House")
    create_allocation(database_session, resident, beds[0])

    response = search(client, admin, "Which buildings have the highest occupancy?")

    assert response.status_code == 200
    result = response.json()["results"][0]
    assert result["building_id"] == building.id
    assert result["total_beds"] == 2
    assert result["occupied_beds"] == 1
    assert result["occupancy_percentage"] == 50.0


def test_available_bed_search_enforces_gender_policy_and_excludes_maintenance(
    client: TestClient, database_session: Session
):
    admin = create_user(database_session, UserRole.ADMIN, "Admin")
    reporter = create_resident(database_session, "Reporter")
    female_building, _, _, female_beds = create_location(database_session, "Female House")
    male_building, _, _, male_beds = create_location(database_session, "Male House")
    male_room = database_session.query(Room).filter(
        Room.floor.has(building_id=male_building.id)
    ).one()
    male_room.gender_policy = "Male"
    maintenance_building, _, maintenance_room, maintenance_beds = create_location(
        database_session, "Maintenance House"
    )
    database_session.add(
        MaintenanceRequest(
            title="Room repair",
            description="Repair required",
            category="Furniture",
            status="Open",
            reported_by=reporter.id,
            building_id=maintenance_building.id,
            room_id=maintenance_room.id,
            bed_id=maintenance_beds[0].id,
        )
    )
    female_room = database_session.query(Room).filter(
        Room.floor.has(building_id=female_building.id)
    ).one()
    female_room.gender_policy = "Female"
    database_session.commit()

    response = search(client, admin, "Show available beds for female residents")

    assert response.status_code == 200
    result_ids = {item["bed_id"] for item in response.json()["results"]}
    assert set(bed.id for bed in female_beds).issubset(result_ids)
    assert all(bed.id not in result_ids for bed in male_beds)
    assert maintenance_beds[0].id not in result_ids


def test_resident_and_maintenance_intents_return_scoped_records(
    client: TestClient, database_session: Session
):
    admin = create_user(database_session, UserRole.ADMIN, "Admin")
    resident = create_resident(database_session, "Asha Resident")
    other = create_resident(database_session, "Other Resident")
    building, _, room, beds = create_location(database_session, "North House")
    create_allocation(database_session, resident, beds[0])
    create_allocation(database_session, other, beds[1])
    database_session.add(
        MaintenanceRequest(
            title="Leaking tap",
            description="Private request description",
            category="Plumbing",
            status="Open",
            reported_by=resident.id,
            building_id=building.id,
            room_id=room.id,
        )
    )
    database_session.commit()

    own_residents = search(client, resident.user, "Show residents with active allocations")
    assert own_residents.status_code == 200
    resident_results = own_residents.json()["results"]
    assert [item["resident_name"] for item in resident_results] == ["Asha Resident"]
    assert "emergency_contact_number" not in resident_results[0]
    assert "Private Address" not in str(resident_results[0])

    own_maintenance = search(client, resident.user, "Find residents with pending maintenance requests")
    assert own_maintenance.status_code == 200
    maintenance_results = own_maintenance.json()["results"]
    assert len(maintenance_results) == 1
    assert maintenance_results[0]["title"] == "Leaking tap"
    assert "Private request description" not in str(maintenance_results[0])

    all_residents = search(client, admin, "Show residents with active allocations")
    assert {item["resident_name"] for item in all_residents.json()["results"]} == {
        "Asha Resident",
        "Other Resident",
    }


def test_outstanding_billing_search_returns_only_charge_financial_fields(
    client: TestClient, database_session: Session
):
    admin = create_user(database_session, UserRole.ADMIN, "Admin")
    resident = create_resident(database_session, "Resident")
    building, _, _, beds = create_location(database_session, "North House")
    allocation = create_allocation(database_session, resident, beds[0])
    charge = ResidentCharge(
        resident_id=resident.id,
        allocation_id=allocation.id,
        charge_type="Rent",
        description="Confidential charge description",
        amount=Decimal("3000.00"),
        billing_month=1,
        billing_year=2026,
        due_date=date(2026, 1, 5),
        status="Overdue",
        created_by=admin.id,
    )
    database_session.add(charge)
    database_session.commit()

    response = search(client, admin, "Show overdue rent payments")

    assert response.status_code == 200
    result = response.json()["results"][0]
    assert result["charge_type"] == "Rent"
    assert result["outstanding_amount"] == "3000.00"
    assert "Confidential charge description" not in str(result)


def test_manager_search_is_restricted_to_assigned_buildings(
    client: TestClient, database_session: Session
):
    admin = create_user(database_session, UserRole.ADMIN, "Admin")
    manager = create_user(database_session, UserRole.ACCOMMODATION_MANAGER, "Manager")
    allowed_resident = create_resident(database_session, "Allowed Resident")
    denied_resident = create_resident(database_session, "Denied Resident")
    allowed_building, _, _, allowed_beds = create_location(database_session, "North House")
    create_allocation(database_session, allowed_resident, allowed_beds[0])
    _, _, _, denied_beds = create_location(database_session, "South House")
    create_allocation(database_session, denied_resident, denied_beds[0])
    database_session.add(
        BuildingBillingAssignment(
            manager_id=manager.id,
            building_id=allowed_building.id,
            assigned_by=admin.id,
        )
    )
    database_session.commit()

    response = search(client, manager, "Show residents with active allocations")

    assert response.status_code == 200
    assert [item["resident_name"] for item in response.json()["results"]] == [
        "Allowed Resident"
    ]

    hidden_building = search(client, manager, "Show available beds in South House")
    assert hidden_building.status_code == 200
    assert hidden_building.json()["results"] == []


def test_sql_like_and_unsupported_queries_never_execute(
    client: TestClient, database_session: Session
):
    admin = create_user(database_session, UserRole.ADMIN, "Admin")

    response = search(client, admin, "DROP TABLE users;")

    assert response.status_code == 200
    assert response.json()["intent"] == "unsupported"
    assert response.json()["results"] == []
    assert "not accepted" in response.json()["explanation"]

    invalid_date = search(client, admin, "Show residents after 2026-99-00")
    assert invalid_date.status_code == 422


def test_residents_cannot_search_global_beds_or_occupancy(
    client: TestClient, database_session: Session
):
    resident = create_resident(database_session, "Resident")

    for query in ("Show available beds", "Which buildings have the highest occupancy?"):
        response = search(client, resident.user, query)
        assert response.status_code == 403
