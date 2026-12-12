from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

AllocationStatus = Literal["Active", "Completed", "Cancelled"]


class AllocationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resident_id: int = Field(gt=0)
    bed_id: int = Field(gt=0)
    check_in_date: date
    expected_check_out_date: date
    allocation_notes: str | None = Field(default=None, max_length=5000)

    @model_validator(mode="after")
    def validate_dates(self):
        if self.expected_check_out_date < self.check_in_date:
            raise ValueError("Expected check-out cannot be earlier than check-in")
        return self


class AllocationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_check_out_date: date | None = None
    allocation_notes: str | None = Field(default=None, max_length=5000)

    @model_validator(mode="after")
    def require_change(self):
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided")
        return self


class CheckoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    actual_check_out_date: date = Field(default_factory=date.today)
    allocation_notes: str | None = Field(default=None, max_length=5000)


class TransferRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    new_bed_id: int = Field(gt=0)
    check_in_date: date = Field(default_factory=date.today)
    expected_check_out_date: date
    allocation_notes: str | None = Field(default=None, max_length=5000)

    @model_validator(mode="after")
    def validate_dates(self):
        if self.expected_check_out_date < self.check_in_date:
            raise ValueError("Expected check-out cannot be earlier than check-in")
        return self


class AllocationOut(BaseModel):
    id: int
    resident_id: int
    resident_name: str
    employee_id: str
    bed_id: int
    building_name: str
    floor_name: str
    room_number: str
    bed_number: str
    check_in_date: date
    expected_check_out_date: date
    actual_check_out_date: date | None
    status: AllocationStatus
    allocation_notes: str | None
    allocated_by: int
    allocated_by_name: str
    transferred_from_id: int | None
    created_at: datetime
    updated_at: datetime


class AllocationPage(BaseModel):
    items: list[AllocationOut]
    total: int
    page: int
    page_size: int
    pages: int


class AvailableBedOut(BaseModel):
    bed_id: int
    bed_number: str
    room_id: int
    room_number: str
    room_type: str
    floor_id: int
    floor_name: str
    building_id: int
    building_name: str
    capacity: int
