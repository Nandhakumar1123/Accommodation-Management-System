from datetime import date
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.models import Allocation, Bed, Building, Floor, ResidentProfile, Room, User, UserRole
from app.services.notifications import process_rent_reminders


def create_user(db: Session, role: UserRole, name: str) -> User:
    user = User(full_name=name, email=f"{name.lower().replace(' ', '.')}@billing.test", hashed_password="hidden", role=role)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def create_resident(db: Session, name: str) -> ResidentProfile:
    user = create_user(db, UserRole.RESIDENT, name)
    profile = ResidentProfile(
        user_id=user.id, employee_id=f"BILL-{user.id}", phone_number="9876543210", department="Operations",
        designation="Engineer", date_of_joining=date(2020, 1, 1), gender="Female",
        emergency_contact_name="Contact", emergency_contact_number="9876543211", address="Campus", status="Active",
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


def create_allocation(db: Session, profile: ResidentProfile, start=date(2024, 1, 1), end=date(2024, 12, 31), status="Active"):
    suffix = profile.id
    building = Building(name=f"Billing {suffix}", building_code=f"BILL-{suffix}", address="Campus", total_floors=1, status="Active")
    db.add(building)
    db.flush()
    floor = Floor(building_id=building.id, floor_number=0, floor_name="Ground")
    db.add(floor)
    db.flush()
    room = Room(floor_id=floor.id, room_number=f"B{suffix}", room_type="Single", capacity=1, amenities=[], gender_policy="Female", status="Occupied")
    db.add(room)
    db.flush()
    bed = Bed(room_id=room.id, bed_number=f"BED{suffix}", status="Occupied")
    db.add(bed)
    db.flush()
    allocator = db.query(User).filter(User.role == UserRole.ADMIN).first()
    if allocator is None:
        allocator = create_user(db, UserRole.ADMIN, f"Billing Admin {suffix}")
    allocation = Allocation(
        resident_id=profile.id, bed_id=bed.id, check_in_date=start, expected_check_out_date=end,
        actual_check_out_date=end if status == "Completed" else None, status=status, allocated_by=allocator.id,
    )
    db.add(allocation)
    db.commit()
    db.refresh(allocation)
    return building, allocation


def auth(user: User):
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


def assign_building(client: TestClient, admin: User, manager: User, building_id: int):
    return client.post(
        "/api/billing/manager-assignments",
        headers=auth(admin),
        json={"manager_id": manager.id, "building_id": building_id},
    )


def configure(client: TestClient, admin: User, building_id: int, rent="3100.00", effective_from="2024-01-01", effective_until=None):
    return client.post("/api/billing/rent-configurations", headers=auth(admin), json={
        "building_id": building_id, "room_type": "Single", "monthly_rent": rent,
        "effective_from": effective_from, "effective_until": effective_until,
    })


def rent_charge(client: TestClient, actor: User, profile: ResidentProfile, allocation: Allocation, month=1, year=2024):
    return client.post("/api/billing/charges", headers=auth(actor), json={
        "resident_id": profile.id, "allocation_id": allocation.id, "charge_type": "Rent",
        "billing_month": month, "billing_year": year,
    })


def test_admin_creates_rent_configuration_and_monthly_rent_calculates_full_and_leap_month(client: TestClient, database_session: Session):
    admin = create_user(database_session, UserRole.ADMIN, "Billing Admin")
    resident = create_resident(database_session, "Resident One")
    building, allocation = create_allocation(database_session, resident)
    config = configure(client, admin, building.id, rent="2900.00", effective_from="2024-01-01")
    assert config.status_code == 201
    january = rent_charge(client, admin, resident, allocation, 1, 2024)
    assert january.status_code == 201
    assert january.json()["amount"] == "2900.00"
    posted_notifications = client.get("/api/notifications", headers=auth(resident.user)).json()
    assert [item["title"] for item in posted_notifications["items"]] == ["Rent charge posted"]
    due_reminders = process_rent_reminders(database_session, as_of=date(2024, 1, 28))
    assert due_reminders == {
        "due_notifications_created": 1,
        "overdue_notifications_created": 0,
    }
    repeated_reminders = process_rent_reminders(database_session, as_of=date(2024, 1, 28))
    assert repeated_reminders == {
        "due_notifications_created": 0,
        "overdue_notifications_created": 0,
    }

    february_resident = create_resident(database_session, "Resident Two")
    february_building, february_allocation = create_allocation(database_session, february_resident)
    assert configure(client, admin, february_building.id, rent="2900.00", effective_from="2024-02-01").status_code == 201
    february = rent_charge(client, admin, february_resident, february_allocation, 2, 2024)
    assert february.status_code == 201
    assert february.json()["amount"] == "2900.00"
    assert february.json()["rent_rate_snapshot"][0]["occupied_days"] == 29


def test_proration_uses_inclusive_occupied_calendar_days_for_checkin_and_checkout(client: TestClient, database_session: Session):
    admin = create_user(database_session, UserRole.ADMIN, "Billing Admin")
    arriving = create_resident(database_session, "Arriving Resident")
    building, allocation = create_allocation(database_session, arriving, start=date(2024, 1, 16))
    configure(client, admin, building.id, rent="3100.00")
    created = rent_charge(client, admin, arriving, allocation)
    assert created.status_code == 201
    assert created.json()["amount"] == "1600.00"

    leaving = create_resident(database_session, "Leaving Resident")
    leaving_building, leaving_allocation = create_allocation(
        database_session, leaving, start=date(2024, 1, 1), end=date(2024, 1, 15), status="Completed"
    )
    configure(client, admin, leaving_building.id, rent="3100.00")
    checkout_charge = rent_charge(client, admin, leaving, leaving_allocation)
    assert checkout_charge.status_code == 201
    assert checkout_charge.json()["amount"] == "1500.00"


def test_rent_rate_successor_keeps_existing_version_and_charge_snapshot(client: TestClient, database_session: Session):
    admin = create_user(database_session, UserRole.ADMIN, "Billing Admin")
    resident = create_resident(database_session, "Resident One")
    building, allocation = create_allocation(database_session, resident)
    original = configure(client, admin, building.id, rent="3100.00", effective_from="2024-01-01")
    assert original.status_code == 201
    charged = rent_charge(client, admin, resident, allocation)
    assert charged.json()["amount"] == "3100.00"
    successor = client.put(
        f"/api/billing/rent-configurations/{original.json()['id']}", headers=auth(admin),
        json={"monthly_rent": "6200.00", "effective_from": "2024-02-01", "effective_until": None},
    )
    assert successor.status_code == 200
    assert successor.json()["monthly_rent"] == "6200.00"
    assert successor.json()["id"] != original.json()["id"]
    assert client.get("/api/billing/charges", headers=auth(admin)).json()["items"][0]["amount"] == "3100.00"


def test_overlapping_active_rent_configuration_is_rejected(client: TestClient, database_session: Session):
    admin = create_user(database_session, UserRole.ADMIN, "Billing Admin")
    resident = create_resident(database_session, "Resident One")
    building, _ = create_allocation(database_session, resident)
    original = configure(client, admin, building.id, effective_from="2024-01-01")
    assert original.status_code == 201

    overlapping = configure(
        client,
        admin,
        building.id,
        rent="4200.00",
        effective_from="2024-02-01",
        effective_until="2024-03-01",
    )
    assert overlapping.status_code == 409


def test_additional_charge_payment_outstanding_and_overpayment(client: TestClient, database_session: Session):
    admin = create_user(database_session, UserRole.ADMIN, "Billing Admin")
    manager = create_user(database_session, UserRole.ACCOMMODATION_MANAGER, "Billing Manager")
    resident = create_resident(database_session, "Resident One")
    building, allocation = create_allocation(database_session, resident)
    assert assign_building(client, admin, manager, building.id).status_code == 201
    additional = client.post("/api/billing/charges", headers=auth(manager), json={
        "resident_id": resident.id, "allocation_id": allocation.id, "charge_type": "Electricity",
        "description": "January electricity", "amount": "250.00", "billing_month": 1, "billing_year": 2024,
    })
    assert additional.status_code == 201
    payment = client.post("/api/billing/payments", headers=auth(manager), json={
        "resident_id": resident.id, "charge_id": additional.json()["id"], "amount": "100.00", "payment_date": "2024-01-31",
        "payment_method": "UPI", "reference_number": "PAY-100", "status": "Completed",
    })
    assert payment.status_code == 201
    statement = client.get(f"/api/billing/residents/{resident.id}/statement", headers=auth(manager)).json()
    assert statement["total_billed"] == "250.00"
    assert statement["total_completed_payments"] == "100.00"
    assert statement["outstanding_balance"] == "150.00"
    overpayment = client.post("/api/billing/payments", headers=auth(admin), json={
        "resident_id": resident.id, "amount": "150.01", "payment_method": "Cash",
    })
    assert overpayment.status_code == 409


def test_duplicate_rent_charge_and_pagination_filters(client: TestClient, database_session: Session):
    admin = create_user(database_session, UserRole.ADMIN, "Billing Admin")
    manager = create_user(database_session, UserRole.ACCOMMODATION_MANAGER, "Billing Manager")
    first = create_resident(database_session, "Resident One")
    second = create_resident(database_session, "Resident Two")
    first_building, first_allocation = create_allocation(database_session, first)
    second_building, second_allocation = create_allocation(database_session, second)
    assert assign_building(client, admin, manager, first_building.id).status_code == 201
    assert assign_building(client, admin, manager, second_building.id).status_code == 201
    configure(client, admin, first_building.id)
    configure(client, admin, second_building.id)
    assert rent_charge(client, manager, first, first_allocation).status_code == 201
    assert rent_charge(client, manager, first, first_allocation).status_code == 409
    assert rent_charge(client, manager, second, second_allocation).status_code == 201
    other = client.post("/api/billing/charges", headers=auth(manager), json={
        "resident_id": second.id, "allocation_id": second_allocation.id, "charge_type": "Water",
        "amount": "50.00", "billing_month": 1, "billing_year": 2024,
    })
    assert other.status_code == 201
    paged = client.get("/api/billing/charges?billing_month=1&billing_year=2024&page=2&page_size=1", headers=auth(manager)).json()
    assert paged["total"] == 3
    assert len(paged["items"]) == 1


def test_resident_financial_access_is_private_and_writes_are_forbidden(client: TestClient, database_session: Session):
    admin = create_user(database_session, UserRole.ADMIN, "Billing Admin")
    owner = create_resident(database_session, "Owner Resident")
    other = create_resident(database_session, "Other Resident")
    building, allocation = create_allocation(database_session, owner)
    manager = create_user(database_session, UserRole.ACCOMMODATION_MANAGER, "Billing Manager")
    assert assign_building(client, admin, manager, building.id).status_code == 201
    charge = client.post("/api/billing/charges", headers=auth(manager), json={
        "resident_id": owner.id, "allocation_id": allocation.id, "charge_type": "Water",
        "amount": "40.00", "billing_month": 1, "billing_year": 2024,
    })
    assert charge.status_code == 201
    assert client.get(f"/api/billing/residents/{owner.id}/statement", headers=auth(other.user)).status_code == 404
    assert client.get(f"/api/billing/residents/{owner.id}/statement", headers=auth(owner.user)).status_code == 200
    own_charges = client.get("/api/billing/charges", headers=auth(owner.user)).json()
    assert own_charges["total"] == 1
    assert own_charges["items"][0]["resident_id"] == owner.id
    assert client.post("/api/billing/payments", headers=auth(owner.user), json={"resident_id": owner.id, "amount": "1.00", "payment_method": "Cash"}).status_code == 403
    assert client.post("/api/billing/rent-configurations", headers=auth(manager), json={"building_id": building.id, "monthly_rent": "10", "effective_from": "2024-01-01"}).status_code == 403


def test_invalid_money_and_resident_allocation_mismatch_are_rejected(client: TestClient, database_session: Session):
    admin = create_user(database_session, UserRole.ADMIN, "Billing Admin")
    resident = create_resident(database_session, "Resident One")
    other = create_resident(database_session, "Resident Two")
    building, allocation = create_allocation(database_session, resident)
    invalid_config = configure(client, admin, building.id, rent="-1.00")
    assert invalid_config.status_code == 422
    negative_payment = client.post("/api/billing/payments", headers=auth(admin), json={
        "resident_id": resident.id, "amount": "-0.01", "payment_method": "Cash",
    })
    assert negative_payment.status_code == 422
    mismatch = client.post("/api/billing/charges", headers=auth(admin), json={
        "resident_id": other.id, "allocation_id": allocation.id, "charge_type": "Other",
        "amount": "20.00", "billing_month": 1, "billing_year": 2024,
    })
    assert mismatch.status_code == 422


def test_rent_generation_is_idempotent_and_charge_details_include_status(client: TestClient, database_session: Session):
    admin = create_user(database_session, UserRole.ADMIN, "Billing Admin")
    manager = create_user(database_session, UserRole.ACCOMMODATION_MANAGER, "Billing Manager")
    resident = create_resident(database_session, "Generation Resident")
    building, allocation = create_allocation(database_session, resident)
    assert assign_building(client, admin, manager, building.id).status_code == 201
    configure(client, admin, building.id)

    url = "/api/billing/charges/generate-rent"
    payload = {"billing_month": 1, "billing_year": 2024, "building_id": building.id}
    first = client.post(url, headers=auth(manager), json=payload)
    second = client.post(url, headers=auth(manager), json=payload)

    assert first.status_code == 200
    assert first.json()["created_count"] == 1
    assert first.json()["failed_count"] == 0
    assert second.json()["created_count"] == 0
    assert second.json()["skipped_count"] == 1
    charge_id = first.json()["charges"][0]["id"]
    charge = client.get(f"/api/billing/charges/{charge_id}", headers=auth(manager))
    assert charge.status_code == 200
    assert charge.json()["allocation_id"] == allocation.id
    assert charge.json()["due_date"] == "2024-01-31"


def test_payment_allocations_update_charge_status_and_failed_payments_do_not_reduce_balance(
    client: TestClient, database_session: Session
):
    manager = create_user(database_session, UserRole.ACCOMMODATION_MANAGER, "Billing Manager")
    resident = create_resident(database_session, "Payment Resident")
    admin = create_user(database_session, UserRole.ADMIN, "Payment Admin")
    building, allocation = create_allocation(database_session, resident)
    assert assign_building(client, admin, manager, building.id).status_code == 201
    charge = client.post("/api/billing/charges", headers=auth(manager), json={
        "resident_id": resident.id, "allocation_id": allocation.id, "charge_type": "Electricity",
        "amount": "100.00", "billing_month": 1, "billing_year": 2024, "due_date": "2099-12-31",
    }).json()

    failed = client.post("/api/billing/payments", headers=auth(manager), json={
        "resident_id": resident.id, "charge_id": charge["id"], "amount": "20.00",
        "payment_method": "Cash", "status": "Failed",
    })
    assert failed.status_code == 201
    assert failed.json()["allocations"] == [{"charge_id": charge["id"], "amount": "20.00"}]
    assert client.get(f"/api/billing/charges/{charge['id']}", headers=auth(manager)).json()["outstanding_amount"] == "100.00"

    partial = client.post("/api/billing/payments", headers=auth(manager), json={
        "resident_id": resident.id, "charge_id": charge["id"], "amount": "40.00",
        "payment_method": "UPI",
    })
    assert partial.status_code == 201
    assert partial.json()["allocations"] == [{"charge_id": charge["id"], "amount": "40.00"}]
    partial_charge = client.get(f"/api/billing/charges/{charge['id']}", headers=auth(manager)).json()
    assert partial_charge["status"] == "Partially Paid"
    assert partial_charge["amount_paid"] == "40.00"
    assert partial_charge["outstanding_amount"] == "60.00"

    paid = client.post("/api/billing/payments", headers=auth(manager), json={
        "resident_id": resident.id, "charge_id": charge["id"], "amount": "60.00",
        "payment_method": "Bank Transfer",
    })
    assert paid.status_code == 201
    assert client.get(f"/api/billing/charges/{charge['id']}", headers=auth(manager)).json()["status"] == "Paid"


def test_manager_billing_access_is_limited_to_explicit_building_assignments(
    client: TestClient, database_session: Session
):
    admin = create_user(database_session, UserRole.ADMIN, "Scope Admin")
    manager = create_user(database_session, UserRole.ACCOMMODATION_MANAGER, "Scoped Manager")
    resident = create_resident(database_session, "Scoped Resident")
    building, allocation = create_allocation(database_session, resident)
    other_resident = create_resident(database_session, "Unassigned Resident")
    other_building, other_allocation = create_allocation(database_session, other_resident)

    assert client.get("/api/billing/buildings", headers=auth(manager)).json() == []
    assert client.get("/api/billing/summary", headers=auth(manager)).json()["total_billed"] == "0.00"
    denied = client.post("/api/billing/charges", headers=auth(manager), json={
        "resident_id": resident.id, "allocation_id": allocation.id, "charge_type": "Water",
        "amount": "10.00", "billing_month": 12, "billing_year": 2099,
    })
    assert denied.status_code == 404

    assignment = assign_building(client, admin, manager, building.id)
    assert assignment.status_code == 201
    assert client.get("/api/billing/buildings", headers=auth(manager)).json() == [
        {"id": building.id, "name": building.name}
    ]
    assert client.get("/api/billing/eligible-residents", headers=auth(manager)).json()["total"] == 1
    own_charge = client.post("/api/billing/charges", headers=auth(manager), json={
        "resident_id": resident.id, "allocation_id": allocation.id, "charge_type": "Water",
        "amount": "25.00", "billing_month": 12, "billing_year": 2099,
    })
    assert own_charge.status_code == 201
    other_charge = client.post("/api/billing/charges", headers=auth(admin), json={
        "resident_id": other_resident.id, "allocation_id": other_allocation.id, "charge_type": "Water",
        "amount": "35.00", "billing_month": 12, "billing_year": 2099,
    })
    assert other_charge.status_code == 201
    own_payment = client.post("/api/billing/payments", headers=auth(admin), json={
        "resident_id": resident.id, "charge_id": own_charge.json()["id"], "amount": "5.00",
        "payment_method": "Cash",
    })
    other_payment = client.post("/api/billing/payments", headers=auth(admin), json={
        "resident_id": other_resident.id, "charge_id": other_charge.json()["id"], "amount": "5.00",
        "payment_method": "Cash",
    })
    assert own_payment.status_code == other_payment.status_code == 201
    manager_charges = client.get("/api/billing/charges", headers=auth(manager)).json()
    assert [item["id"] for item in manager_charges["items"]] == [own_charge.json()["id"]]
    manager_payments = client.get("/api/billing/payments", headers=auth(manager)).json()
    assert [item["id"] for item in manager_payments["items"]] == [own_payment.json()["id"]]
    assert client.get(
        f"/api/billing/payments/{other_payment.json()['id']}", headers=auth(manager)
    ).status_code == 404
    assert client.get(f"/api/billing/residents/{other_resident.id}/statement", headers=auth(manager)).status_code == 404
    assert client.get(f"/api/billing/residents/{other_resident.id}/charges", headers=auth(manager)).status_code == 404
    assert client.get(
        f"/api/billing/summary?building_id={other_building.id}", headers=auth(manager)
    ).status_code == 404
    assert client.delete(
        f"/api/billing/manager-assignments/{assignment.json()['id']}", headers=auth(manager)
    ).status_code == 403
    assert client.get("/api/billing/manager-assignments", headers=auth(admin)).json()[0]["manager_id"] == manager.id

    duplicate = assign_building(client, admin, manager, building.id)
    assert duplicate.status_code == 409


def test_my_statement_and_resident_charge_route_are_private(client: TestClient, database_session: Session):
    manager = create_user(database_session, UserRole.ACCOMMODATION_MANAGER, "Billing Manager")
    resident = create_resident(database_session, "Resident Own")
    other = create_resident(database_session, "Resident Other")
    _, allocation = create_allocation(database_session, resident)
    client.post("/api/billing/charges", headers=auth(manager), json={
        "resident_id": resident.id, "allocation_id": allocation.id, "charge_type": "Water",
        "amount": "35.00", "billing_month": 2, "billing_year": 2024,
    })

    own = client.get("/api/billing/my-statement", headers=auth(resident.user))
    assert own.status_code == 200
    assert own.json()["resident_id"] == resident.id
    assert client.get(f"/api/billing/residents/{other.id}/charges", headers=auth(resident.user)).status_code == 404
    assert client.get("/api/billing/my-statement", headers=auth(manager)).status_code == 403


def test_same_month_checkin_and_checkout_bill_both_dates(client: TestClient, database_session: Session):
    admin = create_user(database_session, UserRole.ADMIN, "Billing Admin")
    resident = create_resident(database_session, "Short Stay Resident")
    building, allocation = create_allocation(
        database_session,
        resident,
        start=date(2024, 1, 10),
        end=date(2024, 1, 20),
        status="Completed",
    )
    configure(client, admin, building.id, rent="3100.00")

    response = rent_charge(client, admin, resident, allocation)

    assert response.status_code == 201
    assert response.json()["amount"] == "1100.00"
    assert response.json()["rent_rate_snapshot"][0]["occupied_days"] == 11


def test_28_day_february_proration_and_overdue_partial_charge(client: TestClient, database_session: Session):
    admin = create_user(database_session, UserRole.ADMIN, "Billing Admin")
    resident = create_resident(database_session, "February Resident")
    building, allocation = create_allocation(database_session, resident, start=date(2023, 2, 15))
    configure(client, admin, building.id, rent="2800.00", effective_from="2023-02-01")
    rent = rent_charge(client, admin, resident, allocation, month=2, year=2023)
    assert rent.status_code == 201
    assert rent.json()["amount"] == "1400.00"
    assert rent.json()["rent_rate_snapshot"][0]["occupied_days"] == 14

    overdue = client.post("/api/billing/charges", headers=auth(admin), json={
        "resident_id": resident.id, "allocation_id": allocation.id, "charge_type": "Water",
        "amount": "90.00", "billing_month": 2, "billing_year": 2023, "due_date": "2023-02-28",
    })
    assert overdue.status_code == 201
    partial = client.post("/api/billing/payments", headers=auth(admin), json={
        "resident_id": resident.id, "charge_id": overdue.json()["id"], "amount": "20.00",
        "payment_method": "Cash",
    })
    assert partial.status_code == 201
    detail = client.get(
        f"/api/billing/charges/{overdue.json()['id']}", headers=auth(admin)
    ).json()
    assert detail["status"] == "Overdue"
    assert detail["outstanding_amount"] == "70.00"
    summary = client.get(
        "/api/billing/summary?billing_month=2&billing_year=2023",
        headers=auth(admin),
    ).json()
    assert summary["overdue_amount"] == "1470.00"


def test_deductions_reduce_outstanding_and_completed_payment_clears_remaining_balance(
    client: TestClient, database_session: Session
):
    admin = create_user(database_session, UserRole.ADMIN, "Billing Admin")
    resident = create_resident(database_session, "Credit Resident")
    _, allocation = create_allocation(database_session, resident)
    charge = client.post("/api/billing/charges", headers=auth(admin), json={
        "resident_id": resident.id, "allocation_id": allocation.id, "charge_type": "Other",
        "amount": "100.00", "billing_month": 12, "billing_year": 2099, "due_date": "2099-12-31",
    }).json()
    deduction = client.post("/api/billing/charges", headers=auth(admin), json={
        "resident_id": resident.id, "allocation_id": allocation.id, "charge_type": "Other",
        "entry_type": "Deduction", "amount": "20.00", "billing_month": 12, "billing_year": 2099,
    })
    assert deduction.status_code == 201
    charge_detail = client.get(f"/api/billing/charges/{charge['id']}", headers=auth(admin)).json()
    assert charge_detail["outstanding_amount"] == "80.00"

    payment = client.post("/api/billing/payments", headers=auth(admin), json={
        "resident_id": resident.id, "charge_id": charge["id"], "amount": "80.00",
        "payment_method": "Cash",
    })
    assert payment.status_code == 201
    statement = client.get(f"/api/billing/residents/{resident.id}/statement", headers=auth(admin)).json()
    assert statement["outstanding_balance"] == "0.00"
    assert statement["charges"]["items"][0]["status"] == "Paid"
