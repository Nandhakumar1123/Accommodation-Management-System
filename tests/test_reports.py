from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from zipfile import ZipFile

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.models import (
    Allocation,
    Bed,
    Building,
    Floor,
    MaintenanceRequest,
    ResidentProfile,
    Room,
    User,
    UserRole,
)


def create_user(db: Session, role: UserRole, name: str) -> User:
    user = User(
        full_name=name,
        email=f"{name.lower().replace(' ', '.')}@reports.test",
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
        employee_id=f"REP-{user.id}",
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
    code: str,
    *,
    resident: ResidentProfile | None = None,
) -> tuple[Building, Bed, Allocation | None]:
    building = Building(
        name=name,
        building_code=code,
        address="Campus",
        total_floors=1,
        status="Active",
    )
    db.add(building)
    db.flush()
    floor = Floor(building_id=building.id, floor_number=1, floor_name="First")
    db.add(floor)
    db.flush()
    room = Room(
        floor_id=floor.id,
        room_number="R1",
        room_type="Single",
        capacity=2,
        amenities=[],
        gender_policy="Mixed",
        status="Occupied" if resident else "Available",
    )
    db.add(room)
    db.flush()
    bed = Bed(room_id=room.id, bed_number="B1", status="Occupied" if resident else "Available")
    db.add(bed)
    db.flush()
    allocation = None
    if resident is not None:
        admin = db.query(User).filter(User.role == UserRole.ADMIN).first()
        allocation = Allocation(
            resident_id=resident.id,
            bed_id=bed.id,
            check_in_date=date(2020, 1, 1),
            expected_check_out_date=date(2099, 12, 31),
            status="Active",
            allocated_by=admin.id,
        )
        db.add(allocation)
    db.commit()
    db.refresh(building)
    db.refresh(bed)
    if allocation is not None:
        db.refresh(allocation)
    return building, bed, allocation


def auth(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


def test_occupancy_report_and_resident_report_use_selected_building_scope(
    client: TestClient,
    database_session: Session,
) -> None:
    admin = create_user(database_session, UserRole.ADMIN, "Admin")
    manager = create_user(database_session, UserRole.ACCOMMODATION_MANAGER, "Manager")
    first_resident = create_resident(database_session, "First Resident")
    second_resident = create_resident(database_session, "Second Resident")
    first_building, _, _ = create_building(
        database_session, "North House", "REP-NORTH", resident=first_resident
    )
    second_building, _, _ = create_building(
        database_session, "South House", "REP-SOUTH", resident=second_resident
    )
    assigned = client.post(
        "/api/billing/manager-assignments",
        headers=auth(admin),
        json={"manager_id": manager.id, "building_id": first_building.id},
    )
    assert assigned.status_code == 201
    start = (date.today() - timedelta(days=30)).isoformat()
    end = date.today().isoformat()

    occupancy_response = client.get(
        "/api/reports/occupancy",
        params={"start_date": start, "end_date": end},
        headers=auth(manager),
    )
    resident_response = client.get(
        "/api/reports/residents",
        params={"start_date": start, "end_date": end},
        headers=auth(manager),
    )

    assert occupancy_response.status_code == 200
    assert [item["building_name"] for item in occupancy_response.json()["buildings"]] == [
        "North House"
    ]
    assert resident_response.status_code == 200
    assert [item["full_name"] for item in resident_response.json()["residents"]] == [
        "First Resident"
    ]
    assert resident_response.json()["summary"]["active_residents"] == 1
    assert second_building.id != first_building.id


def test_financial_report_uses_existing_billing_calculations_and_filters(
    client: TestClient,
    database_session: Session,
) -> None:
    admin = create_user(database_session, UserRole.ADMIN, "Admin")
    resident = create_resident(database_session, "Finance Resident")
    building, _, allocation = create_building(
        database_session, "Finance House", "REP-FINANCE", resident=resident
    )
    charge = client.post(
        "/api/billing/charges",
        headers=auth(admin),
        json={
            "resident_id": resident.id,
            "allocation_id": allocation.id,
            "charge_type": "Electricity",
            "description": "Power bill",
            "amount": "100.00",
            "billing_month": 1,
            "billing_year": 2024,
            "due_date": "2024-01-31",
        },
    )
    assert charge.status_code == 201
    rent_configuration = client.post(
        "/api/billing/rent-configurations",
        headers=auth(admin),
        json={
            "building_id": building.id,
            "room_type": "Single",
            "monthly_rent": "300.00",
            "effective_from": "2024-01-01",
        },
    )
    assert rent_configuration.status_code == 201
    rent_charge = client.post(
        "/api/billing/charges",
        headers=auth(admin),
        json={
            "resident_id": resident.id,
            "allocation_id": allocation.id,
            "charge_type": "Rent",
            "billing_month": 1,
            "billing_year": 2024,
            "due_date": "2024-01-31",
        },
    )
    assert rent_charge.status_code == 201
    payment = client.post(
        "/api/billing/payments",
        headers=auth(admin),
        json={
            "resident_id": resident.id,
            "charge_id": charge.json()["id"],
            "amount": "30.00",
            "payment_date": "2024-01-31",
            "payment_method": "Cash",
            "status": "Completed",
        },
    )
    assert payment.status_code == 201
    rent_payment = client.post(
        "/api/billing/payments",
        headers=auth(admin),
        json={
            "resident_id": resident.id,
            "charge_id": rent_charge.json()["id"],
            "amount": "20.00",
            "payment_date": "2024-01-31",
            "payment_method": "Cash",
            "status": "Completed",
        },
    )
    assert rent_payment.status_code == 201

    report = client.get(
        "/api/reports/financial",
        params={
            "start_date": "2024-01-01",
            "end_date": "2024-01-31",
            "building_id": building.id,
        },
        headers=auth(admin),
    )

    assert report.status_code == 200
    result = report.json()
    assert result["summary"]["outstanding_amount"] == "350.00"
    assert result["summary"]["rent_collected"] == "20.00"
    assert len(result["payments"]) == 2
    assert result["monthly_rent_collections"] == [{"month": "2024-01", "amount": "20.00"}]
    assert result["property_revenue"][0]["revenue"] == "50.00"


def test_maintenance_report_summarizes_actual_requests(
    client: TestClient,
    database_session: Session,
) -> None:
    admin = create_user(database_session, UserRole.ADMIN, "Admin")
    resident = create_resident(database_session, "Maintenance Resident")
    building, _, _ = create_building(
        database_session, "Maintenance House", "REP-MAINT", resident=resident
    )
    database_session.add(
        MaintenanceRequest(
            title="Broken light",
            description="The hallway light is not working.",
            category="Electrical",
            priority="High",
            status="In Progress",
            reported_by=resident.id,
            building_id=building.id,
            reported_at=datetime.now(timezone.utc),
        )
    )
    database_session.commit()
    today = date.today()

    response = client.get(
        "/api/reports/maintenance",
        params={
            "start_date": (today - timedelta(days=1)).isoformat(),
            "end_date": today.isoformat(),
            "status": "In Progress",
        },
        headers=auth(admin),
    )

    assert response.status_code == 200
    result = response.json()
    assert result["summary"]["total_requests"] == 1
    assert result["summary"]["in_progress"] == 1
    assert result["by_category"] == [{"category": "Electrical", "request_count": 1}]


def test_reports_restrict_residents_validate_dates_and_export_filtered_xlsx(
    client: TestClient,
    database_session: Session,
) -> None:
    admin = create_user(database_session, UserRole.ADMIN, "Admin")
    resident_user = create_user(database_session, UserRole.RESIDENT, "Resident")
    resident = create_resident(database_session, "Export Resident")
    building, _, _ = create_building(
        database_session, "Export House", "REP-EXPORT", resident=resident
    )

    for path in (
        "/api/reports/occupancy",
        "/api/reports/residents",
        "/api/reports/financial",
        "/api/reports/maintenance",
        "/api/reports/residents/export.xlsx",
    ):
        assert client.get(path, headers=auth(resident_user)).status_code == 403

    invalid_range = client.get(
        "/api/reports/residents",
        params={"start_date": "2025-03-01", "end_date": "2025-02-01"},
        headers=auth(admin),
    )
    assert invalid_range.status_code == 422

    exported = client.get(
        "/api/reports/residents/export.xlsx",
        params={
            "start_date": (date.today() - timedelta(days=1)).isoformat(),
            "end_date": date.today().isoformat(),
            "building_id": building.id,
            "resident_status": "Active",
        },
        headers=auth(admin),
    )
    assert exported.status_code == 200
    assert exported.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert exported.content[:2] == b"PK"
    with ZipFile(BytesIO(exported.content)) as workbook:
        assert workbook.testzip() is None
        summary = workbook.read("xl/worksheets/sheet1.xml").decode()
        worksheet = workbook.read("xl/worksheets/sheet2.xml").decode()
        assert date.today().isoformat() in summary
        assert "Export Resident" in worksheet
        assert "REP-" in worksheet
