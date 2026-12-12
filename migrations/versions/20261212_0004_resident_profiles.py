"""Add resident profiles linked to existing user accounts."""

from collections.abc import Sequence
from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261212_0004"
down_revision: Union[str, None] = "20261212_0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "resident_profiles",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("employee_id", sa.String(length=50), nullable=False),
        sa.Column("phone_number", sa.String(length=30), nullable=False),
        sa.Column("department", sa.String(length=120), nullable=False),
        sa.Column("designation", sa.String(length=120), nullable=False),
        sa.Column("date_of_joining", sa.Date(), nullable=False),
        sa.Column("gender", sa.String(length=40), nullable=False),
        sa.Column("emergency_contact_name", sa.String(length=160), nullable=False),
        sa.Column("emergency_contact_number", sa.String(length=30), nullable=False),
        sa.Column("address", sa.String(length=500), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="Active", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "status IN ('Active', 'Inactive', 'On Leave')",
            name="ck_resident_profiles_status",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("employee_id", name="uq_resident_profiles_employee_id"),
        sa.UniqueConstraint("user_id", name="uq_resident_profiles_user_id"),
    )
    op.create_index("ix_resident_profiles_department", "resident_profiles", ["department"])
    op.create_index("ix_resident_profiles_status", "resident_profiles", ["status"])


def downgrade() -> None:
    op.drop_index("ix_resident_profiles_status", table_name="resident_profiles")
    op.drop_index("ix_resident_profiles_department", table_name="resident_profiles")
    op.drop_table("resident_profiles")
