from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field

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

class RoomCreate(PropertySchema):
    floor_id: int
    room_number: str = Field(min_length=1, max_length=40)
    room_type: str
    capacity: int = Field(gt=0)
    amenities: list[str] = []
    gender_policy: str
    status: str = "Available"

class RoomUpdate(PropertySchema):
    room_number: str | None = Field(default=None, min_length=1, max_length=40)
    room_type: str | None = None
    capacity: int | None = Field(default=None, gt=0)
    amenities: list[str] | None = None
    gender_policy: str | None = None
    status: str | None = None

class RoomOut(RoomCreate):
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
