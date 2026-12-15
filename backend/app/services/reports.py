from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from io import BytesIO
import re
from zipfile import ZIP_DEFLATED, ZipFile
from xml.etree import ElementTree as ET

from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session

from app.models.allocation import Allocation
from app.models.billing import Payment, PaymentAllocation, ResidentCharge
from app.models.property import Bed, Building, Floor, Room
from app.models.resident import ResidentProfile
from app.models.user import User
from app.services import billing, maintenance, occupancy

ZERO = Decimal("0.00")
MAINTENANCE_STATUSES = ("Open", "Assigned", "In Progress", "Resolved", "Closed")


def _validate_building_scope(
    db: Session,
    building_id: int | None,
    allowed_building_ids: list[int] | None,
) -> None:
    if building_id is None:
        return
    if db.get(Building, building_id) is None:
        raise ValueError("Building not found")
    if allowed_building_ids is not None and building_id not in allowed_building_ids:
        raise ValueError("Building not found")


def _building_filter(
    building_id: int | None,
    allowed_building_ids: list[int] | None,
):
    if building_id is not None:
        return Floor.building_id == building_id
    if allowed_building_ids is not None:
        return Floor.building_id.in_(allowed_building_ids)
    return None


def occupancy_report(
    db: Session,
    *,
    start_date: date,
    end_date: date,
    building_id: int | None = None,
    allowed_building_ids: list[int] | None = None,
) -> dict:
    _validate_building_scope(db, building_id, allowed_building_ids)
    scope = [building_id] if building_id is not None else allowed_building_ids
    summary = occupancy.get_occupancy_summary(db, building_ids=scope)
    historical_data = occupancy.get_occupancy_forecast(
        db,
        date_from=start_date,
        date_to=end_date,
        building_ids=scope,
    )
    buildings = summary["properties"]
    by_month: dict[str, list[dict]] = defaultdict(list)
    for building in historical_data["property_comparisons"]:
        for point in building["historical"]:
            by_month[point["month"]].append(point)
    history = []
    for month in sorted(by_month):
        points = by_month[month]
        capacity = sum(point["total_bed_capacity"] for point in points)
        occupied = sum(point["occupied_beds"] for point in points)
        history.append(
            {
                "month": month,
                "total_bed_capacity": capacity,
                "occupied_beds": occupied,
                "occupancy_percentage": round(occupied * 100 / capacity, 2)
                if capacity
                else 0.0,
                "kind": "actual",
            }
        )
    return {
        "summary": {
            "as_of_date": summary["as_of_date"],
            "total_bed_capacity": summary["total_bed_capacity"],
            "occupied_beds": summary["currently_occupied_beds"],
            "available_beds": summary["available_beds"],
            "unavailable_beds": summary["unavailable_beds"],
            "occupancy_percentage": summary["occupancy_percentage"],
        },
        "historical": history,
        "buildings": buildings,
    }


def resident_report(
    db: Session,
    *,
    start_date: date,
    end_date: date,
    building_id: int | None = None,
    resident_status: str | None = None,
    allocation_status: str | None = None,
    allowed_building_ids: list[int] | None = None,
) -> dict:
    _validate_building_scope(db, building_id, allowed_building_ids)
    building_clause = _building_filter(building_id, allowed_building_ids)
    profile_query = select(ResidentProfile).join(User)
    if building_clause is not None:
        profile_query = profile_query.where(
            ResidentProfile.id.in_(
                select(Allocation.resident_id)
                .join(Bed, Allocation.bed_id == Bed.id)
                .join(Room, Bed.room_id == Room.id)
                .join(Floor, Room.floor_id == Floor.id)
                .where(building_clause)
            )
        )
    profile_query = profile_query.where(
        func.date(ResidentProfile.created_at) >= start_date,
        func.date(ResidentProfile.created_at) <= end_date,
    )
    if resident_status:
        profile_query = profile_query.where(ResidentProfile.status == resident_status)
    profiles = db.scalars(profile_query.order_by(ResidentProfile.employee_id, ResidentProfile.id)).all()
    resident_rows = [
        {
            "id": profile.id,
            "full_name": profile.user.full_name,
            "employee_id": profile.employee_id,
            "department": profile.department,
            "status": profile.status,
            "registered_at": profile.created_at,
        }
        for profile in profiles
    ]

    allocation_query = (
        select(Allocation, ResidentProfile, User, Building)
        .join(ResidentProfile, Allocation.resident_id == ResidentProfile.id)
        .join(User, ResidentProfile.user_id == User.id)
        .join(Bed, Allocation.bed_id == Bed.id)
        .join(Room, Bed.room_id == Room.id)
        .join(Floor, Room.floor_id == Floor.id)
        .join(Building, Floor.building_id == Building.id)
        .where(
            Allocation.check_in_date <= end_date,
            func.coalesce(
                Allocation.actual_check_out_date,
                Allocation.expected_check_out_date,
            )
            >= start_date,
        )
    )
    if building_id is not None:
        allocation_query = allocation_query.where(Building.id == building_id)
    elif allowed_building_ids is not None:
        allocation_query = allocation_query.where(Building.id.in_(allowed_building_ids))
    if resident_status:
        allocation_query = allocation_query.where(ResidentProfile.status == resident_status)
    if allocation_status:
        allocation_query = allocation_query.where(Allocation.status == allocation_status)
    allocation_rows = db.execute(
        allocation_query.order_by(Allocation.check_in_date.desc(), Allocation.id.desc())
    ).all()
    allocation_records = [
        {
            "allocation_id": allocation.id,
            "resident_id": profile.id,
            "resident_name": user.full_name,
            "employee_id": profile.employee_id,
            "building_id": building.id,
            "building_name": building.name,
            "check_in_date": allocation.check_in_date,
            "expected_check_out_date": allocation.expected_check_out_date,
            "actual_check_out_date": allocation.actual_check_out_date,
            "status": allocation.status,
        }
        for allocation, profile, user, building in allocation_rows
    ]
    active_count = sum(1 for profile in profiles if profile.status == "Active")
    return {
        "summary": {
            "registered_residents": len(profiles),
            "active_residents": active_count,
            "allocation_records": len(allocation_records),
        },
        "residents": resident_rows,
        "allocations": allocation_records,
    }


def _financial_revenue(
    db: Session,
    *,
    start_date: date,
    end_date: date,
    building_id: int | None,
    allowed_building_ids: list[int] | None,
) -> tuple[Decimal, list[dict], list[dict]]:
    revenue_query = (
        select(
            Building.id,
            Building.name,
            func.coalesce(
                func.sum(
                    case(
                        (
                            and_(
                                Payment.id.is_not(None),
                                ResidentCharge.entry_type == "Charge",
                            ),
                            PaymentAllocation.amount,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
        )
        .select_from(Building)
        .outerjoin(Floor, Floor.building_id == Building.id)
        .outerjoin(Room, Room.floor_id == Floor.id)
        .outerjoin(Bed, Bed.room_id == Room.id)
        .outerjoin(Allocation, Allocation.bed_id == Bed.id)
        .outerjoin(ResidentCharge, ResidentCharge.allocation_id == Allocation.id)
        .outerjoin(PaymentAllocation, PaymentAllocation.charge_id == ResidentCharge.id)
        .outerjoin(
            Payment,
            and_(
                Payment.id == PaymentAllocation.payment_id,
                Payment.status == "Completed",
                Payment.payment_date >= start_date,
                Payment.payment_date <= end_date,
            ),
        )
    )
    if building_id is not None:
        revenue_query = revenue_query.where(Building.id == building_id)
    elif allowed_building_ids is not None:
        revenue_query = revenue_query.where(Building.id.in_(allowed_building_ids))
    revenue_query = revenue_query.group_by(Building.id, Building.name).order_by(Building.name)
    rows = db.execute(revenue_query).all()
    property_revenue = [
        {"building_id": ident, "building_name": name, "revenue": Decimal(amount or ZERO)}
        for ident, name, amount in rows
    ]

    rent_query = (
        select(func.coalesce(func.sum(PaymentAllocation.amount), 0))
        .select_from(PaymentAllocation)
        .join(Payment, Payment.id == PaymentAllocation.payment_id)
        .join(ResidentCharge, ResidentCharge.id == PaymentAllocation.charge_id)
        .join(Allocation, Allocation.id == ResidentCharge.allocation_id)
        .join(Bed, Bed.id == Allocation.bed_id)
        .join(Room, Room.id == Bed.room_id)
        .join(Floor, Floor.id == Room.floor_id)
        .where(
            Payment.status == "Completed",
            Payment.payment_date >= start_date,
            Payment.payment_date <= end_date,
            ResidentCharge.charge_type == "Rent",
            ResidentCharge.entry_type == "Charge",
        )
    )
    if building_id is not None:
        rent_query = rent_query.where(Floor.building_id == building_id)
    elif allowed_building_ids is not None:
        rent_query = rent_query.where(Floor.building_id.in_(allowed_building_ids))
    rent_collected = Decimal(db.scalar(rent_query) or ZERO).quantize(Decimal("0.01"))
    monthly_query = (
        select(
            func.extract("year", Payment.payment_date),
            func.extract("month", Payment.payment_date),
            func.coalesce(func.sum(PaymentAllocation.amount), 0),
        )
        .select_from(PaymentAllocation)
        .join(Payment, Payment.id == PaymentAllocation.payment_id)
        .join(ResidentCharge, ResidentCharge.id == PaymentAllocation.charge_id)
        .join(Allocation, Allocation.id == ResidentCharge.allocation_id)
        .join(Bed, Bed.id == Allocation.bed_id)
        .join(Room, Room.id == Bed.room_id)
        .join(Floor, Floor.id == Room.floor_id)
        .where(
            Payment.status == "Completed",
            Payment.payment_date >= start_date,
            Payment.payment_date <= end_date,
            ResidentCharge.charge_type == "Rent",
            ResidentCharge.entry_type == "Charge",
        )
    )
    if building_id is not None:
        monthly_query = monthly_query.where(Floor.building_id == building_id)
    elif allowed_building_ids is not None:
        monthly_query = monthly_query.where(Floor.building_id.in_(allowed_building_ids))
    monthly_rows = db.execute(
        monthly_query.group_by(
            func.extract("year", Payment.payment_date),
            func.extract("month", Payment.payment_date),
        ).order_by(
            func.extract("year", Payment.payment_date),
            func.extract("month", Payment.payment_date),
        )
    ).all()
    monthly_rent_collections = [
        {
            "month": f"{int(year):04d}-{int(month):02d}",
            "amount": Decimal(amount or ZERO),
        }
        for year, month, amount in monthly_rows
    ]
    return rent_collected, property_revenue, monthly_rent_collections


def financial_report(
    db: Session,
    *,
    start_date: date,
    end_date: date,
    building_id: int | None = None,
    charge_status: str | None = None,
    payment_status: str | None = None,
    allowed_building_ids: list[int] | None = None,
) -> dict:
    _validate_building_scope(db, building_id, allowed_building_ids)
    charges = billing.list_charges(
        db,
        page=1,
        page_size=100000,
        building_id=building_id,
        allowed_building_ids=allowed_building_ids,
        due_date_from=start_date,
        due_date_to=end_date,
        status=charge_status,
    )["items"]
    payments = billing.list_payments(
        db,
        page=1,
        page_size=100000,
        building_id=building_id,
        allowed_building_ids=allowed_building_ids,
        payment_date_from=start_date,
        payment_date_to=end_date,
        status=payment_status,
    )["items"]
    outstanding = sum(
        (
            Decimal(item["outstanding_amount"])
            for item in charges
            if item["entry_type"] == "Charge"
        ),
        ZERO,
    ).quantize(Decimal("0.01"))
    overdue = sum(
        (
            Decimal(item["outstanding_amount"])
            for item in charges
            if item["status"] == "Overdue" and item["entry_type"] == "Charge"
        ),
        ZERO,
    ).quantize(Decimal("0.01"))
    rent_collected, property_revenue, monthly_rent_collections = _financial_revenue(
        db,
        start_date=start_date,
        end_date=end_date,
        building_id=building_id,
        allowed_building_ids=allowed_building_ids,
    )
    return {
        "summary": {
            "rent_collected": rent_collected,
            "outstanding_amount": outstanding,
            "overdue_amount": overdue,
            "charge_count": len(charges),
            "payment_count": len(payments),
        },
        "charges": charges,
        "payments": payments,
        "property_revenue": property_revenue,
        "monthly_rent_collections": monthly_rent_collections,
    }


def maintenance_report(
    db: Session,
    *,
    start_date: date,
    end_date: date,
    building_id: int | None = None,
    status: str | None = None,
    allowed_building_ids: list[int] | None = None,
) -> dict:
    _validate_building_scope(db, building_id, allowed_building_ids)
    requests = maintenance.list_requests(
        db,
        page=1,
        page_size=100000,
        date_from=start_date,
        date_to=end_date,
        building_id=building_id,
        allowed_building_ids=allowed_building_ids,
        status=status,
    )["items"]
    status_counts = Counter(item["status"] for item in requests)
    building_counts = Counter(
        (item["building_id"], item["building_name"]) for item in requests
    )
    category_counts = Counter(item["category"] for item in requests)
    month_counts = Counter(item["reported_at"].strftime("%Y-%m") for item in requests)
    return {
        "summary": {
            "total_requests": len(requests),
            "pending": status_counts["Open"] + status_counts["Assigned"],
            "in_progress": status_counts["In Progress"],
            "completed": status_counts["Resolved"] + status_counts["Closed"],
            "status_counts": {value: status_counts[value] for value in MAINTENANCE_STATUSES},
        },
        "requests": requests,
        "by_building": [
            {"building_id": key[0], "building_name": key[1], "request_count": count}
            for key, count in sorted(building_counts.items(), key=lambda entry: entry[0][1])
        ],
        "by_category": [
            {"category": category, "request_count": count}
            for category, count in sorted(category_counts.items())
        ],
        "monthly_trend": [
            {"month": month, "request_count": count}
            for month, count in sorted(month_counts.items())
        ],
    }


def _safe_cell(value) -> tuple[str, str]:
    if value is None:
        return "inlineStr", ""
    if isinstance(value, bool):
        return "b", "1" if value else "0"
    if isinstance(value, (int, float, Decimal)):
        return "n", str(value)
    text = value.isoformat() if hasattr(value, "isoformat") else str(value)
    text = re.sub(r"[\x00-\x08\x0B\x0C\x0E-\x1F]", "", text)[:32767]
    return "inlineStr", text


def _column_name(index: int) -> str:
    result = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        result = chr(65 + remainder) + result
    return result


def build_xlsx(sheets: list[tuple[str, list[str], list[list[object]]]]) -> bytes:
    namespace = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    office_rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    package_rel = "http://schemas.openxmlformats.org/package/2006/relationships"
    ET.register_namespace("", namespace)
    ET.register_namespace("r", office_rel)
    workbook = ET.Element(f"{{{namespace}}}workbook")
    sheet_nodes = ET.SubElement(workbook, f"{{{namespace}}}sheets")
    for index, (name, _, _) in enumerate(sheets, 1):
        ET.SubElement(
            sheet_nodes,
            f"{{{namespace}}}sheet",
            {"name": name[:31], "sheetId": str(index), f"{{{office_rel}}}id": f"rId{index}"},
        )

    content_types = ET.Element(
        "{http://schemas.openxmlformats.org/package/2006/content-types}Types"
    )
    ET.SubElement(
        content_types,
        "{http://schemas.openxmlformats.org/package/2006/content-types}Default",
        {"Extension": "rels", "ContentType": "application/vnd.openxmlformats-package.relationships+xml"},
    )
    ET.SubElement(
        content_types,
        "{http://schemas.openxmlformats.org/package/2006/content-types}Default",
        {"Extension": "xml", "ContentType": "application/xml"},
    )
    ET.SubElement(
        content_types,
        "{http://schemas.openxmlformats.org/package/2006/content-types}Override",
        {
            "PartName": "/xl/workbook.xml",
            "ContentType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml",
        },
    )
    for index in range(1, len(sheets) + 1):
        ET.SubElement(
            content_types,
            "{http://schemas.openxmlformats.org/package/2006/content-types}Override",
            {
                "PartName": f"/xl/worksheets/sheet{index}.xml",
                "ContentType": "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml",
            },
        )

    relationships = ET.Element(f"{{{package_rel}}}Relationships")
    for index in range(1, len(sheets) + 1):
        ET.SubElement(
            relationships,
            f"{{{package_rel}}}Relationship",
            {
                "Id": f"rId{index}",
                "Type": f"{office_rel}/worksheet",
                "Target": f"worksheets/sheet{index}.xml",
            },
        )
    ET.SubElement(
        relationships,
        f"{{{package_rel}}}Relationship",
        {
            "Id": f"rId{len(sheets) + 1}",
            "Type": f"{office_rel}/styles",
            "Target": "styles.xml",
        },
    )

    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        archive.writestr(
            "[Content_Types].xml",
            ET.tostring(content_types, encoding="utf-8", xml_declaration=True),
        )
        root_rels = ET.Element(f"{{{package_rel}}}Relationships")
        ET.SubElement(
            root_rels,
            f"{{{package_rel}}}Relationship",
            {
                "Id": "rId1",
                "Type": f"{office_rel}/officeDocument",
                "Target": "xl/workbook.xml",
            },
        )
        archive.writestr(
            "_rels/.rels",
            ET.tostring(root_rels, encoding="utf-8", xml_declaration=True),
        )
        archive.writestr(
            "xl/workbook.xml",
            ET.tostring(workbook, encoding="utf-8", xml_declaration=True),
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            ET.tostring(relationships, encoding="utf-8", xml_declaration=True),
        )
        styles = ET.Element(f"{{{namespace}}}styleSheet")
        fonts = ET.SubElement(styles, f"{{{namespace}}}fonts", {"count": "1"})
        font = ET.SubElement(fonts, f"{{{namespace}}}font")
        ET.SubElement(font, f"{{{namespace}}}sz", {"val": "11"})
        ET.SubElement(font, f"{{{namespace}}}color", {"theme": "1"})
        ET.SubElement(font, f"{{{namespace}}}name", {"val": "Calibri"})
        ET.SubElement(font, f"{{{namespace}}}family", {"val": "2"})
        fills = ET.SubElement(styles, f"{{{namespace}}}fills", {"count": "2"})
        ET.SubElement(
            ET.SubElement(fills, f"{{{namespace}}}fill"),
            f"{{{namespace}}}patternFill",
            {"patternType": "none"},
        )
        ET.SubElement(
            ET.SubElement(fills, f"{{{namespace}}}fill"),
            f"{{{namespace}}}patternFill",
            {"patternType": "gray125"},
        )
        borders = ET.SubElement(styles, f"{{{namespace}}}borders", {"count": "1"})
        border = ET.SubElement(borders, f"{{{namespace}}}border")
        for side in ("left", "right", "top", "bottom", "diagonal"):
            ET.SubElement(border, f"{{{namespace}}}{side}")
        style_formats = ET.SubElement(styles, f"{{{namespace}}}cellStyleXfs", {"count": "1"})
        ET.SubElement(
            style_formats,
            f"{{{namespace}}}xf",
            {"numFmtId": "0", "fontId": "0", "fillId": "0", "borderId": "0"},
        )
        cell_formats = ET.SubElement(styles, f"{{{namespace}}}cellXfs", {"count": "1"})
        ET.SubElement(
            cell_formats,
            f"{{{namespace}}}xf",
            {"numFmtId": "0", "fontId": "0", "fillId": "0", "borderId": "0", "xfId": "0"},
        )
        cell_styles = ET.SubElement(styles, f"{{{namespace}}}cellStyles", {"count": "1"})
        ET.SubElement(
            cell_styles,
            f"{{{namespace}}}cellStyle",
            {"name": "Normal", "xfId": "0", "builtinId": "0"},
        )
        archive.writestr(
            "xl/styles.xml",
            ET.tostring(styles, encoding="utf-8", xml_declaration=True),
        )
        for sheet_index, (_, headers, rows) in enumerate(sheets, 1):
            root = ET.Element(f"{{{namespace}}}worksheet")
            data = ET.SubElement(root, f"{{{namespace}}}sheetData")
            for row_index, values in enumerate([headers, *rows], 1):
                row = ET.SubElement(data, f"{{{namespace}}}row", {"r": str(row_index)})
                for column_index, value in enumerate(values, 1):
                    cell_type, cell_value = _safe_cell(value)
                    cell = ET.SubElement(
                        row,
                        f"{{{namespace}}}c",
                        {"r": f"{_column_name(column_index)}{row_index}", "t": cell_type},
                    )
                    if cell_type == "inlineStr":
                        inline = ET.SubElement(cell, f"{{{namespace}}}is")
                        text = ET.SubElement(inline, f"{{{namespace}}}t")
                        if cell_value != cell_value.strip():
                            text.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                        text.text = cell_value
                    else:
                        ET.SubElement(cell, f"{{{namespace}}}v").text = cell_value
            archive.writestr(
                f"xl/worksheets/sheet{sheet_index}.xml",
                ET.tostring(root, encoding="utf-8", xml_declaration=True),
            )
    return output.getvalue()


def report_sheets(report_type: str, report: dict) -> list[tuple[str, list[str], list[list[object]]]]:
    summary_rows = [
        [key.replace("_", " ").title(), value]
        for key, value in report["filters"].items()
    ] + [
        [key.replace("_", " ").title(), value]
        for key, value in report["summary"].items()
    ]
    if report_type == "occupancy":
        historical = report["historical"]
        buildings = report["buildings"]
        return [
            ("Summary", ["Metric", "Value"], summary_rows),
            ("Monthly occupancy", list(historical[0].keys()) if historical else ["month", "kind"], [
                [item.get(key) for key in historical[0].keys()] for item in historical
            ] if historical else []),
            ("Buildings", list(buildings[0].keys()) if buildings else ["building_id", "building_name"], [
                [item.get(key) for key in buildings[0].keys()] for item in buildings
            ] if buildings else []),
        ]
    if report_type == "residents":
        residents = report["residents"]
        allocations = report["allocations"]
        return [
            ("Summary", ["Metric", "Value"], summary_rows),
            ("Residents", ["id", "full_name", "employee_id", "department", "status", "registered_at"], [
                [item.get(key) for key in ("id", "full_name", "employee_id", "department", "status", "registered_at")]
                for item in residents
            ]),
            ("Allocations", list(allocations[0].keys()) if allocations else ["allocation_id", "resident_name"], [
                [item.get(key) for key in allocations[0].keys()] for item in allocations
            ] if allocations else []),
        ]
    if report_type == "financial":
        charges, payments, revenue = report["charges"], report["payments"], report["property_revenue"]
        monthly_rent = report["monthly_rent_collections"]
        return [
            ("Summary", ["Metric", "Value"], summary_rows),
            ("Monthly rent", ["month", "amount"], [
                [item.get(key) for key in ("month", "amount")] for item in monthly_rent
            ]),
            ("Charges", list(charges[0].keys()) if charges else ["id", "resident_name", "amount", "status"], [
                [item.get(key) for key in charges[0].keys()] for item in charges
            ] if charges else []),
            ("Payments", list(payments[0].keys()) if payments else ["id", "resident_name", "amount", "status"], [
                [item.get(key) for key in payments[0].keys()] for item in payments
            ] if payments else []),
            ("Property revenue", ["building_id", "building_name", "revenue"], [
                [item.get(key) for key in ("building_id", "building_name", "revenue")] for item in revenue
            ]),
        ]
    if report_type == "maintenance":
        requests = report["requests"]
        return [
            ("Summary", ["Metric", "Value"], summary_rows),
            ("Requests", list(requests[0].keys()) if requests else ["id", "title", "category", "status"], [
                [item.get(key) for key in requests[0].keys()] for item in requests
            ] if requests else []),
            ("By building", ["building_id", "building_name", "request_count"], [
                [item.get(key) for key in ("building_id", "building_name", "request_count")]
                for item in report["by_building"]
            ]),
            ("By category", ["category", "request_count"], [
                [item.get(key) for key in ("category", "request_count")]
                for item in report["by_category"]
            ]),
            ("Monthly trend", ["month", "request_count"], [
                [item.get(key) for key in ("month", "request_count")]
                for item in report["monthly_trend"]
            ]),
        ]
    raise ValueError(f"Unsupported report type: {report_type}")


def generate_report(
    db: Session,
    report_type: str,
    *,
    start_date: date,
    end_date: date,
    building_id: int | None,
    allowed_building_ids: list[int] | None,
    resident_status: str | None = None,
    allocation_status: str | None = None,
    charge_status: str | None = None,
    payment_status: str | None = None,
    maintenance_status: str | None = None,
) -> dict:
    if report_type == "occupancy":
        return occupancy_report(
            db, start_date=start_date, end_date=end_date, building_id=building_id,
            allowed_building_ids=allowed_building_ids,
        )
    if report_type == "residents":
        return resident_report(
            db, start_date=start_date, end_date=end_date, building_id=building_id,
            resident_status=resident_status, allocation_status=allocation_status,
            allowed_building_ids=allowed_building_ids,
        )
    if report_type == "financial":
        return financial_report(
            db, start_date=start_date, end_date=end_date, building_id=building_id,
            charge_status=charge_status, payment_status=payment_status,
            allowed_building_ids=allowed_building_ids,
        )
    if report_type == "maintenance":
        return maintenance_report(
            db, start_date=start_date, end_date=end_date, building_id=building_id,
            status=maintenance_status, allowed_building_ids=allowed_building_ids,
        )
    raise ValueError(f"Unsupported report type: {report_type}")
