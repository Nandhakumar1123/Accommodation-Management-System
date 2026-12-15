"""Add explicit billing access assignments for accommodation managers."""

from collections.abc import Sequence
from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261213_0009"
down_revision: Union[str, None] = "20261213_0008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE resident_charges "
            "SET due_date = (make_date(billing_year, billing_month, 1) + INTERVAL '1 month - 1 day')::date "
            "WHERE due_date IS NULL"
        )
    )
    op.create_table(
        "building_billing_assignments",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("manager_id", sa.Integer(), nullable=False),
        sa.Column("building_id", sa.Integer(), nullable=False),
        sa.Column("assigned_by", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["manager_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["building_id"], ["buildings.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["assigned_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("manager_id", "building_id", name="uq_building_billing_assignments_manager_building"),
    )
    op.create_index("ix_building_billing_assignments_manager_id", "building_billing_assignments", ["manager_id"])
    op.create_index("ix_building_billing_assignments_building_id", "building_billing_assignments", ["building_id"])
    op.create_index("ix_building_billing_assignments_assigned_by", "building_billing_assignments", ["assigned_by"])


def downgrade() -> None:
    op.drop_table("building_billing_assignments")
