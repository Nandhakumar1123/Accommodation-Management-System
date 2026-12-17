from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MaintenanceCategory = Literal["Electrical", "Plumbing", "Cleaning", "Furniture", "Internet", "Other"]
MaintenancePriority = Literal["Low", "Medium", "High", "Urgent"]
MaintenanceStatus = Literal["Open", "Assigned", "In Progress", "Resolved", "Closed"]
MaintenanceEventType = Literal["Created", "Details Updated", "Assigned", "Status Changed"]


class MaintenanceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=5, max_length=10000)
    category: MaintenanceCategory
    priority: MaintenancePriority = "Medium"
    building_id: int = Field(gt=0)
    room_id: int | None = Field(default=None, gt=0)
    bed_id: int | None = Field(default=None, gt=0)
    reported_by: int | None = Field(default=None, gt=0)

    @field_validator("title", "description")
    @classmethod
    def trim_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank")
        return value


class MaintenanceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = Field(default=None, min_length=5, max_length=10000)
    category: MaintenanceCategory | None = None
    priority: MaintenancePriority | None = None
    building_id: int | None = Field(default=None, gt=0)
    room_id: int | None = Field(default=None, gt=0)
    bed_id: int | None = Field(default=None, gt=0)

    @field_validator("title", "description")
    @classmethod
    def trim_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank")
        return value

    @model_validator(mode="after")
    def require_change(self):
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided")
        return self


class MaintenanceAssign(BaseModel):
    model_config = ConfigDict(extra="forbid")
    assigned_to: int = Field(gt=0)
    notes: str | None = Field(default=None, max_length=5000)


class MaintenanceStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: MaintenanceStatus
    resolution_notes: str | None = Field(default=None, max_length=10000)

    @field_validator("resolution_notes")
    @classmethod
    def trim_notes(cls, value: str | None) -> str | None:
        return value.strip() if value and value.strip() else None


class MaintenanceEventOut(BaseModel):
    id: int
    changed_by: int
    actor_name: str
    event_type: MaintenanceEventType
    old_status: str | None
    new_status: str | None
    notes: str | None
    created_at: datetime


class MaintenanceOut(BaseModel):
    id: int
    title: str
    description: str
    category: MaintenanceCategory
    priority: MaintenancePriority
    status: MaintenanceStatus
    reported_by: int
    reporter_name: str
    building_id: int
    building_name: str
    floor_name: str | None
    room_id: int | None
    room_number: str | None
    bed_id: int | None
    bed_number: str | None
    assigned_to: int | None
    assignee_name: str | None
    resolution_notes: str | None
    reported_at: datetime
    assigned_at: datetime | None
    resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime
    history: list[MaintenanceEventOut] = Field(default_factory=list)


class MaintenancePage(BaseModel):
    items: list[MaintenanceOut]
    total: int
    page: int
    page_size: int
    pages: int


class RoomMaintenanceRequestOut(BaseModel):
    id: int
    title: str
    description: str
    priority: MaintenancePriority
    status: Literal["Open", "Assigned", "In Progress"]
    created_at: datetime
    assigned_to: int | None
    assigned_staff_name: str | None


class RoomMaintenanceOverviewItemOut(BaseModel):
    room_id: int
    building_id: int
    building_name: str
    floor_number: int
    room_number: str
    room_status: str
    unresolved_request_count: int
    highest_unresolved_priority: MaintenancePriority
    maintenance_status: Literal["Open", "Assigned", "In Progress"]
    requests: list[RoomMaintenanceRequestOut]


class RoomMaintenanceOverviewPage(BaseModel):
    items: list[RoomMaintenanceOverviewItemOut]
    total: int
    page: int
    page_size: int
    pages: int
