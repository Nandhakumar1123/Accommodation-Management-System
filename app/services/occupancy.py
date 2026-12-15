from calendar import monthrange
from datetime import date
from statistics import mean

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.allocation import Allocation
from app.models.property import Bed, Building, Floor, Room

FORECAST_METHOD = (
    "Simple moving average of up to the three most recent actual monthly "
    "occupancy percentages. The same average is carried forward for each "
    "forecast month."
)
_SERVICEABLE_ROOM_STATUSES = {"available", "occupied", "reserved"}


def _month_starts(start: date, end: date):
    current = date(start.year, start.month, 1)
    last = date(end.year, end.month, 1)
    while current <= last:
        yield current
        if current.month == 12:
            current = date(current.year + 1, 1, 1)
        else:
            current = date(current.year, current.month + 1, 1)


def _next_month(month: date) -> date:
    if month.month == 12:
        return date(month.year + 1, 1, 1)
    return date(month.year, month.month + 1, 1)


def _created_by(bed, snapshot_date: date) -> bool:
    created_at = bed["created_at"]
    return created_at is None or created_at.date() <= snapshot_date


def _allocation_occupied_on(
    allocation: Allocation,
    snapshot_date: date,
    *,
    current: bool,
) -> bool:
    if allocation.check_in_date > snapshot_date:
        return False
    if allocation.status == "Cancelled":
        return False
    if current and allocation.status != "Active":
        return False
    if allocation.status not in {"Active", "Completed"}:
        return False

    checkout_date = allocation.actual_check_out_date or allocation.expected_check_out_date
    return checkout_date >= snapshot_date


def _load_occupancy_data(db: Session, building_ids: list[int] | None = None):
    building_filter = Building.status == "Active"
    if building_ids is not None:
        building_filter = building_filter & Building.id.in_(building_ids)
    rows = db.execute(
        select(
            Building.id.label("building_id"),
            Building.name.label("building_name"),
            Bed.id.label("bed_id"),
            Bed.status.label("bed_status"),
            Bed.created_at.label("bed_created_at"),
            Room.id.label("room_id"),
            Room.status.label("room_status"),
            Room.capacity.label("room_capacity"),
        )
        .select_from(Building)
        .outerjoin(Floor, Floor.building_id == Building.id)
        .outerjoin(Room, Room.floor_id == Floor.id)
        .outerjoin(Bed, Bed.room_id == Room.id)
        .where(building_filter)
        .order_by(Building.name, Bed.id)
    ).all()

    buildings: dict[int, dict] = {}
    bed_buildings: dict[int, int] = {}
    room_bed_counts: dict[int, int] = {}
    for row in rows:
        building = buildings.setdefault(
            row.building_id,
            {"id": row.building_id, "name": row.building_name, "beds": []},
        )
        if row.bed_id is None:
            continue
        bed = {
            "id": row.bed_id,
            "status": row.bed_status,
            "created_at": row.bed_created_at,
            "room_id": row.room_id,
            "room_status": row.room_status,
            "room_capacity": row.room_capacity,
        }
        building["beds"].append(bed)
        bed_buildings[row.bed_id] = row.building_id
        room_bed_counts[row.room_id] = room_bed_counts.get(row.room_id, 0) + 1

    bed_ids = list(bed_buildings)
    allocations = (
        db.scalars(
            select(Allocation).where(
                Allocation.bed_id.in_(bed_ids),
                Allocation.status.in_(("Active", "Completed")),
            )
        ).all()
        if bed_ids
        else []
    )
    allocations_by_building: dict[int, list[Allocation]] = {
        building_id: [] for building_id in buildings
    }
    for allocation in allocations:
        building_id = bed_buildings.get(allocation.bed_id)
        if building_id is not None:
            allocations_by_building[building_id].append(allocation)
    return buildings, allocations_by_building, room_bed_counts


def _building_snapshot(
    building: dict,
    allocations: list[Allocation],
    room_bed_counts: dict[int, int],
    snapshot_date: date,
    *,
    current: bool,
) -> dict:
    existing_beds = [
        bed for bed in building["beds"] if _created_by(bed, snapshot_date)
    ]
    bed_ids = {bed["id"] for bed in existing_beds}
    occupied_ids = {
        allocation.bed_id
        for allocation in allocations
        if allocation.bed_id in bed_ids
        and _allocation_occupied_on(allocation, snapshot_date, current=current)
    }
    available_ids = {
        bed["id"]
        for bed in existing_beds
        if bed["id"] not in occupied_ids
        and bed["status"] == "Available"
        and (bed["room_status"] or "").casefold() in _SERVICEABLE_ROOM_STATUSES
        and room_bed_counts.get(bed["room_id"], 0) <= (bed["room_capacity"] or 0)
    }
    capacity = len(existing_beds)
    occupied = len(occupied_ids)
    available = len(available_ids)
    unavailable = max(capacity - occupied - available, 0)
    return {
        "building_id": building["id"],
        "building_name": building["name"],
        "total_bed_capacity": capacity,
        "occupied_beds": occupied,
        "available_beds": available,
        "unavailable_beds": unavailable,
        "occupancy_percentage": round(occupied * 100 / capacity, 2) if capacity else 0.0,
    }


def get_occupancy_summary(
    db: Session,
    *,
    as_of: date | None = None,
    building_ids: list[int] | None = None,
) -> dict:
    snapshot_date = as_of or date.today()
    buildings, allocations_by_building, room_bed_counts = _load_occupancy_data(
        db, building_ids
    )
    properties = [
        _building_snapshot(
            building,
            allocations_by_building[building_id],
            room_bed_counts,
            snapshot_date,
            current=True,
        )
        for building_id, building in buildings.items()
    ]
    capacity = sum(item["total_bed_capacity"] for item in properties)
    occupied = sum(item["occupied_beds"] for item in properties)
    available = sum(item["available_beds"] for item in properties)
    return {
        "as_of_date": snapshot_date,
        "total_bed_capacity": capacity,
        "currently_occupied_beds": occupied,
        "available_beds": available,
        "unavailable_beds": max(capacity - occupied - available, 0),
        "occupancy_percentage": round(occupied * 100 / capacity, 2) if capacity else 0.0,
        "properties": properties,
    }


def get_occupancy_forecast(
    db: Session,
    *,
    date_from: date,
    date_to: date,
    building_ids: list[int] | None = None,
) -> dict:
    if date_from > date_to:
        raise ValueError("date_from cannot be later than date_to")
    if date_to > date.today():
        raise ValueError("Historical date range cannot include future dates")

    buildings, allocations_by_building, room_bed_counts = _load_occupancy_data(
        db, building_ids
    )
    history_by_building: dict[int, list[dict]] = {
        building_id: [] for building_id in buildings
    }
    historical: list[dict] = []

    for month_start in _month_starts(date_from, date_to):
        month_end = date(month_start.year, month_start.month, monthrange(month_start.year, month_start.month)[1])
        snapshot_date = min(month_end, date_to)
        property_points = []
        for building_id, building in buildings.items():
            point = _building_snapshot(
                building,
                allocations_by_building[building_id],
                room_bed_counts,
                snapshot_date,
                current=False,
            )
            point["month"] = month_start.strftime("%Y-%m")
            point["snapshot_date"] = snapshot_date
            point["kind"] = "actual"
            history_by_building[building_id].append(point)
            property_points.append(point)

        capacity = sum(item["total_bed_capacity"] for item in property_points)
        occupied = sum(item["occupied_beds"] for item in property_points)
        historical.append(
            {
                "month": month_start.strftime("%Y-%m"),
                "snapshot_date": snapshot_date,
                "total_bed_capacity": capacity,
                "occupied_beds": occupied,
                "occupancy_percentage": round(occupied * 100 / capacity, 2) if capacity else 0.0,
                "kind": "actual",
            }
        )

    forecast_months = [
        _next_month(date(date_to.year, date_to.month, 1))
    ]
    for _ in range(2):
        forecast_months.append(_next_month(forecast_months[-1]))

    def forecast_series(points: list[dict], capacity: int) -> list[dict]:
        recent_values = [
            point["occupancy_percentage"]
            for point in points[-3:]
            if point["total_bed_capacity"] > 0
        ]
        predicted = round(mean(recent_values), 2) if recent_values and capacity else None
        return [
            {
                "month": month.strftime("%Y-%m"),
                "total_bed_capacity": capacity,
                "estimated_occupied_beds": (
                    round(capacity * predicted / 100, 2) if predicted is not None else None
                ),
                "occupancy_percentage": predicted,
                "kind": "predicted",
                "method": FORECAST_METHOD,
            }
            for month in forecast_months
        ]

    global_capacity = sum(
        _building_snapshot(
            building,
            allocations_by_building[building_id],
            room_bed_counts,
            date_to,
            current=False,
        )["total_bed_capacity"]
        for building_id, building in buildings.items()
    )
    forecast = forecast_series(historical, global_capacity)
    property_comparisons = []
    for building_id, building in buildings.items():
        current_metrics = _building_snapshot(
            building,
            allocations_by_building[building_id],
            room_bed_counts,
            date_to,
            current=True,
        )
        property_comparisons.append(
            {
                **current_metrics,
                "historical": history_by_building[building_id],
                "forecast": forecast_series(
                    history_by_building[building_id],
                    current_metrics["total_bed_capacity"],
                ),
            }
        )

    return {
        "history_start": date_from,
        "history_end": date_to,
        "forecast_method": FORECAST_METHOD,
        "historical": historical,
        "forecast": forecast,
        "property_comparisons": property_comparisons,
    }
