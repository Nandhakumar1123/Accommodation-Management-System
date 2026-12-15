from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


RoomType = Literal["Single", "Double", "Triple", "Shared"]


class BedRecommendationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resident_id: int = Field(gt=0)
    preferred_building_id: int | None = Field(default=None, gt=0)
    preferred_room_type: RoomType | None = None
    monthly_budget: Decimal | None = None
    preferred_amenities: list[str] = Field(default_factory=list, max_length=20)
    check_in_date: date = Field(default_factory=date.today)

    @field_validator("preferred_amenities")
    @classmethod
    def clean_amenities(cls, values: list[str]) -> list[str]:
        cleaned = [item.strip() for item in values]
        if any(not item or len(item) > 80 for item in cleaned):
            raise ValueError("Amenities must contain 1 to 80 non-whitespace characters")
        if len({item.casefold() for item in cleaned}) != len(cleaned):
            raise ValueError("Preferred amenities must be unique")
        return cleaned

    @field_validator("monthly_budget")
    @classmethod
    def validate_budget(cls, value: Decimal | None) -> Decimal | None:
        if value is None:
            return None
        if not value.is_finite() or value <= 0:
            raise ValueError("monthly_budget must be a finite amount greater than zero")
        if max(-value.as_tuple().exponent, 0) > 2 or value >= Decimal("10000000000"):
            raise ValueError("monthly_budget must fit a 12-digit, 2-decimal currency amount")
        return value

    @model_validator(mode="after")
    def check_check_in_date(self):
        if self.check_in_date < date.today():
            raise ValueError("check_in_date cannot be in the past")
        return self


class RecommendationScoreComponent(BaseModel):
    criterion: str
    points_awarded: int
    points_possible: int
    explanation: str


class BedRecommendation(BaseModel):
    bed_id: int
    bed_number: str
    building_id: int
    building_name: str
    floor_id: int
    floor_name: str
    floor_number: int
    room_id: int
    room_number: str
    room_type: RoomType
    capacity: int
    occupied_beds: int
    monthly_rent: Decimal | None
    score: int = Field(ge=0, le=100)
    explanation: list[str]
    preference_mismatches: list[str]
    score_breakdown: list[RecommendationScoreComponent]


class BedRecommendationResponse(BaseModel):
    resident_id: int
    check_in_date: date
    recommendations: list[BedRecommendation]
    message: str | None = None


class RecommendationResidentOut(BaseModel):
    id: int
    employee_id: str
    full_name: str
