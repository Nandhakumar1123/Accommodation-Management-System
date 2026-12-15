from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SearchIntent = Literal[
    "available_beds",
    "building_occupancy",
    "residents",
    "maintenance_requests",
    "outstanding_billing",
    "unsupported",
]
RoomType = Literal["Single", "Double", "Triple", "Shared"]
GenderPreference = Literal["Male", "Female"]
MaintenanceStatus = Literal["Open", "Assigned", "In Progress", "Resolved", "Closed"]
BillingStatus = Literal[
    "unpaid", "Pending", "Partially Paid", "Paid", "Overdue", "Completed", "Failed"
]
ResidentStatus = Literal["Active", "Inactive", "On Leave"]
AllocationStatus = Literal["Active", "Completed", "Cancelled"]
ChargeType = Literal["Rent", "Electricity", "Water", "Maintenance", "Other"]
DateComparison = Literal["gt", "gte", "lt", "lte"]
OccupancyScope = Literal["building", "room"]
BillingRecordType = Literal["charge", "payment"]


class SearchFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    building_name: str | None = Field(default=None, max_length=160)
    room_type: RoomType | None = None
    bed_availability: Literal["Available", "Occupied"] | None = None
    gender_preference: GenderPreference | None = None
    rent_limit: Decimal | None = None
    occupancy_percentage: int | None = Field(default=None, ge=0, le=100)
    occupancy_comparison: DateComparison | None = None
    occupancy_scope: OccupancyScope | None = None
    highest_occupancy: bool = False
    maintenance_status: MaintenanceStatus | None = None
    billing_status: BillingStatus | None = None
    billing_record_type: BillingRecordType | None = None
    charge_type: ChargeType | None = None
    resident_status: ResidentStatus | None = None
    allocation_status: AllocationStatus | None = None
    assigned_manager: str | None = Field(default=None, max_length=200)
    date_from: date | None = None
    date_to: date | None = None

    @field_validator("rent_limit")
    @classmethod
    def validate_rent_limit(cls, value: Decimal | None) -> Decimal | None:
        if value is not None and (
            not value.is_finite()
            or value <= 0
            or value > Decimal("9999999999.99")
        ):
            raise ValueError("rent_limit must be a positive amount within the supported currency range")
        return value

    @field_validator("building_name", "assigned_manager")
    @classmethod
    def trim_search_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @model_validator(mode="after")
    def validate_date_range(self):
        if self.date_from and self.date_to and self.date_to < self.date_from:
            raise ValueError("date_to cannot be earlier than date_from")
        return self


class NaturalLanguageSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=3, max_length=500)
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)

    @field_validator("query")
    @classmethod
    def trim_query(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 3:
            raise ValueError("query must contain at least 3 non-whitespace characters")
        return value


class NaturalLanguageSearchResponse(BaseModel):
    original_query: str
    intent: SearchIntent
    filters: SearchFilters
    explanation: str
    results: list[dict]
    result_count: int
    results_returned: int
    page: int
    page_size: int
    pages: int
