from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

class PropertySchema(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

class BuildingCreate(PropertySchema):
    name: str = Field(min_length=1, max_length=160)
    building_code: str = Field(min_length=1, max_length=40)
    address: str = Field(min_length=1, max_length=500)
    total_floors: int = Field(gt=0)
    status: str = "Active"

class BuildingUpdate(PropertySchema):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    building_code: str | None = Field(default=None, min_length=1, max_length=40)
    address: str | None = Field(default=None, min_length=1, max_length=500)
    total_floors: int | None = Field(default=None, gt=0)
    status: str | None = None

class BuildingOut(BuildingCreate):
    id: int
    created_at: datetime
    updated_at: datetime

class FloorCreate(PropertySchema):
    building_id: int
    floor_number: int = Field(ge=0)
    floor_name: str = Field(min_length=1, max_length=100)

class FloorUpdate(PropertySchema):
    floor_number: int | None = Field(default=None, ge=0)
    floor_name: str | None = Field(default=None, min_length=1, max_length=100)

class FloorOut(FloorCreate):
    id: int
    created_at: datetime

class RoomFields(PropertySchema):
    floor_id: int
    room_number: str = Field(min_length=1, max_length=40)
    room_type: str
    capacity: int = Field(ge=2, le=4)
    amenities: list[str] = Field(default_factory=list)
    gender_policy: str
    status: str = "Available"

class RoomCreate(RoomFields):
    bed_numbers: list[str] = Field(min_length=2, max_length=4)

    @field_validator("bed_numbers")
    @classmethod
    def normalize_bed_numbers(cls, values: list[str]) -> list[str]:
        normalized = [value.strip() for value in values]
        if any(not value for value in normalized):
            raise ValueError("Bed numbers cannot be blank")
        if len(set(normalized)) != len(normalized):
            raise ValueError("Initial bed numbers must be unique")
        return normalized

    @model_validator(mode="after")
    def initial_beds_fit_capacity(self):
        if len(self.bed_numbers) > self.capacity:
            raise ValueError("Initial bed count cannot exceed room capacity")
        return self

class RoomUpdate(PropertySchema):
    room_number: str | None = Field(default=None, min_length=1, max_length=40)
    room_type: str | None = None
    capacity: int | None = Field(default=None, ge=2, le=4)
    amenities: list[str] | None = None
    gender_policy: str | None = None
    status: str | None = None

class RoomOut(RoomFields):
    id: int
    created_at: datetime
    updated_at: datetime

class BedCreate(PropertySchema):
    room_id: int
    bed_number: str = Field(min_length=1, max_length=40)
    status: str = "Available"

class BedUpdate(PropertySchema):
    bed_number: str | None = Field(default=None, min_length=1, max_length=40)
    status: str | None = None

class BedOut(BedCreate):
    id: int
    created_at: datetime
    updated_at: datetime
