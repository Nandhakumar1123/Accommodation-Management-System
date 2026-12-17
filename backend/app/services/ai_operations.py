"""Natural-language AI operations.

Parses plain-English commands into a fixed set of supported intents and executes
them exclusively through the existing authenticated service layer
(`app.services.property`, `allocations`, `billing`, `maintenance`,
`occupancy`, `recommendations`, `notifications`). No SQL is generated or
executed; every write operation requires an explicit confirmation step and all
role/building-scope rules are re-checked at execution time.
"""

import re
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.allocation import Allocation
from app.models.billing import ResidentCharge
from app.models.property import Bed, Building, Floor, Room
from app.models.resident import ResidentProfile
from app.models.user import User, UserRole
from app.services import (
    allocations,
    audit,
    billing,
    maintenance,
    occupancy,
    property as property_service,
    recommendations,
)
from app.services.notifications import add_notification
from app.services.natural_language_search import SQL_COMMAND_PATTERN


class AiOperationError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        self.message = message
        self.status_code = status_code


WRITE_INTENTS = {
    "create_building",
    "update_building",
    "create_room",
    "update_room",
    "add_beds",
    "generate_bills",
    "allocate_bed",
    "cancel_allocation",
    "request_transfer",
    "request_cancel_allocation",
    "submit_maintenance",
}

STAFF_READ_INTENTS = {
    "find_available_beds",
    "unpaid_bills",
    "building_occupancy",
    "maintenance_requests",
}
MANAGER_WRITE_INTENTS = WRITE_INTENTS - {"create_building"}

ROLE_INTENTS = {
    UserRole.ADMIN: WRITE_INTENTS | STAFF_READ_INTENTS,
    UserRole.ACCOMMODATION_MANAGER: MANAGER_WRITE_INTENTS | STAFF_READ_INTENTS,
    UserRole.RESIDENT: {
        "find_budget_beds",
        "my_rent",
        "payment_history",
        "maintenance_requests",
        "request_transfer",
        "request_cancel_allocation",
        "submit_maintenance",
    },
}

STAFF_EXAMPLES = [
    "Create a building called North Tower with 10 floors",
    "Add a double room 105 with 2 beds to North Tower",
    "Update building North Tower total floors to 12",
    "Generate monthly bills for January 2026",
    "Show unpaid employee bills",
    "Allocate bed 101-1 to Ravi",
    "Cancel allocation 12",
    "View all building occupancy",
    "Find available beds in North Tower",
    "View maintenance requests",
]

RESIDENT_EXAMPLES = [
    "Find a bed under my budget of 5000",
    "Request a room transfer",
    "Submit a maintenance complaint about a leaking tap",
    "View my monthly rent",
    "View my payment history",
    "Request allocation cancellation",
]

ROOM_TYPE_PATTERNS = (
    (re.compile(r"\bsingle(?:[\s-]+sharing)?\b", re.IGNORECASE), "Single"),
    (re.compile(r"\bdouble(?:[\s-]+sharing)?\b", re.IGNORECASE), "Double"),
    (re.compile(r"\btriple(?:[\s-]+sharing)?\b", re.IGNORECASE), "Triple"),
    (re.compile(r"\bshared\b", re.IGNORECASE), "Shared"),
)
MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11,
    "december": 12,
}
STOPWORD_TOKENS = {
    "a", "an", "the", "to", "in", "on", "of", "and", "for", "with", "from",
    "that", "this", "is", "as", "at", "by", "or", "my", "me", "new", "room",
    "rooms", "bed", "beds", "building", "floor", "type", "status", "capacity",
}


def _unsupported(user: User, reason: str | None = None) -> dict:
    examples = RESIDENT_EXAMPLES if user.role == UserRole.RESIDENT else STAFF_EXAMPLES
    if reason is None:
        reason = "I couldn't identify a supported operation."
    message = f"{reason} Supported commands include: " + "; ".join(examples) + "."
    return {
        "intent": "unsupported",
        "parameters": {},
        "summary": "",
        "requires_confirmation": False,
        "supported": False,
        "message": message,
        "status_code": 200,
    }


# ---------------------------------------------------------------------------
# Text extraction helpers
# ---------------------------------------------------------------------------

def _amount(text: str) -> Decimal | None:
    budgets = re.findall(
        r"(?:budget(?:\s+of)?|under|below|less than|up to|max(?:imum)?(?:\s+budget)?(?:\s+of)?)"
        r"\s*(?:₹|rs\.?|inr)?\s*([\d,]+(?:\.\d{1,2})?)(?!\s*%)",
        text,
        re.IGNORECASE,
    )
    if budgets:
        return Decimal(budgets[-1].replace(",", ""))
    return None


def _month_year(text: str, today: date) -> tuple[int, int] | None:
    named = re.search(
        r"\b(" + "|".join(MONTHS) + r")\s+(?:of\s+)?(\d{4})\b", text, re.IGNORECASE
    )
    if named:
        return MONTHS[named.group(1).casefold()], int(named.group(2))
    iso = re.search(r"\b(\d{4})-(\d{2})\b", text)
    if iso:
        month, year = int(iso.group(2)), int(iso.group(1))
        if 1 <= month <= 12:
            return month, year
    if re.search(r"\bnext month\b", text, re.IGNORECASE):
        month, year = today.month + 1, today.year
        if month > 12:
            month, year = 1, year + 1
        return month, year
    if re.search(r"\blast month\b", text, re.IGNORECASE):
        month, year = today.month - 1, today.year
        if month < 1:
            month, year = 12, year - 1
        return month, year
    if re.search(r"\b(?:this month|current month|monthly)\b", text, re.IGNORECASE):
        return today.month, today.year
    return None


def _iso_date(text: str) -> date | None:
    match = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", text)
    if match is None:
        return None
    try:
        return date.fromisoformat(match.group(1))
    except ValueError:
        return None


def _room_type(text: str) -> str | None:
    for pattern, room_type in ROOM_TYPE_PATTERNS:
        if pattern.search(text):
            return room_type
    return None


def _int_match(pattern: str, text: str) -> int | None:
    match = re.search(pattern, text, re.IGNORECASE)
    if match is None:
        return None
    try:
        return int(match.group(1))
    except (IndexError, ValueError):
        return None


def _name_after(text: str, *keywords: str) -> str | None:
    """Capture a (possibly multi-word) name after keywords like 'called'/'named'."""
    pattern = (
        r"\b(?:" + "|".join(keywords) + r")\s+(?:called\s+|named\s+)?"
        r"([A-Za-z0-9][A-Za-z0-9 .&'/-]{0,78}?)"
        r"(?=\s+\b(?:with|in|at|on|to|for|and|that|is|of|from|by|under|over|above|having|floors?|rooms?|beds?|type|status|capacity)\b"
        r"|[?.!,;:]|$)"
    )
    match = re.search(pattern, text, re.IGNORECASE)
    if match is None:
        return None
    value = match.group(1).strip(" .")
    return value or None


def _explicit_bed_numbers(text: str) -> list[str]:
    """Parse an explicit bed-name list such as 'beds A-1, A-2 and A-3'."""
    match = re.search(
        r"\bbeds?\s+(?:named|called|numbered|as)?\s*([A-Za-z0-9][A-Za-z0-9 .,&'/-]{0,120}?)"
        r"(?=\s+\b(?:in|at|on|to|for|with|from|that|and the|under|over)\b|[?.!]|$)",
        text,
        re.IGNORECASE,
    )
    if match is None:
        return []
    parts = [
        part.strip(" .")
        for part in re.split(r"\s*,\s*|\s+and\s+|\s*&\s*", match.group(1))
        if part.strip(" .")
    ]
    parts = [
        part for part in parts
        if part.casefold() not in STOPWORD_TOKENS and re.search(r"[A-Za-z0-9]", part)
    ]
    return parts if len(parts) >= 2 else []


def _identifier_after(text: str, keyword: str) -> str | None:
    """Single-token identifier following a keyword, e.g. 'room 105' -> '105'."""
    match = re.search(
        rf"\b{keyword}\s+(?:number\s+|no\.?\s*|#\s*)?([A-Za-z0-9][A-Za-z0-9._-]{{0,38}})\b",
        text,
        re.IGNORECASE,
    )
    if match is None:
        return None
    token = match.group(1)
    return None if token.casefold() in STOPWORD_TOKENS else token


# ---------------------------------------------------------------------------
# Entity resolution (all scoped to the caller's authorized buildings)
# ---------------------------------------------------------------------------

def _scope_building_ids(db: Session, user: User) -> list[int] | None:
    """None means unrestricted (Admin); a list means the caller's scope."""
    if user.role == UserRole.ADMIN:
        return None
    if user.role == UserRole.ACCOMMODATION_MANAGER:
        return billing.assigned_building_ids(db, user) or []
    return []


def _scope_buildings(db: Session, user: User) -> list[Building]:
    ids = _scope_building_ids(db, user)
    query = select(Building).where(Building.status == "Active").order_by(Building.name)
    if ids is not None:
        query = query.where(Building.id.in_(ids))
    return list(db.scalars(query).all())


def _match_building(db: Session, user: User, text: str) -> Building | None:
    buildings = _scope_buildings(db, user)
    lowered = text.casefold()
    matches = [b for b in buildings if b.name.casefold() in lowered]
    if not matches:
        return None
    matches.sort(key=lambda b: len(b.name), reverse=True)
    return matches[0]


def _require_building(db: Session, user: User, building: Building | None, operation: str) -> Building:
    if building is not None:
        return building
    scoped = _scope_buildings(db, user)
    if user.role == UserRole.ACCOMMODATION_MANAGER and len(scoped) == 1:
        return scoped[0]
    raise AiOperationError(
        f"Which building should this {operation} apply to? Name a building"
        + (" assigned to you" if user.role == UserRole.ACCOMMODATION_MANAGER else "")
        + ".",
        422,
    )


def _resolve_building_by_name(db: Session, user: User, name: str) -> Building:
    buildings = _scope_buildings(db, user)
    exact = [b for b in buildings if b.name.casefold() == name.casefold()]
    if exact:
        return exact[0]
    partial = [
        b for b in buildings
        if name.casefold() in b.name.casefold() or b.name.casefold() in name.casefold()
    ]
    if len(partial) == 1:
        return partial[0]
    if not partial:
        raise AiOperationError("No matching building exists in your authorized scope.", 404)
    names = ", ".join(b.name for b in partial[:5])
    raise AiOperationError(
        f"Multiple buildings match '{name}': {names}. Please be more specific.", 422
    )


def _resolve_room(
    db: Session, user: User, token: str, building_id: int | None = None
) -> Room:
    query = (
        select(Room)
        .join(Floor, Room.floor_id == Floor.id)
        .where(Room.room_number.ilike(f"%{token.strip()}%"))
    )
    scope = _scope_building_ids(db, user)
    if building_id is not None:
        query = query.where(Floor.building_id == building_id)
    elif scope is not None:
        query = query.where(Floor.building_id.in_(scope))
    rooms = list(db.scalars(query.order_by(Room.room_number)).all())
    if not rooms:
        raise AiOperationError(f"No room matching '{token}' was found in your scope.", 404)
    exact = [r for r in rooms if r.room_number.casefold() == token.casefold()]
    if len(exact) == 1:
        return exact[0]
    if len(rooms) > 1:
        labels = ", ".join(r.room_number for r in rooms[:8])
        raise AiOperationError(
            f"Multiple rooms match '{token}': {labels}. Include the building name.", 422
        )
    return rooms[0]


def _resolve_bed(db: Session, user: User, token: str, room: Room | None = None) -> Bed:
    query = (
        select(Bed)
        .join(Room, Bed.room_id == Room.id)
        .join(Floor, Room.floor_id == Floor.id)
    )
    scope = _scope_building_ids(db, user)
    if scope is not None:
        query = query.where(Floor.building_id.in_(scope))
    if room is not None:
        query = query.where(Bed.room_id == room.id)
    exact = list(db.scalars(query.where(Bed.bed_number == token).limit(2)).all())
    if len(exact) == 1:
        return exact[0]
    matches = list(
        db.scalars(query.where(Bed.bed_number.ilike(f"%{token}%")).limit(6)).all()
    )
    if not matches:
        raise AiOperationError(f"No bed matching '{token}' was found in your scope.", 404)
    if len(matches) > 1:
        labels = ", ".join(f"{b.bed_number} (room {b.room.room_number})" for b in matches[:6])
        raise AiOperationError(
            f"Multiple beds match '{token}': {labels}. Include the room or building.", 422
        )
    return matches[0]


def _resolve_resident(db: Session, user: User, text: str) -> ResidentProfile:
    candidates: list[str] = []
    possessive = re.search(
        r"'s\s+(?:allocation|room|bed|accommodation|stay)\b", text, re.IGNORECASE
    )
    if possessive:
        prefix_words = text[: possessive.start()].split()
        for length in range(min(4, len(prefix_words)), 0, -1):
            candidates.append(" ".join(prefix_words[-length:]))
    employee = re.search(
        r"\b(?:employee|emp)\s*(?:id)?\s*[:#-]?\s*([A-Za-z0-9][A-Za-z0-9-]{1,49})\b",
        text,
        re.IGNORECASE,
    )
    target = re.search(
        r"\b(?:to|for|of)\s+(?:the\s+)?(?:employee\s+|resident\s+)?"
        r"([A-Za-z][A-Za-z0-9 ._'-]{0,58}?)"
        r"(?=\s+\b(?:in|at|from|with|on|and|that|which|until|till)\b|[?.!]|$)",
        text,
        re.IGNORECASE,
    )
    if employee:
        candidates.insert(0, employee.group(1))
    elif target:
        candidates.append(target.group(1).strip())
    candidates = [c.strip(" .") for c in candidates if c and c.strip(" .")]
    if not candidates:
        raise AiOperationError("Which employee or resident should this apply to?", 422)

    profiles = list(
        db.scalars(
            select(ResidentProfile)
            .join(ResidentProfile.user)
            .where(ResidentProfile.status == "Active")
        ).all()
    )
    for name in candidates:
        exact = [p for p in profiles if p.employee_id == name]
        if len(exact) == 1:
            return exact[0]
        lowered = name.casefold()
        matches = [
            p for p in profiles
            if lowered in p.user.full_name.casefold() or lowered in p.employee_id.casefold()
        ]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            names = ", ".join(f"{p.user.full_name} ({p.employee_id})" for p in matches[:5])
            raise AiOperationError(
                f"Multiple residents match '{name}': {names}. Be more specific.", 422
            )
    raise AiOperationError(
        f"No active resident matching '{candidates[-1]}' was found.", 404
    )


def _own_resident(db: Session, user: User) -> ResidentProfile:
    profile = db.scalar(select(ResidentProfile).where(ResidentProfile.user_id == user.id))
    if profile is None or profile.status != "Active":
        raise AiOperationError(
            "An active resident profile is required for this operation.", 403
        )
    return profile


def _active_allocation(db: Session, resident_id: int) -> Allocation | None:
    return db.scalar(
        select(Allocation)
        .where(Allocation.resident_id == resident_id, Allocation.status == "Active")
        .order_by(Allocation.id.desc())
        .limit(1)
    )


def _building_for_bed(db: Session, bed_id: int) -> int | None:
    return db.scalar(
        select(Floor.building_id)
        .join(Room, Room.floor_id == Floor.id)
        .join(Bed, Bed.room_id == Room.id)
        .where(Bed.id == bed_id)
    )


def _ensure_allocation_scope(db: Session, user: User, allocation: Allocation) -> None:
    if user.role == UserRole.ADMIN:
        return
    ids = _scope_building_ids(db, user)
    if ids is None:
        return
    building_id = _building_for_bed(db, allocation.bed_id)
    if building_id not in (ids or []):
        raise AiOperationError("Allocation not found in your authorized scope.", 404)


def _ensure_room_scope(db: Session, user: User, room: Room) -> None:
    if user.role == UserRole.ADMIN:
        return
    ids = _scope_building_ids(db, user)
    if ids is None:
        return
    building_id = db.scalar(select(Floor.building_id).where(Floor.id == room.floor_id))
    if building_id not in (ids or []):
        raise AiOperationError("Room not found in your authorized scope.", 404)


def _allocation_for(
    db: Session, user: User, text: str, resident: ResidentProfile | None
) -> Allocation:
    explicit = re.search(r"\ballocation\s+#?(\d+)\b", text, re.IGNORECASE)
    if explicit:
        allocation = db.get(Allocation, int(explicit.group(1)))
        if allocation is None:
            raise AiOperationError("Allocation not found.", 404)
        _ensure_allocation_scope(db, user, allocation)
        return allocation
    if resident is not None:
        allocation = _active_allocation(db, resident.id)
        if allocation is None:
            raise AiOperationError(
                f"{resident.user.full_name} has no active allocation.", 409
            )
        _ensure_allocation_scope(db, user, allocation)
        return allocation
    raise AiOperationError(
        "Specify which allocation to cancel (allocation number or resident name).", 422
    )


def _staff_recipients(db: Session, exclude_user_id: int) -> list[int]:
    return list(
        db.scalars(
            select(User.id).where(
                User.is_active.is_(True),
                User.role.in_((UserRole.ADMIN, UserRole.ACCOMMODATION_MANAGER)),
                User.id != exclude_user_id,
            )
        ).all()
    )


# ---------------------------------------------------------------------------
# Intent detection
# ---------------------------------------------------------------------------

def _detect_intent(text: str, user: User) -> str | None:
    if SQL_COMMAND_PATTERN.search(text):
        return "__sql__"
    lowered = text.casefold()

    def has(*patterns: str) -> bool:
        return any(re.search(p, lowered) for p in patterns)

    if user.role == UserRole.RESIDENT:
        if has(r"\btransfer\b"):
            return "request_transfer"
        if has(
            r"\bcancel\b.{0,40}\b(?:allocation|accommodation|my (?:room|bed|stay))\b",
            r"\b(?:request|ask for)\b.{0,30}\bcancell?ation\b",
        ):
            return "request_cancel_allocation"
        if has(
            r"\b(?:report|submit|raise|log|file|send)\b.{0,40}\b(?:maintenance|repair|complaint|issue|problem)\b",
            r"\bmaintenance complaint\b",
            r"\b(?:leak|leaking|broken|not working|fan|tap|toilet|light)\b.{0,40}\b(?:issue|problem|repair|complaint)\b",
        ):
            return "submit_maintenance"
        if has(r"\bpayment histor", r"\bmy payments\b", r"\bpayments? (?:i|we) (?:made|paid)\b"):
            return "payment_history"
        if has(r"\b(?:find|show|search|look(?:ing)?|available)\b.{0,40}\b(?:beds?|rooms?)\b"):
            return "find_budget_beds"
        if has(r"\b(?:my|monthly|current)\b.{0,30}\b(?:rent|bill|charge)s?\b", r"\bhow much (?:is )?my rent\b"):
            return "my_rent"
        if has(r"\bmaintenance\b.{0,30}\b(?:requests?|complaints?|status)\b", r"\b(?:my|show|view|list)\b.{0,20}\bmaintenance\b"):
            return "maintenance_requests"
        return None

    # Staff intents
    if has(r"\bgenerate\b.{0,40}\b(?:bills?|rent|charges?)\b", r"\b(?:create|run|prepare|generate)\b.{0,30}\bmonthly\b.{0,20}\b(?:bills?|rent|charges?)\b"):
        return "generate_bills"
    if has(r"\bunpaid\b", r"\boutstanding\b", r"\boverdue\b") and has(r"\b(?:bills?|charges?|rent|payments?)\b"):
        return "unpaid_bills"
    if has(r"\boccupanc"):
        return "building_occupancy"
    if has(r"\bcancel\b.{0,40}\ballocation\b"):
        return "cancel_allocation"
    if has(r"\ballocat(?:e|es|ed|ing)\b", r"\ballocation of\b"):
        return "allocate_bed"
    if has(r"\b(?:submit|report|raise|log|file)\b.{0,40}\b(?:maintenance|complaint|repair)\b"):
        return None
    if has(r"\bmaintenance\b") and has(r"\b(?:requests?|complaints?|list|show|view|status)\b"):
        return "maintenance_requests"
    if has(r"\b(?:create|add|new|set up|register)\b.{0,30}\bbuilding\b"):
        return "create_building"
    if has(r"\b(?:update|edit|change|rename|modify|deactivate|activate)\b.{0,30}\bbuilding\b"):
        return "update_building"

    add_pos = re.search(r"\badd\b", lowered)
    bed_pos = re.search(r"\bbed", lowered)
    room_pos = re.search(r"\broom", lowered)
    create_room_pos = re.search(r"\b(?:add|create)\b.{0,40}\broom", lowered)
    if bed_pos and add_pos and (room_pos is None or bed_pos.start() < room_pos.start()):
        return "add_beds"
    if create_room_pos:
        return "create_room"
    if has(r"\b(?:update|edit|change|modify|mark|renumber)\b.{0,30}\broom\b"):
        return "update_room"
    if has(r"\b(?:find|show|list|search|available|vacant)\b.{0,40}\b(?:beds?|rooms?)\b") or has(
        r"\b(?:available|vacant) beds?\b"
    ):
        return "find_available_beds"
    return None


# ---------------------------------------------------------------------------
# Per-intent parsing → {params, summary, requires_confirmation}
# ---------------------------------------------------------------------------

def _parse_create_building(db: Session, user: User, text: str) -> dict:
    name = _name_after(text, "building", "called", "named")
    if name is None:
        match = re.search(
            r"\bbuilding\s+([A-Z][A-Za-z0-9 .&'-]{1,78}?)(?=\s+\bwith\b|\s+\bof\b|\s+\bat\b|\s+\bin\b|\s+\bfor\b|\s+\bthat\b|[?.!]|$)",
            text,
        )
        name = match.group(1).strip() if match else None
    floors = _int_match(r"\b(\d{1,3})\s*(?:floors?|storeys?|stories)\b", text)
    if floors is None:
        floors = _int_match(r"\b(?:with|of|having)\s+(\d{1,3})\b", text)
    if floors is None or floors < 1:
        raise AiOperationError("How many floors should the building have?", 422)
    if not name:
        raise AiOperationError("What should the new building be called?", 422)
    existing = [
        b for b in _scope_buildings(db, user) if b.name.casefold() == name.casefold()
    ]
    if existing:
        raise AiOperationError(f"A building named '{existing[0].name}' already exists.", 409)
    address_match = re.search(
        r"\b(?:at|address(?:\s+is)?|located\s+(?:at|in))\s+([A-Za-z0-9][A-Za-z0-9 ,.&'-]{2,120}?)(?=\s+\b(?:with|having|floors?|storeys?)\b|[?.!]|$)",
        text,
        re.IGNORECASE,
    )
    address = address_match.group(1).strip() if address_match else "Address not provided"
    code = re.sub(r"[^A-Z0-9]+", "", name.upper())[:16] or "BLDG"
    code = f"{code}-{floors}F"
    params = {
        "name": name,
        "building_code": code,
        "address": address,
        "total_floors": floors,
    }
    summary = (
        f"Create building '{name}' (code {code}) at '{address}' with {floors} floor(s); "
        f"floors 1-{floors} will be created automatically."
    )
    return {"params": params, "summary": summary, "requires_confirmation": True}


def _parse_update_building(db: Session, user: User, text: str) -> dict:
    building = _match_building(db, user, text)
    if building is None:
        name = _name_after(text, "building")
        if name:
            building = _resolve_building_by_name(db, user, name)
    building = _require_building(db, user, building, "building update")

    updates: dict = {}
    floors = _int_match(r"floors?\s+(?:to|=|of|is)?\s*(\d{1,3})\b", text)
    if floors is None:
        floors = _int_match(r"\b(\d{1,3})\s*(?:floors?|storeys?)\b", text)
    if floors is not None:
        updates["total_floors"] = floors
    rename = re.search(
        r"\b(?:rename|change name|name it|call it)\b.{0,25}?\bto\s+([A-Za-z0-9][A-Za-z0-9 .&'-]{1,78}?)(?=\s+\b(?:with|in|at|that|and|the)\b|[?.!]|$)",
        text,
        re.IGNORECASE,
    )
    if rename:
        updates["name"] = rename.group(1).strip()
    address = re.search(
        r"\baddress\b.{0,10}?\b(?:to|is|as)\s+([A-Za-z0-9][A-Za-z0-9 ,.&'-]{2,120}?)(?=\s+\b(?:with|and|that)\b|[?.!]|$)",
        text,
        re.IGNORECASE,
    )
    if address:
        updates["address"] = address.group(1).strip()
    if re.search(r"\bdeactivate\b|\bmark\b.{0,20}\binactive\b|\bclose\b", text, re.IGNORECASE):
        updates["status"] = "Inactive"
    elif re.search(r"\bactivate\b|\bmark\b.{0,20}\bactive\b|\breopen\b", text, re.IGNORECASE):
        updates["status"] = "Active"
    if not updates:
        raise AiOperationError(
            "What should change? Try 'update building X total floors to 12', "
            "'rename building X to Y', or 'deactivate building X'.",
            422,
        )
    params = {"building_id": building.id, "building_name": building.name, **updates}
    changes = ", ".join(f"{key} → {value}" for key, value in updates.items())
    summary = f"Update building '{building.name}': {changes}."
    return {"params": params, "summary": summary, "requires_confirmation": True}


def _parse_room_target(db: Session, user: User, text: str, *, for_create: bool = False):
    building = _match_building(db, user, text)
    room_token = _identifier_after(text, "room")
    room = None
    if room_token and not for_create:
        try:
            room = _resolve_room(db, user, room_token, building.id if building else None)
        except AiOperationError:
            room = None
        if room is not None:
            building = db.get(Building, room.floor.building_id) or building
    if building is None:
        building = _require_building(db, user, building, "room operation")
    return building, room, room_token


def _parse_create_room(db: Session, user: User, text: str) -> dict:
    building, _, _ = _parse_room_target(db, user, text, for_create=True)
    floor_number = _int_match(r"\bfloor\s+(\d{1,3})\b", text)
    floor = None
    if floor_number is not None:
        floor = db.scalar(
            select(Floor).where(Floor.building_id == building.id, Floor.floor_number == floor_number)
        )
        if floor is None:
            raise AiOperationError(f"Floor {floor_number} does not exist in {building.name}.", 404)
    if floor is None:
        floor = db.scalar(
            select(Floor).where(Floor.building_id == building.id).order_by(Floor.floor_number).limit(1)
        )
        if floor is None:
            raise AiOperationError(f"Building {building.name} has no floors.", 409)

    room_number = _identifier_after(text, "room")
    if not room_number:
        match = re.search(r"\broom\s+([A-Za-z0-9][A-Za-z0-9-]{0,38})\b", text, re.IGNORECASE)
        room_number = match.group(1) if match else None
    if not room_number or room_number.casefold() in STOPWORD_TOKENS:
        raise AiOperationError("What should the new room number be?", 422)

    duplicate = db.scalar(
        select(Room.id).where(Room.floor_id == floor.id, Room.room_number == room_number)
    )
    if duplicate is not None:
        raise AiOperationError(f"Room {room_number} already exists on {floor.floor_name}.", 409)

    room_type = _room_type(text)
    if room_type is None:
        raise AiOperationError("What room type? Use Single, Double, Triple, or Shared.", 422)
    bed_count = _int_match(r"\b(\d{1,2})\s*(?:beds?|berths?)\b", text)
    capacity = bed_count or _int_match(r"\bcapacity\s+(?:of\s+|is\s+)?(\d)\b", text)
    if capacity is None:
        capacity = {"Single": 2, "Double": 2, "Triple": 3, "Shared": 4}[room_type]
    if not 2 <= capacity <= 4:
        raise AiOperationError("Room capacity must be between 2 and 4 beds.", 422)
    if bed_count is not None and bed_count > capacity:
        capacity = bed_count if bed_count <= 4 else capacity
    bed_numbers = [f"{room_number}-{index}" for index in range(1, capacity + 1)]
    explicit = _explicit_bed_numbers(text)
    if len(explicit) >= 2:
        bed_numbers = explicit[:capacity]

    params = {
        "floor_id": floor.id,
        "room_number": room_number,
        "room_type": room_type,
        "capacity": capacity,
        "amenities": [],
        "gender_policy": "Mixed",
        "status": "Available",
        "bed_numbers": bed_numbers,
        "building_name": building.name,
        "floor_name": floor.floor_name,
    }
    summary = (
        f"Add {room_type} room {room_number} with {len(bed_numbers)} bed(s) "
        f"({', '.join(bed_numbers)}) on {floor.floor_name} of {building.name}."
    )
    return {"params": params, "summary": summary, "requires_confirmation": True}


def _parse_update_room(db: Session, user: User, text: str) -> dict:
    building, room, _ = _parse_room_target(db, user, text)
    if room is None:
        token = _identifier_after(text, "room")
        if token:
            room = _resolve_room(db, user, token, building.id)
    if room is None:
        raise AiOperationError("Which room should be updated? Include the room number.", 422)
    _ensure_room_scope(db, user, room)

    updates: dict = {}
    new_number = re.search(
        r"\b(?:renumber|rename|change number|room number)\b.{0,15}?\bto\s+([A-Za-z0-9][A-Za-z0-9-]{0,38})\b",
        text,
        re.IGNORECASE,
    )
    if new_number:
        updates["room_number"] = new_number.group(1)
    room_type = _room_type(text)
    if room_type and room_type != room.room_type and re.search(r"\b(?:type|as|to)\b", text, re.IGNORECASE):
        updates["room_type"] = room_type
    capacity = _int_match(r"\bcapacity\b.{0,10}?(\d)\b", text) or _int_match(
        r"\b(\d)\s*(?:beds?|berths?|capacity)\b", text
    )
    if capacity is not None and capacity != room.capacity:
        updates["capacity"] = capacity
    lowered = text.casefold()
    for phrase, status_value in (
        ("under maintenance", "Under Maintenance"),
        ("out of order", "Under Maintenance"),
        ("reserved", "Reserved"),
        ("occupied", "Occupied"),
        ("available", "Available"),
    ):
        if phrase in lowered and re.search(r"\b(?:mark|set|status|as|to)\b", lowered):
            updates["status"] = status_value
            break
    if not updates:
        raise AiOperationError(
            "What should change? Try 'update room 105 type to single', "
            "'mark room 105 under maintenance', or 'change capacity of room 105 to 3'.",
            422,
        )
    params = {
        "room_id": room.id,
        "room_label": room.room_number,
        "building_name": building.name,
        **updates,
    }
    changes = ", ".join(f"{key} → {value}" for key, value in updates.items())
    summary = f"Update room {room.room_number} in {building.name}: {changes}."
    return {"params": params, "summary": summary, "requires_confirmation": True}


def _parse_add_beds(db: Session, user: User, text: str) -> dict:
    building, room, _ = _parse_room_target(db, user, text)
    if room is None:
        token = _identifier_after(text, "room")
        if token:
            room = _resolve_room(db, user, token, building.id)
    if room is None:
        raise AiOperationError("Which room should receive the new bed(s)? Include the room number.", 422)
    _ensure_room_scope(db, user, room)
    count = _int_match(r"\b(\d{1,2})\s*(?:beds?|berths?)\b", text) or 1
    numbers = _explicit_bed_numbers(text)
    if numbers:
        count = max(count, len(numbers))
    current = db.scalar(select(func.count(Bed.id)).where(Bed.room_id == room.id)) or 0
    if current + count > room.capacity or current + count > 4:
        raise AiOperationError(
            f"Room {room.room_number} already has {current} bed(s); capacity is {room.capacity}.",
            409,
        )
    existing = {bed.bed_number.casefold() for bed in room.beds}
    generated = numbers or [f"{room.room_number}-{current + i}" for i in range(1, count + 1)]
    bed_numbers = [n for n in generated if n.casefold() not in existing]
    if not bed_numbers:
        raise AiOperationError("Those beds already exist in the room.", 409)
    params = {
        "room_id": room.id,
        "room_label": room.room_number,
        "bed_numbers": bed_numbers,
        "building_name": building.name,
    }
    summary = (
        f"Add {len(bed_numbers)} bed(s) ({', '.join(bed_numbers)}) to room "
        f"{room.room_number} in {building.name}."
    )
    return {"params": params, "summary": summary, "requires_confirmation": True}


def _parse_generate_bills(db: Session, user: User, text: str) -> dict:
    today = date.today()
    month, year = _month_year(text, today) or (today.month, today.year)
    building = _match_building(db, user, text)
    scope = _scope_building_ids(db, user)
    if building is not None and scope is not None and building.id not in scope:
        raise AiOperationError("That building is not assigned to you.", 404)
    params: dict = {
        "billing_month": month,
        "billing_year": year,
        "building_id": building.id if building else None,
        "building_name": building.name if building else None,
    }
    month_name = date(year, month, 1).strftime("%B %Y")
    scope_note = (
        f" for {building.name}"
        if building
        else (" for your assigned buildings" if user.role == UserRole.ACCOMMODATION_MANAGER else " for all buildings")
    )
    summary = f"Generate monthly rent bills for {month_name}{scope_note}. Existing charges for that month are skipped safely."
    return {"params": params, "summary": summary, "requires_confirmation": True}


def _parse_allocate_bed(db: Session, user: User, text: str) -> dict:
    resident = _resolve_resident(db, user, text)
    room_token = _identifier_after(text, "room")
    building = _match_building(db, user, text)
    room = _resolve_room(db, user, room_token, building.id if building else None) if room_token else None

    bed_token = _identifier_after(text, "bed")
    if bed_token is None:
        match = re.search(r"\bbed\s+([A-Za-z0-9][A-Za-z0-9-]{0,38})\b", text, re.IGNORECASE)
        candidate = match.group(1) if match else None
        if candidate and candidate.casefold() not in STOPWORD_TOKENS:
            bed_token = candidate
    if bed_token is not None:
        bed = _resolve_bed(db, user, bed_token, room)
    elif room is not None:
        available = allocations.available_beds(db, room_id=room.id)
        if not available:
            raise AiOperationError(f"No available beds remain in room {room.room_number}.", 409)
        bed = db.get(Bed, available[0]["bed_id"])
    else:
        raise AiOperationError("Which bed should be allocated? Include the bed number or room.", 422)
    _ensure_room_scope(db, user, bed.room)

    check_in = _iso_date(text) or date.today()
    checkout = None
    until = re.search(r"\b(?:until|till|to|through)\s+(\d{4}-\d{2}-\d{2})\b", text, re.IGNORECASE)
    if until:
        try:
            checkout = date.fromisoformat(until.group(1))
        except ValueError:
            checkout = None
    if checkout is None:
        checkout = check_in + timedelta(days=365)
    if checkout < check_in:
        raise AiOperationError("Check-out cannot be earlier than check-in.", 422)
    building_obj = db.get(Building, bed.room.floor.building_id)
    params = {
        "resident_id": resident.id,
        "resident_name": resident.user.full_name,
        "employee_id": resident.employee_id,
        "bed_id": bed.id,
        "bed_number": bed.bed_number,
        "room_number": bed.room.room_number,
        "building_name": building_obj.name if building_obj else None,
        "check_in_date": check_in.isoformat(),
        "expected_check_out_date": checkout.isoformat(),
    }
    summary = (
        f"Allocate bed {bed.bed_number} (room {bed.room.room_number}, "
        f"{params['building_name']}) to {resident.user.full_name} ({resident.employee_id}) "
        f"from {check_in} until {checkout}."
    )
    return {"params": params, "summary": summary, "requires_confirmation": True}


def _parse_cancel_allocation(db: Session, user: User, text: str) -> dict:
    resident = None
    if not re.search(r"\ballocation\s+#?\d+\b", text, re.IGNORECASE):
        try:
            resident = _resolve_resident(db, user, text)
        except AiOperationError:
            resident = None
    allocation = _allocation_for(db, user, text, resident)
    location = allocations._location_text(db, allocation.bed_id)
    params = {
        "allocation_id": allocation.id,
        "resident_name": allocation.resident.user.full_name,
        "location": location,
        "status": allocation.status,
    }
    summary = (
        f"Cancel allocation #{allocation.id} for {allocation.resident.user.full_name} "
        f"at {location}. The bed becomes available again."
    )
    return {"params": params, "summary": summary, "requires_confirmation": True}


def _parse_request_transfer(db: Session, user: User, text: str) -> dict:
    resident = _own_resident(db, user)
    allocation = _active_allocation(db, resident.id)
    building = _match_building(db, user, text)
    target = building.name if building else "a different room or building"
    params = {
        "resident_name": resident.user.full_name,
        "current_location": (
            allocations._location_text(db, allocation.bed_id) if allocation else "unassigned"
        ),
        "target": target,
        "note": text.strip()[:500],
    }
    summary = (
        f"Submit a room-transfer request for {resident.user.full_name} "
        f"(currently {params['current_location']}) targeting {target}. "
        "Accommodation staff will be notified to action the request."
    )
    return {"params": params, "summary": summary, "requires_confirmation": True}


def _parse_request_cancel(db: Session, user: User, text: str) -> dict:
    resident = _own_resident(db, user)
    allocation = _active_allocation(db, resident.id)
    params = {
        "resident_name": resident.user.full_name,
        "allocation_id": allocation.id if allocation else None,
        "location": (
            allocations._location_text(db, allocation.bed_id) if allocation else "unassigned"
        ),
        "note": text.strip()[:500],
    }
    summary = (
        f"Submit an allocation-cancellation request for {resident.user.full_name} "
        f"(allocation #{params['allocation_id'] or 'none'} at {params['location']}). "
        "Accommodation staff will be notified to action the request."
    )
    return {"params": params, "summary": summary, "requires_confirmation": True}


def _parse_submit_maintenance(db: Session, user: User, text: str) -> dict:
    resident = _own_resident(db, user)
    allocation = _active_allocation(db, resident.id)
    if allocation is None:
        raise AiOperationError(
            "An active accommodation allocation is required to report maintenance.", 409
        )
    parts = re.split(r"\b(?:about|regarding|for)\b", text, maxsplit=1, flags=re.IGNORECASE)
    detail = parts[-1].strip() if len(parts) > 1 else text.strip()
    if len(detail) < 5:
        detail = text.strip()
    category = "Other"
    lowered = text.casefold()
    if re.search(r"\b(?:electric|fan|light|switch|power|wiring|inverter|ac|a/c|cooler)\b", lowered):
        category = "Electrical"
    elif re.search(r"\b(?:plumb|tap|leak|toilet|bath|shower|water|drain|pipe)\b", lowered):
        category = "Plumbing"
    elif re.search(r"\b(?:clean|dust|garbage|hygiene)\b", lowered):
        category = "Cleaning"
    elif re.search(r"\b(?:furniture|table|chair|bed frame|wardrobe|shelf)\b", lowered):
        category = "Furniture"
    elif re.search(r"\b(?:wifi|wi-fi|internet|network)\b", lowered):
        category = "Internet"
    priority = "Medium"
    if re.search(r"\b(?:urgent|emergency|asap|immediately|critical)\b", lowered):
        priority = "Urgent"
    elif re.search(r"\b(?:high|important|soon)\b", lowered):
        priority = "High"
    title = detail[:80].strip().rstrip(".") or text[:80]
    location = allocations._location_text(db, allocation.bed_id)
    params = {
        "title": title,
        "description": detail[:10000],
        "category": category,
        "priority": priority,
        "location": location,
    }
    summary = (
        f"Submit a {priority.lower()} priority {category.lower()} maintenance request "
        f"'{title}' for your accommodation at {location}."
    )
    return {"params": params, "summary": summary, "requires_confirmation": True}


def _parse_my_rent(db: Session, user: User, text: str) -> dict:
    resident = _own_resident(db, user)
    today = date.today()
    month, year = _month_year(text, today) or (today.month, today.year)
    params = {
        "resident_name": resident.user.full_name,
        "billing_month": month,
        "billing_year": year,
    }
    month_name = date(year, month, 1).strftime("%B %Y")
    summary = f"Show your rent charges and payments for {month_name}."
    return {"params": params, "summary": summary, "requires_confirmation": False}


def _parse_payment_history(db: Session, user: User, text: str) -> dict:
    resident = _own_resident(db, user)
    params = {"resident_name": resident.user.full_name}
    summary = f"Show your payment history for {resident.user.full_name}."
    return {"params": params, "summary": summary, "requires_confirmation": False}


def _parse_unpaid_bills(db: Session, user: User, text: str) -> dict:
    scope = _scope_building_ids(db, user)
    building = _match_building(db, user, text)
    if building is not None and scope is not None and building.id not in scope:
        raise AiOperationError("That building is not assigned to you.", 404)
    params = {"building_name": building.name if building else None}
    summary = "Show unpaid and overdue employee bills" + (
        f" for {building.name}." if building else "."
    )
    return {"params": params, "summary": summary, "requires_confirmation": False}


def _parse_occupancy(db: Session, user: User, text: str) -> dict:
    scope = _scope_building_ids(db, user)
    building = _match_building(db, user, text)
    if building is not None and scope is not None and building.id not in scope:
        raise AiOperationError("That building is not assigned to you.", 404)
    params = {"building_name": building.name if building else None}
    summary = "Show building occupancy" + (
        f" for {building.name}." if building else " across your authorized buildings."
    )
    return {"params": params, "summary": summary, "requires_confirmation": False}


def _parse_find_beds(db: Session, user: User, text: str) -> dict:
    scope = _scope_building_ids(db, user)
    building = _match_building(db, user, text)
    if building is not None and scope is not None and building.id not in scope:
        raise AiOperationError("That building is not assigned to you.", 404)
    budget = _amount(text)
    if budget is not None and budget <= 0:
        raise AiOperationError("Budget must be a positive amount.", 422)
    params = {
        "building_name": building.name if building else None,
        "room_type": _room_type(text),
        "budget": str(budget) if budget else None,
    }
    summary = "Find available beds" + (f" in {building.name}" if building else "") + (
        f" under ₹{budget}" if budget else ""
    ) + "."
    return {"params": params, "summary": summary, "requires_confirmation": False}


def _parse_find_budget_beds(db: Session, user: User, text: str) -> dict:
    resident = _own_resident(db, user)
    budget = _amount(text)
    if budget is not None and budget <= 0:
        raise AiOperationError("Budget must be a positive amount.", 422)
    building = _match_building(db, user, text)
    params = {
        "resident_name": resident.user.full_name,
        "budget": str(budget) if budget else None,
        "building_name": building.name if building else None,
        "room_type": _room_type(text),
    }
    summary = (
        f"Find beds for {resident.user.full_name}"
        + (f" under ₹{budget} per month" if budget else " within your budget")
        + (f" in {building.name}" if building else "")
        + "."
    )
    return {"params": params, "summary": summary, "requires_confirmation": False}


def _parse_maintenance_list(db: Session, user: User, text: str) -> dict:
    scope = _scope_building_ids(db, user)
    building = _match_building(db, user, text)
    if building is not None and scope is not None and building.id not in scope:
        raise AiOperationError("That building is not assigned to you.", 404)
    status_value = None
    lowered = text.casefold()
    for phrase, value in (
        ("open", "Open"), ("assigned", "Assigned"), ("in progress", "In Progress"),
        ("resolved", "Resolved"), ("closed", "Closed"),
    ):
        if re.search(rf"\b{re.escape(phrase)}\b", lowered):
            status_value = value
            break
    params = {
        "building_name": building.name if building else None,
        "status": status_value,
        "scope": "own" if user.role == UserRole.RESIDENT else "all",
    }
    summary = "Show maintenance requests" + (
        f" ({status_value})" if status_value else ""
    ) + (f" in {building.name}" if building else "") + "."
    return {"params": params, "summary": summary, "requires_confirmation": False}


PARSERS = {
    "create_building": _parse_create_building,
    "update_building": _parse_update_building,
    "create_room": _parse_create_room,
    "update_room": _parse_update_room,
    "add_beds": _parse_add_beds,
    "generate_bills": _parse_generate_bills,
    "allocate_bed": _parse_allocate_bed,
    "cancel_allocation": _parse_cancel_allocation,
    "request_transfer": _parse_request_transfer,
    "request_cancel_allocation": _parse_request_cancel,
    "submit_maintenance": _parse_submit_maintenance,
    "my_rent": _parse_my_rent,
    "payment_history": _parse_payment_history,
    "unpaid_bills": _parse_unpaid_bills,
    "building_occupancy": _parse_occupancy,
    "find_available_beds": _parse_find_beds,
    "find_budget_beds": _parse_find_budget_beds,
    "maintenance_requests": _parse_maintenance_list,
}


def parse_command(db: Session, query: str, user: User) -> dict:
    text = " ".join(query.split())
    intent = _detect_intent(text, user)
    if intent == "__sql__":
        return _unsupported(user, "Command-like SQL syntax is not accepted. Use plain-language commands.")
    if intent is None:
        return _unsupported(user)
    if intent not in ROLE_INTENTS.get(user.role, set()):
        return _unsupported(user, "That operation is not available for your role.")
    try:
        parsed = PARSERS[intent](db, user, text)
    except AiOperationError as error:
        return {
            "intent": intent,
            "parameters": {},
            "summary": "",
            "requires_confirmation": intent in WRITE_INTENTS,
            "supported": False,
            "message": error.message,
            "status_code": error.status_code,
        }
    return {
        "intent": intent,
        "parameters": parsed["params"],
        "summary": parsed["summary"],
        "requires_confirmation": parsed["requires_confirmation"],
        "supported": True,
        "message": "",
        "status_code": 200,
    }


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _wrap(operation, *args, **kwargs):
    try:
        return operation(*args, **kwargs)
    except (
        property_service.PropertyError,
        allocations.AllocationError,
        billing.BillingError,
        maintenance.MaintenanceError,
        recommendations.RecommendationError,
    ) as error:
        raise AiOperationError(error.message, error.status_code) from error


def _charge_row(item: dict) -> dict:
    return {
        "charge_id": item["id"],
        "resident_name": item["resident_name"],
        "charge_type": item["charge_type"],
        "amount": str(item["amount"]),
        "outstanding_amount": str(item["outstanding_amount"]),
        "status": item["status"],
        "due_date": item["due_date"].isoformat() if item["due_date"] else None,
        "billing_month": item["billing_month"],
        "billing_year": item["billing_year"],
    }


def _bed_rent_within(db: Session, building_id: int, room_type: str, budget: Decimal) -> bool:
    config = recommendations._rent_configuration(db, building_id, room_type, date.today())
    return config is not None and config.monthly_rent <= budget


def _execute_read(
    db: Session, user: User, intent: str, params: dict, page: int, page_size: int
) -> dict:
    scope = _scope_building_ids(db, user)
    building_id = None
    if params.get("building_name"):
        building = _resolve_building_by_name(db, user, params["building_name"])
        building_id = building.id

    if intent == "find_available_beds":
        beds = _wrap(
            allocations.available_beds,
            db,
            building_id=building_id,
            allowed_building_ids=scope,
        )
        if params.get("room_type"):
            beds = [b for b in beds if b["room_type"] == params["room_type"]]
        if params.get("budget"):
            budget = Decimal(params["budget"])
            beds = [
                b for b in beds
                if _bed_rent_within(db, b["building_id"], b["room_type"], budget)
            ]
        return {"results": beds[:page_size], "result_count": len(beds)}

    if intent == "find_budget_beds":
        resident = _own_resident(db, user)
        budget = params.get("budget")
        if budget is None:
            budget = db.scalar(
                select(ResidentCharge.amount)
                .where(
                    ResidentCharge.resident_id == resident.id,
                    ResidentCharge.charge_type == "Rent",
                )
                .order_by(
                    ResidentCharge.billing_year.desc(),
                    ResidentCharge.billing_month.desc(),
                    ResidentCharge.id.desc(),
                )
                .limit(1)
            )
        preferences: dict = {}
        if budget is not None:
            preferences["monthly_budget"] = Decimal(str(budget))
        if params.get("room_type"):
            preferences["preferred_room_type"] = params["room_type"]
        if building_id is not None:
            preferences["preferred_building_id"] = building_id
        # Matches the recommendations API: Residents search without a building restriction.
        result = _wrap(
            recommendations.recommend_beds,
            db,
            resident_id=resident.id,
            preferences=preferences,
            allowed_building_ids=None,
        )
        items = result.get("recommendations", [])[:page_size]
        return {
            "results": items,
            "result_count": len(result.get("recommendations", [])),
            "message": result.get("message"),
        }

    if intent == "unpaid_bills":
        page_result = _wrap(
            billing.list_charges,
            db,
            page=page,
            page_size=page_size,
            building_id=building_id,
            allowed_building_ids=scope,
            outstanding_only=True,
        )
        return {
            "results": [_charge_row(item) for item in page_result["items"]],
            "result_count": page_result["total"],
        }

    if intent == "building_occupancy":
        ids = [building_id] if building_id is not None else scope
        summary = _wrap(occupancy.get_occupancy_summary, db, building_ids=ids)
        return {"results": [{"summary": summary}], "result_count": 1}

    if intent == "maintenance_requests":
        reporter_id = None
        allowed = scope
        if user.role == UserRole.RESIDENT:
            reporter_id = _own_resident(db, user).id
            allowed = None
        page_result = _wrap(
            maintenance.list_requests,
            db,
            page=page,
            page_size=page_size,
            status=params.get("status"),
            building_id=building_id,
            reporter_id=reporter_id,
            allowed_building_ids=allowed,
        )
        items = [
            {
                "request_id": item["id"],
                "title": item["title"],
                "category": item["category"],
                "priority": item["priority"],
                "status": item["status"],
                "reporter_name": item["reporter_name"],
                "building_name": item["building_name"],
                "room_number": item["room_number"],
                "assignee_name": item["assignee_name"],
            }
            for item in page_result["items"]
        ]
        return {"results": items, "result_count": page_result["total"]}

    if intent == "my_rent":
        resident = _own_resident(db, user)
        statement = _wrap(
            billing.resident_statement,
            db,
            resident.id,
            billing_month=params["billing_month"],
            billing_year=params["billing_year"],
            page=page,
            page_size=min(page_size, 10),
        )
        return {
            "results": [
                {
                    "resident_name": statement["resident_name"],
                    "billing_month": statement["billing_month"],
                    "billing_year": statement["billing_year"],
                    "total_billed": str(statement["total_billed"]),
                    "total_completed_payments": str(statement["total_completed_payments"]),
                    "outstanding_balance": str(statement["outstanding_balance"]),
                    "charges": [_charge_row(c) for c in statement["charges"]["items"]],
                    "payments": [
                        {
                            "payment_id": p["id"],
                            "amount": str(p["amount"]),
                            "payment_date": p["payment_date"].isoformat() if p["payment_date"] else None,
                            "payment_method": p["payment_method"],
                            "status": p["status"],
                        }
                        for p in statement["payments"]["items"]
                    ],
                }
            ],
            "result_count": 1,
        }

    if intent == "payment_history":
        resident = _own_resident(db, user)
        page_result = _wrap(
            billing.list_payments,
            db,
            page=page,
            page_size=page_size,
            resident_id=resident.id,
        )
        items = [
            {
                "payment_id": item["id"],
                "amount": str(item["amount"]),
                "payment_date": item["payment_date"].isoformat() if item["payment_date"] else None,
                "payment_method": item["payment_method"],
                "reference_number": item["reference_number"],
                "status": item["status"],
            }
            for item in page_result["items"]
        ]
        return {"results": items, "result_count": page_result["total"]}

    raise AiOperationError("Unsupported read operation.", 400)


def _audit_operation(
    db: Session, user: User, intent: str, summary: str, building_id: int | None
) -> None:
    audit.record(
        db,
        user.id,
        "ai_operation",
        "ai_operation",
        None,
        f"AI operation '{intent}': {summary}"[:500],
        building_id=building_id,
    )
    db.commit()


def _execute_write(db: Session, user: User, intent: str, params: dict) -> dict:
    scope = _scope_building_ids(db, user)

    if intent == "create_building":
        if user.role != UserRole.ADMIN:
            raise AiOperationError("Only Admins can create buildings.", 403)
        building = _wrap(property_service.save, db, Building(**params))
        for number in range(1, params["total_floors"] + 1):
            _wrap(
                property_service.save,
                db,
                Floor(
                    building_id=building.id,
                    floor_number=number,
                    floor_name=f"Floor {number}",
                ),
            )
        _audit_operation(
            db, user, intent,
            f"Created building {building.name} with {params['total_floors']} floors",
            building.id,
        )
        return {
            "building_id": building.id,
            "name": building.name,
            "total_floors": building.total_floors,
        }

    if intent == "update_building":
        building = _wrap(property_service.get, db, Building, params["building_id"])
        if user.role == UserRole.ACCOMMODATION_MANAGER and building.id not in (scope or []):
            raise AiOperationError("Building not found in your authorized scope.", 404)
        values = {k: v for k, v in params.items() if k not in {"building_id", "building_name"}}
        updated = _wrap(property_service.update, db, Building, building.id, values)
        _audit_operation(db, user, intent, f"Updated building {updated.name}", building.id)
        return {
            "building_id": updated.id,
            "name": updated.name,
            "total_floors": updated.total_floors,
            "status": updated.status,
        }

    if intent == "create_room":
        values = dict(params)
        building_name = values.pop("building_name", None)
        floor_name = values.pop("floor_name", None)
        floor = db.get(Floor, values["floor_id"])
        building_id = (
            db.scalar(select(Floor.building_id).where(Floor.id == floor.id)) if floor else None
        )
        if user.role == UserRole.ACCOMMODATION_MANAGER and building_id not in (scope or []):
            raise AiOperationError("That building is not assigned to you.", 404)
        room = _wrap(property_service.add_room, db, values)
        _audit_operation(db, user, intent, f"Added room {room.room_number}", building_id)
        return {
            "room_id": room.id,
            "room_number": room.room_number,
            "beds": values["bed_numbers"],
            "building_name": building_name,
            "floor_name": floor_name,
        }

    if intent == "update_room":
        room = db.get(Room, params["room_id"])
        if room is None:
            raise AiOperationError("Room not found.", 404)
        _ensure_room_scope(db, user, room)
        values = {
            k: v for k, v in params.items()
            if k not in {"room_id", "room_label", "building_name"}
        }
        updated = _wrap(property_service.update, db, Room, room.id, values)
        building_id = db.scalar(select(Floor.building_id).where(Floor.id == updated.floor_id))
        _audit_operation(db, user, intent, f"Updated room {updated.room_number}", building_id)
        return {"room_id": updated.id, "room_number": updated.room_number, "changes": values}

    if intent == "add_beds":
        room = db.get(Room, params["room_id"])
        if room is None:
            raise AiOperationError("Room not found.", 404)
        _ensure_room_scope(db, user, room)
        created = []
        for number in params["bed_numbers"]:
            bed = _wrap(
                property_service.add_bed,
                db,
                {"room_id": room.id, "bed_number": number, "status": "Available"},
            )
            created.append({"bed_id": bed.id, "bed_number": bed.bed_number})
        building_id = db.scalar(select(Floor.building_id).where(Floor.id == room.floor_id))
        _audit_operation(
            db, user, intent, f"Added {len(created)} bed(s) to room {room.room_number}", building_id
        )
        return {"room_id": room.id, "room_number": room.room_number, "beds": created}

    if intent == "generate_bills":
        allowed = scope if user.role == UserRole.ADMIN else (scope or [])
        if params.get("building_id") is not None and allowed is not None and params["building_id"] not in allowed:
            raise AiOperationError("That building is not assigned to you.", 404)
        result = _wrap(
            billing.generate_rent_charges,
            db,
            billing_month=params["billing_month"],
            billing_year=params["billing_year"],
            building_id=params.get("building_id"),
            actor=user,
            allowed_building_ids=allowed,
        )
        _audit_operation(
            db, user, intent,
            f"Generated {result['created_count']} rent charge(s)",
            params.get("building_id"),
        )
        return {
            "billing_month": result["billing_month"],
            "billing_year": result["billing_year"],
            "created_count": result["created_count"],
            "skipped_count": result["skipped_count"],
            "failed_count": result["failed_count"],
            "errors": result["errors"][:10],
        }

    if intent == "allocate_bed":
        bed_building = _building_for_bed(db, params["bed_id"])
        if user.role == UserRole.ACCOMMODATION_MANAGER and bed_building not in (scope or []):
            raise AiOperationError("That bed is not in a building assigned to you.", 404)
        allocation = _wrap(
            allocations.create_allocation,
            db,
            {
                "resident_id": params["resident_id"],
                "bed_id": params["bed_id"],
                "check_in_date": date.fromisoformat(params["check_in_date"]),
                "expected_check_out_date": date.fromisoformat(params["expected_check_out_date"]),
                "allocation_notes": "Allocated via AI operations",
            },
            user.id,
        )
        _audit_operation(
            db, user, intent, f"Allocated bed to {params['resident_name']}", bed_building
        )
        return allocation

    if intent == "cancel_allocation":
        allocation_id = params["allocation_id"]
        allocation = db.get(Allocation, allocation_id)
        if allocation is None:
            raise AiOperationError("Allocation not found.", 404)
        _ensure_allocation_scope(db, user, allocation)
        building_id = _building_for_bed(db, allocation.bed_id)
        cancelled = _wrap(allocations.cancel_allocation, db, allocation_id)
        _audit_operation(db, user, intent, f"Cancelled allocation #{allocation_id}", building_id)
        return cancelled

    if intent == "request_transfer":
        resident = _own_resident(db, user)
        message = (
            f"{resident.user.full_name} requested a room transfer via AI operations. "
            f"Current location: {params['current_location']}. Target: {params['target']}. "
            f"Note: {params['note']}"
        )
        recipients = _staff_recipients(db, user.id)
        for recipient_id in recipients:
            add_notification(
                db,
                user_id=recipient_id,
                notification_type="allocation",
                title="Room transfer request",
                message=message[:500],
                related_entity_type="allocation",
                related_entity_id=None,
            )
        building_id = None
        profile_allocation = _active_allocation(db, resident.id)
        if profile_allocation is not None:
            building_id = _building_for_bed(db, profile_allocation.bed_id)
        _audit_operation(db, user, intent, message[:400], building_id)
        return {"notified": len(recipients), "request": params}

    if intent == "request_cancel_allocation":
        resident = _own_resident(db, user)
        message = (
            f"{resident.user.full_name} requested allocation cancellation via AI operations. "
            f"Allocation #{params['allocation_id'] or 'none'} at {params['location']}. "
            f"Note: {params['note']}"
        )
        recipients = _staff_recipients(db, user.id)
        for recipient_id in recipients:
            add_notification(
                db,
                user_id=recipient_id,
                notification_type="allocation",
                title="Allocation cancellation request",
                message=message[:500],
                related_entity_type="allocation",
                related_entity_id=params.get("allocation_id"),
            )
        building_id = None
        if params.get("allocation_id"):
            allocation = db.get(Allocation, params["allocation_id"])
            if allocation is not None:
                building_id = _building_for_bed(db, allocation.bed_id)
        _audit_operation(db, user, intent, message[:400], building_id)
        return {"notified": len(recipients), "request": params}

    if intent == "submit_maintenance":
        resident = _own_resident(db, user)
        allocation = _active_allocation(db, resident.id)
        if allocation is None:
            raise AiOperationError(
                "An active accommodation allocation is required to report maintenance.", 409
            )
        bed = db.get(Bed, allocation.bed_id)
        room = db.get(Room, bed.room_id) if bed else None
        floor = db.get(Floor, room.floor_id) if room else None
        if bed is None or room is None or floor is None:
            raise AiOperationError(
                "Your accommodation assignment is incomplete; contact accommodation staff.", 409
            )
        request = _wrap(
            maintenance.create_request,
            db,
            {
                "title": params["title"],
                "description": params["description"],
                "category": params["category"],
                "priority": params["priority"],
                "building_id": floor.building_id,
                "room_id": room.id,
                "bed_id": bed.id,
                "reported_by": resident.id,
            },
            user,
        )
        _audit_operation(
            db, user, intent, f"Submitted maintenance request '{request['title']}'", floor.building_id
        )
        return {
            "request_id": request["id"],
            "status": request["status"],
            "title": request["title"],
        }

    raise AiOperationError("Unsupported write operation.", 400)


def execute_command(
    db: Session, query: str, user: User, confirmed: bool, page: int, page_size: int
) -> dict:
    parsed = parse_command(db, query, user)
    if not parsed["supported"]:
        return {
            "status": "unsupported",
            "intent": parsed["intent"],
            "summary": "",
            "parameters": {},
            "message": parsed["message"],
            "results": [],
            "result_count": 0,
            "requires_confirmation": False,
            "original_query": query,
        }

    requires_confirmation = parsed["intent"] in WRITE_INTENTS
    if requires_confirmation and not confirmed:
        return {
            "status": "confirmation_required",
            "intent": parsed["intent"],
            "summary": parsed["summary"],
            "parameters": parsed["parameters"],
            "message": "Review the summary and confirm to apply this change.",
            "results": [],
            "result_count": 0,
            "requires_confirmation": True,
            "original_query": query,
        }

    if parsed["intent"] in WRITE_INTENTS:
        result = _execute_write(db, user, parsed["intent"], parsed["parameters"])
        return {
            "status": "completed",
            "intent": parsed["intent"],
            "summary": parsed["summary"],
            "parameters": parsed["parameters"],
            "message": f"Done. {parsed['summary']}",
            "results": [result] if isinstance(result, dict) else result,
            "result_count": 1,
            "requires_confirmation": False,
            "original_query": query,
        }

    read = _execute_read(db, user, parsed["intent"], parsed["parameters"], page, page_size)
    return {
        "status": "completed",
        "intent": parsed["intent"],
        "summary": parsed["summary"],
        "parameters": parsed["parameters"],
        "message": read.pop("message", None) or f"Done. {parsed['summary']}",
        "results": read["results"],
        "result_count": read["result_count"],
        "requires_confirmation": False,
        "original_query": query,
    }
