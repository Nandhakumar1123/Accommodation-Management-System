from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.models import Allocation, Bed, Building, Floor, ResidentProfile, Room, User, UserRole


def create_user(db: Session, role: UserRole, name: str) -> User:
    user = User(
        full_name=name,
        email=f"{name.lower().replace(' ', '.')}@occupancy.test",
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
        employee_id=f"OCC-{user.id}",
        phone_number="9876543210",
        department="Operations",
        designation="Engineer",
        date_of_joining=date(2020, 1, 1),
        gender="Female",
        emergency_contact_name="Contact",
        emergency_contact_number="9876543211",
        address="Campus",
        status="Active",
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


def create_building(
    db: Session,
    name: str,
    *,
    bed_count: int = 0,
    room_status: str = "Available",
) -> tuple[Building, list[Bed]]:
    building = Building(
        name=name,
        building_code=f"OCC-{db.query(Building).count() + 1}",
        address="Campus",
        total_floors=1,
        status="Active",
    )
    db.add(building)
    db.flush()
    floor = Floor(building_id=building.id, floor_number=1, floor_name="First")
    db.add(floor)
    db.flush()
    room_specs = [(3, 3), (2, 2)] if bed_count == 5 else [(max(bed_count, 2), bed_count)]
    beds = []
    bed_number = 1
    for room_index, (capacity, room_bed_count) in enumerate(room_specs, start=1):
        room = Room(
            floor_id=floor.id,
            room_number=f"R{room_index}",
            room_type="Shared",
            capacity=capacity,
            amenities=[],
            gender_policy="Mixed",
            status=room_status,
        )
        db.add(room)
        db.flush()
        room_beds = [
            Bed(
                room_id=room.id,
                bed_number=f"Bed {bed_number + index}",
                status="Available",
                created_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
            )
            for index in range(room_bed_count)
        ]
        bed_number += room_bed_count
        beds.extend(room_beds)
    db.add_all(beds)
    db.commit()
    for bed in beds:
        db.refresh(bed)
    return building, beds


def add_allocation(
    db: Session,
    allocator: User,
    resident: ResidentProfile,
    bed: Bed,
    *,
    check_in: date,
    expected_checkout: date,
    status: str = "Active",
    actual_checkout: date | None = None,
) -> Allocation:
    allocation = Allocation(
        resident_id=resident.id,
        bed_id=bed.id,
        check_in_date=check_in,
        expected_check_out_date=expected_checkout,
        actual_check_out_date=actual_checkout,
        status=status,
        allocated_by=allocator.id,
    )
    db.add(allocation)
    db.commit()
    db.refresh(allocation)
    return allocation


def auth(user: User) -> dict[str, str]:
    token = create_access_token(user.id)
    return {"Authorization": f"Bearer {token}"}


def test_current_occupancy_uses_status_and_dates(
    client: TestClient,
    database_session: Session,
) -> None:
    admin = create_user(database_session, UserRole.ADMIN, "Admin")
    residents = [create_resident(database_session, f"Resident {i}") for i in range(5)]
    _, beds = create_building(database_session, "North House", bed_count=5)
    today = date.today()
    add_allocation(
        database_session, admin, residents[0], beds[0],
        check_in=today - timedelta(days=5), expected_checkout=today + timedelta(days=5),
    )
    add_allocation(
        database_session, admin, residents[1], beds[1],
        check_in=today + timedelta(days=1), expected_checkout=today + timedelta(days=10),
    )
    add_allocation(
        database_session, admin, residents[2], beds[2],
        check_in=today - timedelta(days=10), expected_checkout=today - timedelta(days=1),
    )
    add_allocation(
        database_session, admin, residents[3], beds[3],
        check_in=today - timedelta(days=10), expected_checkout=today,
        actual_checkout=today, status="Completed",
    )
    add_allocation(
        database_session, admin, residents[4], beds[4],
        check_in=today - timedelta(days=10), expected_checkout=today + timedelta(days=10),
        status="Cancelled",
    )
    beds[0].status = beds[1].status = beds[2].status = "Occupied"
    database_session.commit()

    response = client.get("/api/occupancy/summary", headers=auth(admin))

    assert response.status_code == 200
    result = response.json()
    assert result["total_bed_capacity"] == 5
    assert result["currently_occupied_beds"] == 1
    assert result["available_beds"] == 2
    assert result["unavailable_beds"] == 2
    assert result["occupancy_percentage"] == 20.0
    assert result["properties"][0]["building_name"] == "North House"


def test_historical_occupancy_includes_completed_actual_checkout_and_missing_months(
    client: TestClient,
    database_session: Session,
) -> None:
    admin = create_user(database_session, UserRole.ADMIN, "Admin")
    first = create_resident(database_session, "First Resident")
    second = create_resident(database_session, "Second Resident")
    cancelled = create_resident(database_session, "Cancelled Resident")
    _, beds = create_building(database_session, "History House", bed_count=4)
    add_allocation(
        database_session, admin, first, beds[0],
        check_in=date(2025, 1, 15), expected_checkout=date(2025, 3, 1),
        actual_checkout=date(2025, 2, 10), status="Completed",
    )
    add_allocation(
        database_session, admin, second, beds[1],
        check_in=date(2025, 2, 1), expected_checkout=date(2025, 2, 28),
    )
    add_allocation(
        database_session, admin, cancelled, beds[2],
        check_in=date(2025, 1, 1), expected_checkout=date(2025, 3, 31),
        status="Cancelled",
    )

    response = client.get(
        "/api/occupancy/forecast",
        params={"date_from": "2025-01-01", "date_to": "2025-03-31"},
        headers=auth(admin),
    )

    assert response.status_code == 200
    historical = response.json()["historical"]
    assert [point["month"] for point in historical] == ["2025-01", "2025-02", "2025-03"]
    assert [point["occupied_beds"] for point in historical] == [1, 1, 0]
    assert [point["kind"] for point in historical] == ["actual", "actual", "actual"]


def test_forecast_uses_three_month_moving_average_and_returns_next_three_months(
    client: TestClient,
    database_session: Session,
) -> None:
    admin = create_user(database_session, UserRole.ADMIN, "Admin")
    residents = [create_resident(database_session, f"Forecast Resident {i}") for i in range(3)]
    _, beds = create_building(database_session, "Forecast House", bed_count=4)
    for index, resident in enumerate(residents):
        add_allocation(
            database_session, admin, resident, beds[index],
            check_in=date(2025, index + 1, 1),
            expected_checkout=date(2025, 3, 31),
        )

    response = client.get(
        "/api/occupancy/forecast",
        params={"date_from": "2025-01-01", "date_to": "2025-03-31"},
        headers=auth(admin),
    )

    assert response.status_code == 200
    result = response.json()
    assert [point["occupancy_percentage"] for point in result["historical"]] == [25.0, 50.0, 75.0]
    assert [point["month"] for point in result["forecast"]] == ["2025-04", "2025-05", "2025-06"]
    assert [point["occupancy_percentage"] for point in result["forecast"]] == [50.0, 50.0, 50.0]
    assert all(point["kind"] == "predicted" for point in result["forecast"])
    assert "moving average" in result["forecast_method"].lower()
    comparison = result["property_comparisons"][0]
    assert comparison["building_name"] == "Forecast House"
    assert comparison["forecast"][0]["estimated_occupied_beds"] == 2.0


def test_zero_capacity_and_empty_dataset_are_safe(
    client: TestClient,
    database_session: Session,
) -> None:
    admin = create_user(database_session, UserRole.ADMIN, "Admin")
    create_building(database_session, "No Beds House")

    summary = client.get("/api/occupancy/summary", headers=auth(admin))
    empty_forecast = client.get(
        "/api/occupancy/forecast",
        params={"date_from": "2025-01-01", "date_to": "2025-01-31"},
        headers=auth(admin),
    )

    assert summary.status_code == 200
    assert summary.json()["total_bed_capacity"] == 0
    assert summary.json()["occupancy_percentage"] == 0
    assert summary.json()["properties"][0]["available_beds"] == 0
    assert empty_forecast.status_code == 200
    assert empty_forecast.json()["forecast"][0]["occupancy_percentage"] is None


def test_empty_property_data_returns_zero_summary(
    client: TestClient,
    database_session: Session,
) -> None:
    admin = create_user(database_session, UserRole.ADMIN, "Admin")

    response = client.get("/api/occupancy/summary", headers=auth(admin))

    assert response.status_code == 200
    assert response.json()["properties"] == []
    assert response.json()["total_bed_capacity"] == 0
    assert response.json()["currently_occupied_beds"] == 0
    assert response.json()["occupancy_percentage"] == 0


def test_occupancy_rejects_invalid_date_ranges(
    client: TestClient,
    database_session: Session,
) -> None:
    admin = create_user(database_session, UserRole.ADMIN, "Admin")
    future = date.today() + timedelta(days=1)

    reversed_range = client.get(
        "/api/occupancy/forecast",
        params={"date_from": "2025-04-01", "date_to": "2025-03-01"},
        headers=auth(admin),
    )
    future_range = client.get(
        "/api/occupancy/forecast",
        params={"date_to": future.isoformat()},
        headers=auth(admin),
    )
    excessive_range = client.get(
        "/api/occupancy/forecast",
        params={"date_from": "2010-01-01", "date_to": date.today().isoformat()},
        headers=auth(admin),
    )

    assert reversed_range.status_code == 422
    assert future_range.status_code == 422
    assert excessive_range.status_code == 422


def test_only_admins_and_managers_can_access_occupancy_analytics(
    client: TestClient,
    database_session: Session,
) -> None:
    admin = create_user(database_session, UserRole.ADMIN, "Admin")
    manager = create_user(database_session, UserRole.ACCOMMODATION_MANAGER, "Manager")
    resident = create_user(database_session, UserRole.RESIDENT, "Resident")

    for endpoint in ("/api/occupancy/summary", "/api/occupancy/forecast"):
        assert client.get(endpoint, headers=auth(admin)).status_code == 200
        assert client.get(endpoint, headers=auth(manager)).status_code == 200
        assert client.get(endpoint, headers=auth(resident)).status_code == 403
