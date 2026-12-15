"""SQLAlchemy model exports used by application code and Alembic metadata."""

from app.models.user import User, UserRole
from app.models.property import Building, Floor, Room, Bed
from app.models.resident import ResidentProfile
from app.models.allocation import Allocation
from app.models.maintenance import MaintenanceRequest, MaintenanceEvent
from app.models.billing import (
    BuildingBillingAssignment,
    Payment,
    PaymentAllocation,
    RentConfiguration,
    ResidentCharge,
)
from app.models.notification import Notification
from app.models.audit_log import AuditLog
from app.models.resident_onboarding import ResidentOnboardingAssignment

__all__ = [
    "User", "UserRole", "Building", "Floor", "Room", "Bed", "ResidentProfile", "Allocation",
    "MaintenanceRequest", "MaintenanceEvent", "RentConfiguration", "ResidentCharge", "Payment",
    "PaymentAllocation", "BuildingBillingAssignment",
    "Notification",
    "ResidentOnboardingAssignment",
]
