from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

RoomType = Literal["Single", "Double", "Triple", "Shared"]
ChargeType = Literal["Rent", "Electricity", "Water", "Maintenance", "Other"]
EntryType = Literal["Charge", "Deduction"]
PaymentMethod = Literal["Cash", "Bank Transfer", "Card", "UPI", "Other"]
PaymentStatus = Literal["Pending", "Completed", "Failed"]
PositiveMoney = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]


class RentConfigurationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    building_id: int = Field(gt=0)
    room_type: RoomType | None = None
    monthly_rent: PositiveMoney
    effective_from: date
    effective_until: date | None = None

    @model_validator(mode="after")
    def validate_dates(self):
        if self.effective_until is not None and self.effective_until < self.effective_from:
            raise ValueError("effective_until cannot be earlier than effective_from")
        return self


class RentConfigurationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    monthly_rent: PositiveMoney
    effective_from: date
    effective_until: date | None = None

    @model_validator(mode="after")
    def validate_dates(self):
        if self.effective_until is not None and self.effective_until < self.effective_from:
            raise ValueError("effective_until cannot be earlier than effective_from")
        return self


class RentConfigurationOut(BaseModel):
    id: int
    building_id: int
    building_name: str
    room_type: RoomType | None
    monthly_rent: Decimal
    effective_from: date
    effective_until: date | None
    is_active: bool
    created_by: int
    created_at: datetime
    updated_at: datetime


class RentConfigurationPage(BaseModel):
    items: list[RentConfigurationOut]
    total: int
    page: int
    page_size: int
    pages: int


class ResidentChargeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resident_id: int = Field(gt=0)
    allocation_id: int = Field(gt=0)
    charge_type: ChargeType
    entry_type: EntryType = "Charge"
    description: str | None = Field(default=None, max_length=2000)
    amount: PositiveMoney | None = None
    billing_month: int = Field(ge=1, le=12)
    billing_year: int = Field(ge=2000, le=9999)
    due_date: date | None = None

    @field_validator("description")
    @classmethod
    def trim_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("description cannot be blank")
        return value

    @model_validator(mode="after")
    def validate_charge_amount(self):
        if self.charge_type == "Rent":
            if self.entry_type != "Charge":
                raise ValueError("Rent cannot be entered as a deduction")
            if self.amount is not None:
                raise ValueError("Rent is calculated from the applicable rent configuration")
        elif self.amount is None:
            raise ValueError("amount is required for non-rent entries")
        return self


class ResidentChargeOut(BaseModel):
    id: int
    resident_id: int
    resident_name: str
    allocation_id: int
    charge_type: ChargeType
    entry_type: EntryType
    description: str
    amount: Decimal
    billing_month: int
    billing_year: int
    due_date: date
    status: Literal["Pending", "Partially Paid", "Paid", "Overdue"]
    amount_paid: Decimal
    outstanding_amount: Decimal
    rent_rate_snapshot: list[dict] | None
    created_by: int
    created_at: datetime
    updated_at: datetime


class ResidentChargePage(BaseModel):
    items: list[ResidentChargeOut]
    total: int
    page: int
    page_size: int
    pages: int


class PaymentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resident_id: int = Field(gt=0)
    charge_id: int | None = Field(default=None, gt=0)
    amount: PositiveMoney
    payment_date: date = Field(default_factory=date.today)
    payment_method: PaymentMethod
    reference_number: str | None = Field(default=None, max_length=100)
    status: PaymentStatus = "Completed"
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("reference_number")
    @classmethod
    def trim_reference(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @field_validator("notes")
    @classmethod
    def trim_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class PaymentAllocationOut(BaseModel):
    charge_id: int
    amount: Decimal


class PaymentOut(BaseModel):
    id: int
    resident_id: int
    resident_name: str
    amount: Decimal
    payment_date: date
    payment_method: PaymentMethod
    reference_number: str | None
    notes: str | None
    status: PaymentStatus
    allocations: list[PaymentAllocationOut]
    recorded_by: int
    created_at: datetime


class PaymentPage(BaseModel):
    items: list[PaymentOut]
    total: int
    page: int
    page_size: int
    pages: int


class ResidentStatement(BaseModel):
    resident_id: int
    resident_name: str
    employee_id: str
    billing_month: int | None
    billing_year: int | None
    charges: ResidentChargePage
    payments: PaymentPage
    total_billed: Decimal
    total_completed_payments: Decimal
    outstanding_balance: Decimal
    overdue_amount: Decimal


class BillingSummary(BaseModel):
    billing_month: int | None
    billing_year: int | None
    building_id: int | None
    total_billed: Decimal
    total_completed_payments: Decimal
    outstanding_balance: Decimal
    residents_with_balance: int
    overdue_amount: Decimal


class RentGenerationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    billing_month: int = Field(ge=1, le=12)
    billing_year: int = Field(ge=2000, le=9999)
    building_id: int | None = Field(default=None, gt=0)


class RentGenerationResult(BaseModel):
    billing_month: int
    billing_year: int
    created_count: int
    skipped_count: int
    failed_count: int
    charges: list[ResidentChargeOut]
    errors: list[str]


class BuildingBillingAssignmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    manager_id: int = Field(gt=0)
    building_id: int = Field(gt=0)


class BuildingBillingAssignmentOut(BaseModel):
    id: int
    manager_id: int
    manager_name: str
    manager_email: str
    building_id: int
    building_name: str
    assigned_by: int
    created_at: datetime


class BillingManagerOut(BaseModel):
    id: int
    full_name: str
    email: str
