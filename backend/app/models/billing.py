from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import JSON

from app.database.base import Base


class RentConfiguration(Base):
    __tablename__ = "rent_configurations"
    __table_args__ = (
        CheckConstraint("monthly_rent > 0", name="ck_rent_configurations_monthly_rent_positive"),
        CheckConstraint(
            "effective_until IS NULL OR effective_until >= effective_from",
            name="ck_rent_configurations_effective_range",
        ),
        UniqueConstraint(
            "building_id", "room_type", "effective_from", name="uq_rent_configurations_scope_start"
        ),
        Index("ix_rent_configurations_building_scope", "building_id", "room_type", "effective_from"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    building_id: Mapped[int] = mapped_column(
        ForeignKey("buildings.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    # NULL applies to room types without a more specific rate.
    room_type: Mapped[str | None] = mapped_column(String(20))
    monthly_rent: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_until: Mapped[date | None] = mapped_column(Date)
    is_active: Mapped[bool] = mapped_column(default=True, server_default=text("true"), nullable=False)
    created_by: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    building = relationship("Building")
    creator = relationship("User", foreign_keys=[created_by])


class ResidentCharge(Base):
    __tablename__ = "resident_charges"
    __table_args__ = (
        CheckConstraint(
            "charge_type IN ('Rent', 'Electricity', 'Water', 'Maintenance', 'Other')",
            name="ck_resident_charges_type",
        ),
        CheckConstraint("entry_type IN ('Charge', 'Deduction')", name="ck_resident_charges_entry_type"),
        CheckConstraint("amount > 0", name="ck_resident_charges_amount_positive"),
        CheckConstraint("billing_month BETWEEN 1 AND 12", name="ck_resident_charges_billing_month"),
        CheckConstraint("billing_year BETWEEN 2000 AND 9999", name="ck_resident_charges_billing_year"),
        CheckConstraint(
            "status IN ('Pending', 'Partially Paid', 'Paid', 'Overdue')",
            name="ck_resident_charges_status",
        ),
        Index(
            "uq_resident_charges_monthly_rent",
            "allocation_id",
            "billing_year",
            "billing_month",
            unique=True,
            postgresql_where=text("charge_type = 'Rent' AND entry_type = 'Charge'"),
            sqlite_where=text("charge_type = 'Rent' AND entry_type = 'Charge'"),
        ),
        Index("ix_resident_charges_period", "billing_year", "billing_month"),
        Index("ix_resident_charges_resident_period", "resident_id", "billing_year", "billing_month"),
        Index("ix_resident_charges_due_status", "due_date", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    resident_id: Mapped[int] = mapped_column(
        ForeignKey("resident_profiles.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    allocation_id: Mapped[int] = mapped_column(
        ForeignKey("allocations.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    charge_type: Mapped[str] = mapped_column(String(20), nullable=False)
    entry_type: Mapped[str] = mapped_column(String(20), nullable=False, default="Charge", server_default="Charge")
    description: Mapped[str] = mapped_column(Text, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    billing_month: Mapped[int] = mapped_column(Integer, nullable=False)
    billing_year: Mapped[int] = mapped_column(Integer, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="Pending", server_default="Pending")
    rent_rate_snapshot: Mapped[list | None] = mapped_column(JSON().with_variant(JSONB(), "postgresql"))
    created_by: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    resident = relationship("ResidentProfile")
    allocation = relationship("Allocation")
    creator = relationship("User", foreign_keys=[created_by])
    payment_allocations = relationship("PaymentAllocation", back_populates="charge")


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_payments_amount_positive"),
        CheckConstraint(
            "payment_method IN ('Cash', 'Bank Transfer', 'Card', 'UPI', 'Other')",
            name="ck_payments_payment_method",
        ),
        CheckConstraint("status IN ('Pending', 'Completed', 'Failed')", name="ck_payments_status"),
        UniqueConstraint("reference_number", name="uq_payments_reference_number"),
        Index("ix_payments_resident_date", "resident_id", "payment_date"),
        Index("ix_payments_status_date", "status", "payment_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    resident_id: Mapped[int] = mapped_column(
        ForeignKey("resident_profiles.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    payment_date: Mapped[date] = mapped_column(Date, nullable=False)
    payment_method: Mapped[str] = mapped_column(String(30), nullable=False)
    reference_number: Mapped[str | None] = mapped_column(String(100))
    notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="Completed", server_default="Completed")
    recorded_by: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    resident = relationship("ResidentProfile")
    recorder = relationship("User", foreign_keys=[recorded_by])
    allocations = relationship("PaymentAllocation", back_populates="payment", cascade="all, delete-orphan")


class PaymentAllocation(Base):
    __tablename__ = "payment_allocations"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_payment_allocations_amount_positive"),
        UniqueConstraint("payment_id", "charge_id", name="uq_payment_allocations_payment_charge"),
        Index("ix_payment_allocations_charge_id", "charge_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    payment_id: Mapped[int] = mapped_column(
        ForeignKey("payments.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    charge_id: Mapped[int] = mapped_column(
        ForeignKey("resident_charges.id", ondelete="RESTRICT"), nullable=False
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    payment = relationship("Payment", back_populates="allocations")
    charge = relationship("ResidentCharge", back_populates="payment_allocations")


class BuildingBillingAssignment(Base):
    __tablename__ = "building_billing_assignments"
    __table_args__ = (
        UniqueConstraint("manager_id", "building_id", name="uq_building_billing_assignments_manager_building"),
        Index("ix_building_billing_assignments_building_id", "building_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    manager_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    building_id: Mapped[int] = mapped_column(
        ForeignKey("buildings.id", ondelete="RESTRICT"), nullable=False
    )
    assigned_by: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    manager = relationship("User", foreign_keys=[manager_id])
    building = relationship("Building")
    assigner = relationship("User", foreign_keys=[assigned_by])
