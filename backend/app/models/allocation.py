from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class Allocation(Base):
    __tablename__ = "allocations"
    __table_args__ = (
        CheckConstraint("status IN ('Active', 'Completed', 'Cancelled')", name="ck_allocations_status"),
        CheckConstraint(
            "expected_check_out_date >= check_in_date",
            name="ck_allocations_expected_checkout_after_checkin",
        ),
        CheckConstraint(
            "actual_check_out_date IS NULL OR actual_check_out_date >= check_in_date",
            name="ck_allocations_actual_checkout_after_checkin",
        ),
        Index(
            "uq_allocations_active_bed",
            "bed_id",
            unique=True,
            postgresql_where=text("status = 'Active'"),
            sqlite_where=text("status = 'Active'"),
        ),
        Index(
            "uq_allocations_active_resident",
            "resident_id",
            unique=True,
            postgresql_where=text("status = 'Active'"),
            sqlite_where=text("status = 'Active'"),
        ),
        Index("ix_allocations_status", "status"),
        Index("ix_allocations_check_in_date", "check_in_date"),
        Index("ix_allocations_expected_check_out_date", "expected_check_out_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    resident_id: Mapped[int] = mapped_column(
        ForeignKey("resident_profiles.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    bed_id: Mapped[int] = mapped_column(
        ForeignKey("beds.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    check_in_date: Mapped[date] = mapped_column(Date, nullable=False)
    expected_check_out_date: Mapped[date] = mapped_column(Date, nullable=False)
    actual_check_out_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="Active", server_default="Active")
    allocation_notes: Mapped[str | None] = mapped_column(Text)
    allocated_by: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    transferred_from_id: Mapped[int | None] = mapped_column(
        ForeignKey("allocations.id", ondelete="RESTRICT"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    resident = relationship("ResidentProfile")
    bed = relationship("Bed")
    allocator = relationship("User", foreign_keys=[allocated_by])
    transferred_from = relationship(
        "Allocation", remote_side=[id], foreign_keys=[transferred_from_id]
    )
