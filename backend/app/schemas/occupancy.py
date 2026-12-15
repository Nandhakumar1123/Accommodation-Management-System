from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict


class OccupancyPropertySummary(BaseModel):
    building_id: int
    building_name: str
    total_bed_capacity: int
    occupied_beds: int
    available_beds: int
    unavailable_beds: int
    occupancy_percentage: float


class OccupancySummary(BaseModel):
    as_of_date: date
    total_bed_capacity: int
    currently_occupied_beds: int
    available_beds: int
    unavailable_beds: int
    occupancy_percentage: float
    properties: list[OccupancyPropertySummary]


class HistoricalOccupancyPoint(BaseModel):
    month: str
    snapshot_date: date
    total_bed_capacity: int
    occupied_beds: int
    occupancy_percentage: float
    kind: Literal["actual"] = "actual"


class ForecastOccupancyPoint(BaseModel):
    month: str
    total_bed_capacity: int
    estimated_occupied_beds: float | None
    occupancy_percentage: float | None
    kind: Literal["predicted"] = "predicted"
    method: str


class PropertyOccupancyComparison(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    building_id: int
    building_name: str
    total_bed_capacity: int
    occupied_beds: int
    available_beds: int
    unavailable_beds: int
    occupancy_percentage: float
    historical: list[HistoricalOccupancyPoint]
    forecast: list[ForecastOccupancyPoint]


class OccupancyForecast(BaseModel):
    history_start: date
    history_end: date
    forecast_method: str
    historical: list[HistoricalOccupancyPoint]
    forecast: list[ForecastOccupancyPoint]
    property_comparisons: list[PropertyOccupancyComparison]
