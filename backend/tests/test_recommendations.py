from datetime import date, timedelta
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
    ResidentProfile,
    Room,
    User,
    UserRole,
)


def create_user(db: Session, role: UserRole, name: str) -> User:
    user = User(
        full_name=name,
        email=f"{name.lower().replace(' ','.')}@recommend.test",
        hashed_password="hidden",
        role=role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def create_resident(db: Session, name: str, gender: str = "Female") -> ResidentProfile:
    user = create_user(db, UserRole.RESIDENT, name)
    profile = ResidentProfile(
        user_id=user.id,
        employee_id=f"REC-{user.id}",
        phone_number="9876543210",
        department="Operations",
        designation="Engineer",
        date_of_joining=date(2020, 1, 1),
        gender=gender,
        emergency_contact_name="Contact",
        emergency_contact_number="9876543211",
        address="Campus",
        status="Active",
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)
    return profile


def create_location(
    db: Session,
    name: str,
    *,
    room_type: str = "Single",
    gender_policy: str = "Mixed",
    room_status: str = "Available",
    building_status: str = "Active",
    amenities: list[str] | None = None,
    capacity: int = 2,
    bed_count: int = 2,
):
    building = Building(
        name=name,
        building_code=f"REC-{db.query(Building).count() + 1}",
        address="Campus",
        total_floors=1,
        status=building_status,
    )
    db.add(building)
    db.flush()
    floor = Floor(building_id=building.id, floor_number=1, floor_name="First")
    db.add(floor)
    db.flush()
    room = Room(
        floor_id=floor.id,
        room_number=f"R-{db.query(Room).count() + 1}",
        room_type=room_type,
        capacity=capacity,
        amenities=amenities or [],
        gender_policy=gender_policy,
        status=room_status,
    )
    db.add(room)
    db.flush()
    beds = [
        Bed(room_id=room.id, bed_number=f"Bed {index + 1}", status="Available")
        for index in range(bed_count)
    ]
    db.add_all(beds)
    db.commit()
    for item in beds:
        db.refresh(item)
    return building, floor, room, beds


def headers(user: User):
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


def request_recommendations(client: TestClient, actor: User, resident_id: int, **preferences):
    return client.post(
        "/api/recommendations/beds",
        headers=headers(actor),
        json={"resident_id": resident_id, **preferences},
    )


def test_available_bed_recommendation_includes_transparent_weighted_score(
    client: TestClient, database_session: Session
):
    admin = create_user(database_session, UserRole.ADMIN, "Admin")
    resident = create_resident(database_session, "Resident")
    building, floor, room, beds = create_location(
        database_session, "North House", amenities=["WiFi", "Desk"]
    )
    database_session.add(
        RentConfiguration(
            building_id=building.id,
            room_type=room.room_type,
            monthly_rent=Decimal("1000.00"),
            effective_from=date(2020, 1, 1),
            created_by=admin.id,
        )
    )
    database_session.commit()

    response = request_recommendations(
        client,
        admin,
        resident.id,
        preferred_building_id=building.id,
        preferred_room_type="Single",
        monthly_budget="1200.00",
        preferred_amenities=["WiFi"],
        check_in_date=date.today().isoformat(),
    )

    assert response.status_code == 200
    result = response.json()
    assert result["resident_id"] == resident.id
    assert [item["bed_id"] for item in result["recommendations"]] == [beds[0].id, beds[1].id]
    recommendation = result["recommendations"][0]
    assert recommendation["building_name"] == building.name
    assert recommendation["floor_name"] == floor.floor_name
    assert recommendation["room_number"] == room.room_number
    assert recommendation["monthly_rent"] == "1000.00"
    assert recommendation["score"] == 100
    assert recommendation["preference_mismatches"] == []
    assert {item["criterion"] for item in recommendation["score_breakdown"]} == {
        "building",
        "room_type",
        "budget",
        "occupancy",
        "amenities",
    }


def test_occupied_maintenance_inactive_and_over_capacity_beds_are_excluded(
    client: TestClient, database_session: Session
):
    admin = create_user(database_session, UserRole.ADMIN, "Admin")
    resident = create_resident(database_session, "Resident")
    building, _, room, beds = create_location(database_session, "Available House")
    beds[0].status = "Occupied"
    building2, _, room2, beds2 = create_location(database_session, "Repair House")
    database_session.add(
        MaintenanceRequest(
            title="Bed repair",
            description="Repair required",
            category="Furniture",
            reported_by=resident.id,
            building_id=building2.id,
            room_id=room2.id,
            bed_id=beds2[0].id,
        )
    )
    _, _, _, inactive_beds = create_location(
        database_session, "Inactive House", building_status="Inactive"
    )
    _, _, _, maintenance_beds = create_location(
        database_session, "Maintenance Room", room_status="Under Maintenance"
    )
    _, _, _, over_capacity_beds = create_location(
        database_session, "Over Capacity", capacity=2, bed_count=3
    )
    database_session.commit()

    response = request_recommendations(client, admin, resident.id)

    assert response.status_code == 200
    ids = {item["bed_id"] for item in response.json()["recommendations"]}
    assert beds[1].id in ids
    for excluded in (beds[0], beds2[0], *inactive_beds, *maintenance_beds, *over_capacity_beds):
        assert excluded.id not in ids


def test_gender_policy_and_budget_mismatches_reduce_scores(
    client: TestClient, database_session: Session
):
    admin = create_user(database_session, UserRole.ADMIN, "Admin")
    resident = create_resident(database_session, "Resident", gender="Female")
    female_building, _, _, female_beds = create_location(
        database_session, "Female House", gender_policy="Female"
    )
    male_building, _, _, male_beds = create_location(
        database_session, "Male House", gender_policy="Male"
    )
    database_session.add_all(
        [
            RentConfiguration(
                building_id=female_building.id,
                room_type="Single",
                monthly_rent=Decimal("1500.00"),
                effective_from=date(2020, 1, 1),
                created_by=admin.id,
            ),
            RentConfiguration(
                building_id=male_building.id,
                room_type="Single",
                monthly_rent=Decimal("100.00"),
                effective_from=date(2020, 1, 1),
                created_by=admin.id,
            ),
        ]
    )
    database_session.commit()

    response = request_recommendations(
        client,
        admin,
        resident.id,
        preferred_building_id=male_building.id,
        monthly_budget="1000.00",
    )

    assert response.status_code == 200
    recommendations = response.json()["recommendations"]
    ids = {item["bed_id"] for item in recommendations}
    assert ids.isdisjoint({bed.id for bed in male_beds})
    assert {bed.id for bed in female_beds}.issubset(ids)
    mismatched = recommendations[0]
    assert mismatched["monthly_rent"] == "1500.00"
    assert mismatched["score"] < 100
    assert any("preferred building" in item.lower() for item in mismatched["preference_mismatches"])
    assert any("budget" in item.lower() for item in mismatched["preference_mismatches"])


def test_active_maintenance_request_at_building_scope_excludes_beds(
    client: TestClient, database_session: Session
):
    admin = create_user(database_session, UserRole.ADMIN, "Admin")
    resident = create_resident(database_session, "Resident")
    building, _, _, beds = create_location(database_session, "Building Work")
    database_session.add(
        MaintenanceRequest(
            title="Building electrical work",
            description="Electrical work pending",
            category="Electrical",
            reported_by=resident.id,
            building_id=building.id,
        )
    )
    database_session.commit()

    response = request_recommendations(client, admin, resident.id)

    assert response.status_code == 200
    assert not {item["bed_id"] for item in response.json()["recommendations"]}.intersection(
        bed.id for bed in beds
    )


def test_check_in_date_prevents_overlap_and_resident_active_allocation_blocks_new_recommendations(
    client: TestClient, database_session: Session
):
    admin = create_user(database_session, UserRole.ADMIN, "Admin")
    resident = create_resident(database_session, "Resident")
    previous_resident = create_resident(database_session, "Previous Resident")
    _, _, _, beds = create_location(database_session, "Date-sensitive House")
    today = date.today()
    beds[0].status = "Available"
    database_session.add(
        Allocation(
            resident_id=previous_resident.id,
            bed_id=beds[0].id,
            check_in_date=today - timedelta(days=1),
            expected_check_out_date=today,
            actual_check_out_date=today,
            status="Completed",
            allocated_by=admin.id,
        )
    )
    database_session.commit()

    response = request_recommendations(
        client, admin, resident.id, check_in_date=today.isoformat()
    )
    assert response.status_code == 200
    assert beds[0].id not in {
        item["bed_id"] for item in response.json()["recommendations"]
    }

    beds[1].status = "Occupied"
    database_session.add(
        Allocation(
            resident_id=resident.id,
            bed_id=beds[1].id,
            check_in_date=today,
            expected_check_out_date=today + timedelta(days=365),
            status="Active",
            allocated_by=admin.id,
        )
    )
    database_session.commit()
    blocked = request_recommendations(client, admin, resident.id)
    assert blocked.status_code == 200
    assert blocked.json()["recommendations"] == []
    assert "active allocation" in blocked.json()["message"].lower()


def test_resident_can_only_request_their_own_recommendations(
    client: TestClient, database_session: Session
):
    resident = create_resident(database_session, "Resident One")
    other = create_resident(database_session, "Resident Two")
    create_location(database_session, "Resident House")

    assert request_recommendations(client, resident.user, resident.id).status_code == 200
    assert request_recommendations(client, resident.user, other.id).status_code == 404
    assert client.get(
        f"/api/recommendations/beds/{other.id}", headers=headers(resident.user)
    ).status_code == 404
    assert client.get(
        f"/api/recommendations/beds/{resident.id}", headers=headers(resident.user)
    ).status_code == 200
    assert client.get(
        "/api/recommendations/residents", headers=headers(resident.user)
    ).status_code == 403


def test_manager_is_limited_to_assigned_buildings_and_residents(
    client: TestClient, database_session: Session
):
    admin = create_user(database_session, UserRole.ADMIN, "Admin")
    manager = create_user(database_session, UserRole.ACCOMMODATION_MANAGER, "Manager")
    resident = create_resident(database_session, "Assigned Resident")
    other_resident = create_resident(database_session, "Unassigned Resident")
    new_resident = create_resident(database_session, "New Resident")
    assigned_building, _, assigned_room, assigned_beds = create_location(
        database_session, "Assigned House"
    )
    other_building, _, _, other_beds = create_location(database_session, "Other House")
    database_session.add_all(
        [
            Allocation(
                resident_id=resident.id,
                bed_id=assigned_beds[0].id,
                check_in_date=date(2025, 1, 1),
                expected_check_out_date=date(2027, 1, 1),
                status="Completed",
                actual_check_out_date=date(2025, 12, 31),
                allocated_by=admin.id,
            ),
            Allocation(
                resident_id=other_resident.id,
                bed_id=other_beds[0].id,
                check_in_date=date(2025, 1, 1),
                expected_check_out_date=date(2027, 1, 1),
                status="Completed",
                actual_check_out_date=date(2025, 12, 31),
                allocated_by=admin.id,
            ),
            BuildingBillingAssignment(
                manager_id=manager.id,
                building_id=assigned_building.id,
                assigned_by=admin.id,
            ),
        ]
    )
    database_session.commit()

    response = request_recommendations(client, manager, resident.id)

    assert response.status_code == 200
    recommendations = response.json()["recommendations"]
    assert recommendations
    assert {item["building_id"] for item in recommendations} == {assigned_building.id}
    assert request_recommendations(client, manager, other_resident.id).status_code == 404
    assert request_recommendations(
        client, manager, resident.id, preferred_building_id=other_building.id
    ).status_code == 404
    resident_options = client.get(
        f"/api/recommendations/residents?building_id={assigned_building.id}",
        headers=headers(manager),
    )
    assert resident_options.status_code == 200
    assert new_resident.id in {item["id"] for item in resident_options.json()}
    new_resident_recommendations = request_recommendations(
        client,
        manager,
        new_resident.id,
        preferred_building_id=assigned_building.id,
    )
    assert new_resident_recommendations.status_code == 200
    assert {item["building_id"] for item in new_resident_recommendations.json()["recommendations"]} == {
        assigned_building.id
    }
    assert assigned_room.room_type == recommendations[0]["room_type"]


def test_admin_can_request_recommendations_for_any_resident_and_bad_inputs_are_rejected(
    client: TestClient, database_session: Session
):
    admin = create_user(database_session, UserRole.ADMIN, "Admin")
    resident = create_resident(database_session, "Resident")
    create_location(database_session, "Admin House")

    assert request_recommendations(client, admin, resident.id).status_code == 200
    assert request_recommendations(client, admin, 99999).status_code == 404
    assert client.post(
        "/api/recommendations/beds",
        headers=headers(admin),
        json={"resident_id": resident.id, "monthly_budget": "0"},
    ).status_code == 422
    assert client.post(
        "/api/recommendations/beds",
        headers=headers(admin),
        json={"resident_id": resident.id, "preferred_room_type": "Penthouse"},
    ).status_code == 422
