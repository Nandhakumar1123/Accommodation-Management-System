"""Create allocation history with partial unique active allocation indexes."""

from collections.abc import Sequence
from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261212_0005"
down_revision: Union[str, None] = "20261212_0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "allocations",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("resident_id", sa.Integer(), nullable=False),
        sa.Column("bed_id", sa.Integer(), nullable=False),
        sa.Column("check_in_date", sa.Date(), nullable=False),
        sa.Column("expected_check_out_date", sa.Date(), nullable=False),
        sa.Column("actual_check_out_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(length=20), server_default="Active", nullable=False),
        sa.Column("allocation_notes", sa.Text(), nullable=True),
        sa.Column("allocated_by", sa.Integer(), nullable=False),
        sa.Column("transferred_from_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status IN ('Active', 'Completed', 'Cancelled')", name="ck_allocations_status"),
        sa.CheckConstraint(
            "expected_check_out_date >= check_in_date",
            name="ck_allocations_expected_checkout_after_checkin",
        ),
        sa.CheckConstraint(
            "actual_check_out_date IS NULL OR actual_check_out_date >= check_in_date",
            name="ck_allocations_actual_checkout_after_checkin",
        ),
        sa.ForeignKeyConstraint(["resident_id"], ["resident_profiles.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["bed_id"], ["beds.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["allocated_by"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["transferred_from_id"], ["allocations.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_allocations_resident_id", "allocations", ["resident_id"])
    op.create_index("ix_allocations_bed_id", "allocations", ["bed_id"])
    op.create_index("ix_allocations_allocated_by", "allocations", ["allocated_by"])
    op.create_index("ix_allocations_transferred_from_id", "allocations", ["transferred_from_id"])
    op.create_index("ix_allocations_status", "allocations", ["status"])
    op.create_index("ix_allocations_check_in_date", "allocations", ["check_in_date"])
    op.create_index("ix_allocations_expected_check_out_date", "allocations", ["expected_check_out_date"])
    op.create_index(
        "uq_allocations_active_bed",
        "allocations",
        ["bed_id"],
        unique=True,
        postgresql_where=sa.text("status = 'Active'"),
        sqlite_where=sa.text("status = 'Active'"),
    )
    op.create_index(
        "uq_allocations_active_resident",
        "allocations",
        ["resident_id"],
        unique=True,
        postgresql_where=sa.text("status = 'Active'"),
        sqlite_where=sa.text("status = 'Active'"),
    )


def downgrade() -> None:
    op.drop_table("allocations")
