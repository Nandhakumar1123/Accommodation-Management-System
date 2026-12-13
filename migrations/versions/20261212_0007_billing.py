"""Add rent configuration, resident charges, and payment records."""

from collections.abc import Sequence
from typing import Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "20261212_0007"
down_revision: Union[str, None] = "20261212_0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "rent_configurations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("building_id", sa.Integer(), nullable=False),
        sa.Column("room_type", sa.String(length=20), nullable=True),
        sa.Column("monthly_rent", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_until", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("monthly_rent > 0", name="ck_rent_configurations_monthly_rent_positive"),
        sa.CheckConstraint(
            "effective_until IS NULL OR effective_until >= effective_from",
            name="ck_rent_configurations_effective_range",
        ),
        sa.ForeignKeyConstraint(["building_id"], ["buildings.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("building_id", "room_type", "effective_from", name="uq_rent_configurations_scope_start"),
    )
    op.create_index("ix_rent_configurations_building_id", "rent_configurations", ["building_id"])
    op.create_index(
        "ix_rent_configurations_building_scope",
        "rent_configurations",
        ["building_id", "room_type", "effective_from"],
    )

    op.create_table(
        "resident_charges",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("resident_id", sa.Integer(), nullable=False),
        sa.Column("allocation_id", sa.Integer(), nullable=False),
        sa.Column("charge_type", sa.String(length=20), nullable=False),
        sa.Column("entry_type", sa.String(length=20), server_default="Charge", nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("billing_month", sa.Integer(), nullable=False),
        sa.Column("billing_year", sa.Integer(), nullable=False),
        sa.Column("rent_rate_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_by", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "charge_type IN ('Rent', 'Electricity', 'Water', 'Maintenance', 'Other')",
            name="ck_resident_charges_type",
        ),
        sa.CheckConstraint("entry_type IN ('Charge', 'Deduction')", name="ck_resident_charges_entry_type"),
        sa.CheckConstraint("amount > 0", name="ck_resident_charges_amount_positive"),
        sa.CheckConstraint("billing_month BETWEEN 1 AND 12", name="ck_resident_charges_billing_month"),
        sa.CheckConstraint("billing_year BETWEEN 2000 AND 9999", name="ck_resident_charges_billing_year"),
        sa.ForeignKeyConstraint(["resident_id"], ["resident_profiles.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["allocation_id"], ["allocations.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ("resident_id", "allocation_id", "created_by"):
        op.create_index(f"ix_resident_charges_{column}", "resident_charges", [column])
    op.create_index("ix_resident_charges_period", "resident_charges", ["billing_year", "billing_month"])
    op.create_index(
        "ix_resident_charges_resident_period", "resident_charges", ["resident_id", "billing_year", "billing_month"]
    )
    op.create_index(
        "uq_resident_charges_monthly_rent",
        "resident_charges",
        ["resident_id", "billing_year", "billing_month"],
        unique=True,
        postgresql_where=sa.text("charge_type = 'Rent' AND entry_type = 'Charge'"),
    )

    op.create_table(
        "payments",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("resident_id", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("payment_date", sa.Date(), nullable=False),
        sa.Column("payment_method", sa.String(length=30), nullable=False),
        sa.Column("reference_number", sa.String(length=100), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="Completed", nullable=False),
        sa.Column("recorded_by", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("amount > 0", name="ck_payments_amount_positive"),
        sa.CheckConstraint(
            "payment_method IN ('Cash', 'Bank Transfer', 'Card', 'UPI', 'Other')",
            name="ck_payments_payment_method",
        ),
        sa.CheckConstraint("status IN ('Pending', 'Completed', 'Failed')", name="ck_payments_status"),
        sa.ForeignKeyConstraint(["resident_id"], ["resident_profiles.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["recorded_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("reference_number", name="uq_payments_reference_number"),
    )
    op.create_index("ix_payments_resident_id", "payments", ["resident_id"])
    op.create_index("ix_payments_recorded_by", "payments", ["recorded_by"])
    op.create_index("ix_payments_resident_date", "payments", ["resident_id", "payment_date"])
    op.create_index("ix_payments_status_date", "payments", ["status", "payment_date"])


def downgrade() -> None:
    op.drop_table("payments")
    op.drop_table("resident_charges")
    op.drop_table("rent_configurations")
