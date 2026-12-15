from typing import Any, Literal

from pydantic import BaseModel


class OccupancyReport(BaseModel):
    filters: dict[str, Any]
    summary: dict[str, Any]
    historical: list[dict[str, Any]]
    buildings: list[dict[str, Any]]


class ResidentReport(BaseModel):
    filters: dict[str, Any]
    summary: dict[str, Any]
    residents: list[dict[str, Any]]
    allocations: list[dict[str, Any]]


class FinancialReport(BaseModel):
    filters: dict[str, Any]
    summary: dict[str, Any]
    charges: list[dict[str, Any]]
    payments: list[dict[str, Any]]
    property_revenue: list[dict[str, Any]]
    monthly_rent_collections: list[dict[str, Any]]


class MaintenanceReport(BaseModel):
    filters: dict[str, Any]
    summary: dict[str, Any]
    requests: list[dict[str, Any]]
    by_building: list[dict[str, Any]]
    by_category: list[dict[str, Any]]
    monthly_trend: list[dict[str, Any]]


ReportType = Literal["occupancy", "residents", "financial", "maintenance"]
