from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class ResidentOnboardingAssignment(Base):
    """Explicit building scope for a resident account before its profile exists."""

    __tablename__ = "resident_onboarding_assignments"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_resident_onboarding_user"),
        Index("ix_resident_onboarding_building_user", "building_id", "user_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    building_id: Mapped[int] = mapped_column(ForeignKey("buildings.id", ondelete="RESTRICT"), nullable=False)
    assigned_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    user = relationship("User", foreign_keys=[user_id])
    building = relationship("Building")
    assigner = relationship("User", foreign_keys=[assigned_by])
