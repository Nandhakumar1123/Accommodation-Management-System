from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class ResidentProfile(Base):
    __tablename__ = "resident_profiles"
    __table_args__ = (
        UniqueConstraint("user_id", name="uq_resident_profiles_user_id"),
        UniqueConstraint("employee_id", name="uq_resident_profiles_employee_id"),
        CheckConstraint("status IN ('Active', 'Inactive', 'On Leave')", name="ck_resident_profiles_status"),
        Index("ix_resident_profiles_department", "department"),
        Index("ix_resident_profiles_status", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    employee_id: Mapped[str] = mapped_column(String(50), nullable=False)
    phone_number: Mapped[str] = mapped_column(String(30), nullable=False)
    department: Mapped[str] = mapped_column(String(120), nullable=False)
    designation: Mapped[str] = mapped_column(String(120), nullable=False)
    date_of_joining: Mapped[date] = mapped_column(Date, nullable=False)
    gender: Mapped[str] = mapped_column(String(40), nullable=False)
    emergency_contact_name: Mapped[str] = mapped_column(String(160), nullable=False)
    emergency_contact_number: Mapped[str] = mapped_column(String(30), nullable=False)
    address: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="Active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    user: Mapped["User"] = relationship(back_populates="resident_profile")
