import os
import sys
from calendar import monthrange
from datetime import date
from decimal import Decimal
from getpass import getpass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.database.session import SessionLocal, get_engine
from app.models.allocation import Allocation
from app.models.billing import (
    BuildingBillingAssignment,
    Payment,
    PaymentAllocation,
    RentConfiguration,
    ResidentCharge,
)
from app.models.maintenance import MaintenanceRequest
from app.models.property import Bed, Building, Floor, Room
from app.models.resident import ResidentProfile
from app.models.resident_onboarding import ResidentOnboardingAssignment
from app.models.user import User, UserRole


IS_WINDOWS = os.name == "nt"


def read_password(label: str) -> str:
    env_name = f"DEMO_{label.upper().replace(' ', '_')}_PASSWORD"
    configured = os.getenv(env_name)
    if configured:
        return configured
    if IS_WINDOWS and sys.stdin is not sys.__stdin__:
        raise RuntimeError("Run demo setup interactively or set the DEMO_*_PASSWORD environment variables.")
    while True:
        password = getpass(f"{label} demo password (12-128 characters): ")
        confirmation = getpass("Confirm password: ")
        if password != confirmation:
            print("Passwords did not match. Try again.")
            continue
        if 12 <= len(password) <= 128:
            return password
        print("Password must contain 12-128 characters.")


def upsert_user(db: Session, *, full_name: str, email: str, mobile: str,
                role: UserRole, password: str) -> User:
    user = db.scalar(select(User).where(User.email == email.lower()))
    if user is None:
        user = User(
            full_name=full_name,
            email=email.lower(),
            mobile_number=mobile,
            role=role,
            hashed_password=hash_password(password),
            is_active=True,
        )
        db.add(user)
        db.flush()
    else:
        user.full_name = full_name
        user.mobile_number = mobile
        user.role = role
        user.is_active = True
        user.hashed_password = hash_password(password)
    return user


def upsert_profile(db: Session, user: User, *, employee_id: str, department: str,
                   designation: str, gender: str) -> ResidentProfile:
    profile = db.scalar(select(ResidentProfile).where(ResidentProfile.user_id == user.id))
    if profile is None:
        profile = ResidentProfile(
            user_id=user.id,
            employee_id=employee_id,
            phone_number=user.mobile_number or "",
            department=department,
            designation=designation,
            date_of_joining=date(2025, 1, 15),
            gender=gender,
            emergency_contact_name=f"{full_name(user)} Emergency Contact",
            emergency_contact_number="9000000000",
            address="Employee Accommodation, Chennai",
            status="Active",
        )
        db.add(profile)
        db.flush()
    else:
        profile.employee_id = employee_id
        profile.phone_number = user.mobile_number or profile.phone_number
        profile.department = department
        profile.designation = designation
        profile.gender = gender
        profile.status = "Active"
    return profile


def full_name(user: User) -> str:
    return user.full_name


def main() -> int:
    engine = get_engine()
    if engine.dialect.name != "postgresql":
        print("Demo setup requires PostgreSQL.")
        return 1

    try:
        admin_password = read_password("Admin")
        manager_password = read_password("Manager")
        resident_password = read_password("Resident")
    except (EOFError, KeyboardInterrupt, RuntimeError) as error:
        print(f"Demo setup cancelled: {error}")
        return 1

    with SessionLocal(bind=engine) as db:
        admin = upsert_user(
            db, full_name="Anish", email="anish@gmail.com", mobile="9067903478",
            role=UserRole.ADMIN, password=admin_password,
        )
        manager = upsert_user(
            db, full_name="Nandy", email="nandy@gmail.com", mobile="6389002356",
            role=UserRole.ACCOMMODATION_MANAGER, password=manager_password,
        )
        ravi = upsert_user(
            db, full_name="Ravi", email="ravi@gmail.com", mobile="789030089",
            role=UserRole.RESIDENT, password=resident_password,
        )

        employees = [
            ("Meera", "meera@gmail.com", "9812345001", "Female"),
            ("Arun", "arun@gmail.com", "9812345002", "Male"),
            ("Divya", "divya@gmail.com", "9812345003", "Female"),
            ("Kiran", "kiran@gmail.com", "9812345004", "Male"),
            ("Lakshmi", "lakshmi@gmail.com", "9812345005", "Female"),
        ]
        employee_users = [
            upsert_user(
                db, full_name=name, email=email, mobile=mobile,
                role=UserRole.RESIDENT, password=resident_password,
            )
            for name, email, mobile, _ in employees
        ]

        db.flush()
        ravi_profile = upsert_profile(
            db, ravi, employee_id="EMP-1001", department="Engineering",
            designation="Software Engineer", gender="Male",
        )
        other_profiles = []
        for index, (name, email, mobile, gender) in enumerate(employees, start=1002):
            profile = upsert_profile(
                db,
                employee_users[index - 1002],
                employee_id=f"EMP-{index}",
                department=("Operations" if index % 2 == 0 else "Engineering"),
                designation=("Executive" if index % 2 == 0 else "Analyst"),
                gender=gender,
            )
            other_profiles.append(profile)
        db.flush()

        building_specs = [
            ("GRD", "GRD House", "12 Gandhi Road, Chennai"),
            ("BLU", "Blue Orchard", "45 Blue Street, Chennai"),
            ("PKR", "Park Residency", "8 Park Avenue, Chennai"),
        ]
        buildings = []
        for code, name, address in building_specs:
            building = db.scalar(select(Building).where(Building.building_code == code))
            if building is None:
                building = Building(
                    name=name, building_code=code, address=address,
                    total_floors=10, status="Active",
                )
                db.add(building)
                db.flush()
            else:
                building.name = name
                building.address = address
                building.total_floors = 10
                building.status = "Active"
            buildings.append(building)

            for floor_number in range(1, 11):
                floor = db.scalar(
                    select(Floor).where(
                        Floor.building_id == building.id,
                        Floor.floor_number == floor_number,
                    )
                )
                if floor is None:
                    floor = Floor(
                        building_id=building.id,
                        floor_number=floor_number,
                        floor_name=f"Floor {floor_number}",
                    )
                    db.add(floor)
                    db.flush()

                for room_index, room_type in enumerate(("Single", "Double", "Shared"), start=1):
                    room_number = f"{floor_number}{room_index:02d}"
                    room = db.scalar(
                        select(Room).where(
                            Room.floor_id == floor.id,
                            Room.room_number == room_number,
                        )
                    )
                    capacity = 2 + ((floor_number + room_index) % 3)
                    amenities = ["Wi-Fi", "Fan"]
                    if room_type != "Shared":
                        amenities.append("Air conditioning")
                    if room is None:
                        room = Room(
                            floor_id=floor.id,
                            room_number=room_number,
                            room_type=room_type,
                            capacity=capacity,
                            amenities=amenities,
                            gender_policy="Mixed",
                            status="Available",
                        )
                        db.add(room)
                        db.flush()
                    else:
                        room.room_type = room_type
                        room.capacity = capacity
                        room.amenities = amenities
                        room.gender_policy = "Mixed"

                    existing_beds = list(db.scalars(select(Bed).where(Bed.room_id == room.id)).all())
                    if len(existing_beds) > capacity:
                        for extra in existing_beds[capacity:]:
                            if db.scalar(select(Allocation.id).where(Allocation.bed_id == extra.id).limit(1)) is None:
                                db.delete(extra)
                        db.flush()
                    for bed_index in range(1, capacity + 1):
                        bed_number = f"{room_number}-{bed_index}"
                        bed = db.scalar(
                            select(Bed).where(Bed.room_id == room.id, Bed.bed_number == bed_number)
                        )
                        if bed is None:
                            bed = Bed(room_id=room.id, bed_number=bed_number, status="Available")
                            db.add(bed)
                            db.flush()
                        if bed.status not in {"Occupied", "Unavailable"}:
                            bed.status = "Available"
                        if (
                            bed_index == capacity
                            and (floor_number + room_index) % 7 == 0
                            and db.scalar(select(Allocation.id).where(Allocation.bed_id == bed.id).limit(1)) is None
                        ):
                            bed.status = "Unavailable"

        db.flush()
        grd = buildings[0]
        assignment = db.scalar(
            select(BuildingBillingAssignment).where(
                BuildingBillingAssignment.manager_id == manager.id,
                BuildingBillingAssignment.building_id == grd.id,
            )
        )
        if assignment is None:
            db.add(BuildingBillingAssignment(
                manager_id=manager.id,
                building_id=grd.id,
                assigned_by=admin.id,
            ))

        onboarding = db.scalar(
            select(ResidentOnboardingAssignment).where(
                ResidentOnboardingAssignment.user_id == ravi.id
            )
        )
        if onboarding is None:
            db.add(ResidentOnboardingAssignment(
                user_id=ravi.id,
                building_id=grd.id,
                assigned_by=admin.id,
            ))
        else:
            onboarding.building_id = grd.id
            onboarding.assigned_by = admin.id

        for building in buildings:
            for room_type, rent in (("Single", "2600"), ("Double", "3200"), ("Shared", "2200")):
                config = db.scalar(
                    select(RentConfiguration).where(
                        RentConfiguration.building_id == building.id,
                        RentConfiguration.room_type == room_type,
                        RentConfiguration.effective_from == date(2025, 1, 1),
                    )
                )
                if config is None:
                    db.add(RentConfiguration(
                        building_id=building.id,
                        room_type=room_type,
                        monthly_rent=Decimal(rent),
                        effective_from=date(2025, 1, 1),
                        effective_until=None,
                        is_active=True,
                        created_by=admin.id,
                    ))

        db.flush()
        first_floor = db.scalar(select(Floor).where(
            Floor.building_id == grd.id,
            Floor.floor_number == 1,
        ))
        first_room = db.scalar(select(Room).where(
            Room.floor_id == first_floor.id,
            Room.room_number == "101",
        ))
        ravi_bed = db.scalar(select(Bed).where(Bed.room_id == first_room.id).order_by(Bed.id).limit(1))
        ravi_bed.status = "Occupied"
        ravi_bed_occupied = db.scalar(
            select(Allocation).where(
                Allocation.resident_id == ravi_profile.id,
                Allocation.status == "Active",
            )
        )
        if ravi_bed_occupied is None:
            ravi_bed_occupied = Allocation(
                resident_id=ravi_profile.id,
                bed_id=ravi_bed.id,
                check_in_date=date(2025, 2, 1),
                expected_check_out_date=date(2027, 1, 31),
                status="Active",
                allocation_notes="Demo allocation for Ravi",
                allocated_by=admin.id,
            )
            db.add(ravi_bed_occupied)
        else:
            ravi_bed_occupied.bed_id = ravi_bed.id
            ravi_bed_occupied.expected_check_out_date = date(2027, 1, 31)

        all_profiles = [ravi_profile, *other_profiles]
        bed_offset = 1
        for profile in all_profiles[1:]:
            bed = db.scalars(
                select(Bed)
                .join(Room, Room.id == Bed.room_id)
                .join(Floor, Floor.id == Room.floor_id)
                .where(
                    Floor.building_id.in_([building.id for building in buildings]),
                    Bed.status == "Available",
                )
                .order_by(Bed.id)
                .offset(bed_offset)
                .limit(1)
            ).first()
            if bed is None:
                break
            active = db.scalar(select(Allocation).where(
                Allocation.resident_id == profile.id,
                Allocation.status == "Active",
            ))
            if active is None:
                bed.status = "Occupied"
                db.add(Allocation(
                    resident_id=profile.id,
                    bed_id=bed.id,
                    check_in_date=date(2025, 3, 1),
                    expected_check_out_date=date(2027, 2, 28),
                    status="Active",
                    allocation_notes="Demo resident allocation",
                    allocated_by=admin.id,
                ))
            bed_offset += 3

        db.flush()
        maintenance = db.scalar(select(MaintenanceRequest).where(
            MaintenanceRequest.title == "Fan making noise",
            MaintenanceRequest.reported_by == ravi_profile.id,
        ))
        if maintenance is None:
            db.add(MaintenanceRequest(
                title="Fan making noise",
                description="The ceiling fan is noisy and needs inspection.",
                category="Electrical",
                priority="Medium",
                status="Open",
                reported_by=ravi_profile.id,
                building_id=grd.id,
                room_id=first_room.id,
                bed_id=ravi_bed.id,
            ))

        today = date.today()
        month = today.month
        year = today.year
        due_day = monthrange(year, month)[1]
        due_date = date(year, month, due_day)
        charge = db.scalar(select(ResidentCharge).where(
            ResidentCharge.allocation_id == (ravi_bed_occupied.id),
            ResidentCharge.charge_type == "Rent",
            ResidentCharge.entry_type == "Charge",
            ResidentCharge.billing_month == month,
            ResidentCharge.billing_year == year,
        ))
        if charge is None:
            charge = ResidentCharge(
                resident_id=ravi_profile.id,
                allocation_id=ravi_bed_occupied.id,
                charge_type="Rent",
                entry_type="Charge",
                description=f"Monthly rent for {month:02d}/{year}",
                amount=Decimal("2600.00"),
                billing_month=month,
                billing_year=year,
                due_date=due_date,
                status="Partially Paid",
                created_by=admin.id,
            )
            db.add(charge)
            db.flush()
            payment = db.scalar(select(Payment).where(Payment.reference_number == f"DEMO-RAVI-{year}-{month:02d}"))
            if payment is None:
                payment = Payment(
                    resident_id=ravi_profile.id,
                    amount=Decimal("1000.00"),
                    payment_date=today,
                    payment_method="UPI",
                    reference_number=f"DEMO-RAVI-{year}-{month:02d}",
                    notes="Demo partial payment",
                    status="Completed",
                    recorded_by=admin.id,
                )
                db.add(payment)
                db.flush()
                db.add(PaymentAllocation(
                    payment_id=payment.id,
                    charge_id=charge.id,
                    amount=Decimal("1000.00"),
                ))

        db.commit()

    print("Demo data setup completed.")
    print("Accounts: anish@gmail.com, nandy@gmail.com, ravi@gmail.com")
    print("Buildings: GRD, BLU, PKR")
    print("The setup is repeat-safe.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
