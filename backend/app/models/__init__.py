"""SQLAlchemy model exports used by application code and Alembic metadata."""

from app.models.user import User, UserRole
from app.models.property import Building, Floor, Room, Bed
from app.models.resident import ResidentProfile
from app.models.allocation import Allocation

__all__ = ["User", "UserRole", "Building", "Floor", "Room", "Bed", "ResidentProfile", "Allocation"]
