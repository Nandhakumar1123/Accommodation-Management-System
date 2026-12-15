import re
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ResidentStatus = Literal["Active", "Inactive", "On Leave"]
PHONE_PATTERN = re.compile(r"^\+?[0-9][0-9\s().-]{6,24}$")


class ResidentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: str = Field(min_length=1, max_length=50)
    phone_number: str = Field(min_length=7, max_length=30)
    department: str = Field(min_length=1, max_length=120)
    designation: str = Field(min_length=1, max_length=120)
    date_of_joining: date
    gender: str = Field(min_length=1, max_length=40)
    emergency_contact_name: str = Field(min_length=1, max_length=160)
    emergency_contact_number: str = Field(min_length=7, max_length=30)
    address: str = Field(min_length=1, max_length=500)

    @field_validator("employee_id", "department", "designation", "gender", "emergency_contact_name", "address")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank")
        return value

    @field_validator("phone_number", "emergency_contact_number")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        value = value.strip()
        if not PHONE_PATTERN.fullmatch(value):
            raise ValueError("Enter a valid phone number")
        return value

    @field_validator("date_of_joining")
    @classmethod
    def validate_join_date(cls, value: date) -> date:
        if value > date.today():
            raise ValueError("Date of joining cannot be in the future")
        return value


class ResidentCreate(ResidentInput):
    user_id: int = Field(gt=0)
    building_id: int | None = Field(default=None, gt=0)


class ResidentOnboardingAssignmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: int = Field(gt=0)
    building_id: int = Field(gt=0)


class ResidentOnboardingAssignmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    user_id: int
    building_id: int
    assigned_by: int
    created_at: datetime


class ResidentUpdate(ResidentInput):
    pass


class ResidentStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: ResidentStatus


class ResidentUserSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    full_name: str


class ResidentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    user_id: int
    user: ResidentUserSummary
    employee_id: str
    phone_number: str
    department: str
    designation: str
    date_of_joining: date
    gender: str
    emergency_contact_name: str
    emergency_contact_number: str
    address: str
    status: ResidentStatus
    created_at: datetime
    updated_at: datetime


class ResidentPage(BaseModel):
    items: list[ResidentOut]
    total: int
    page: int
    page_size: int
    pages: int
