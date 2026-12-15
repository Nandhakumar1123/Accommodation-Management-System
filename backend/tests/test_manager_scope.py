from datetime import date

from app.core.security import create_access_token
from app.models import (
    Allocation, Bed, Building, BuildingBillingAssignment, Floor, MaintenanceRequest,
    ResidentProfile, Room, User, UserRole,
)


def headers(user):
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


def test_manager_reads_and_writes_are_limited_to_assigned_buildings(client, database_session):
    manager = User(full_name="Scope Manager", email="scope-manager@test", hashed_password="hash", role=UserRole.ACCOMMODATION_MANAGER)
    resident_user = User(full_name="Scope Resident", email="scope-resident@test", hashed_password="hash", role=UserRole.RESIDENT)
    database_session.add_all([manager, resident_user]); database_session.flush()
    resident = ResidentProfile(user_id=resident_user.id, employee_id="S-1", phone_number="1234567890", department="Ops", designation="Resident", date_of_joining=date(2020, 1, 1), gender="Mixed", emergency_contact_name="Contact", emergency_contact_number="1234567891", address="Campus")
    first = Building(name="Assigned Building", building_code="S-1", address="A", total_floors=1)
    second = Building(name="Unassigned Building", building_code="S-2", address="B", total_floors=1)
    database_session.add_all([resident, first, second]); database_session.flush()
    floors = [Floor(building_id=b.id, floor_number=0, floor_name="Ground") for b in (first, second)]
    database_session.add_all(floors); database_session.flush()
    rooms = [Room(floor_id=f.id, room_number="101", room_type="Shared", capacity=2, amenities=[], gender_policy="Mixed", status="Available") for f in floors]
    database_session.add_all(rooms); database_session.flush()
    beds = [Bed(room_id=r.id, bed_number="A", status="Available") for r in rooms]
    database_session.add_all(beds)
    database_session.flush()
    database_session.add(BuildingBillingAssignment(manager_id=manager.id, building_id=first.id, assigned_by=manager.id))
    for bed in beds:
        database_session.add(Allocation(resident_id=resident.id, bed_id=bed.id, check_in_date=date(2024, 1, 1), expected_check_out_date=date(2024, 12, 31), actual_check_out_date=date(2024, 12, 31), status="Completed", allocated_by=manager.id))
    for building in (first, second):
        database_session.add(MaintenanceRequest(title="Repair", description="Issue", category="Plumbing", priority="Low", status="Open", reported_by=resident.id, building_id=building.id))
    database_session.commit()

    h = headers(manager)
    assert [x["id"] for x in client.get("/api/properties/buildings", headers=h).json()] == [first.id]
    assert client.get(f"/api/properties/buildings/{second.id}", headers=h).status_code == 404
    assert client.patch(f"/api/properties/buildings/{second.id}", headers=h, json={"name": "Changed"}).status_code == 404
    available = client.get("/api/allocations/available-beds", headers=h).json()
    assert [x["building_id"] for x in available] == [first.id]
    assert client.post("/api/allocations", headers=h, json={"resident_id": resident.id, "bed_id": beds[1].id, "check_in_date": "2026-01-01", "expected_check_out_date": "2027-01-01"}).status_code == 404
    residents = client.get("/api/residents", headers=h).json()
    assert residents["total"] == 1
    maintenance = client.get("/api/maintenance", headers=h).json()
    assert maintenance["total"] == 1
    assert maintenance["items"][0]["building_id"] == first.id
    occupancy = client.get("/api/occupancy/summary", headers=h).json()
    assert [x["building_id"] for x in occupancy["properties"]] == [first.id]
