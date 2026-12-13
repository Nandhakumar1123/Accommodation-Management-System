"""Add maintenance requests and immutable request history events."""

from collections.abc import Sequence
from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261212_0006"
down_revision: Union[str, None] = "20261212_0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_table(
        "maintenance_requests",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("category", sa.String(length=30), nullable=False),
        sa.Column("priority", sa.String(length=20), server_default="Medium", nullable=False),
        sa.Column("status", sa.String(length=20), server_default="Open", nullable=False),
        sa.Column("reported_by", sa.Integer(), nullable=False),
        sa.Column("building_id", sa.Integer(), nullable=False),
        sa.Column("room_id", sa.Integer(), nullable=True),
        sa.Column("bed_id", sa.Integer(), nullable=True),
        sa.Column("assigned_to", sa.Integer(), nullable=True),
        sa.Column("resolution_notes", sa.Text(), nullable=True),
        sa.Column("reported_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "category IN ('Electrical', 'Plumbing', 'Cleaning', 'Furniture', 'Internet', 'Other')",
            name="ck_maintenance_requests_category",
        ),
        sa.CheckConstraint(
            "priority IN ('Low', 'Medium', 'High', 'Urgent')",
            name="ck_maintenance_requests_priority",
        ),
        sa.CheckConstraint(
            "status IN ('Open', 'Assigned', 'In Progress', 'Resolved', 'Closed')",
            name="ck_maintenance_requests_status",
        ),
        sa.ForeignKeyConstraint(["reported_by"], ["resident_profiles.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["building_id"], ["buildings.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["room_id"], ["rooms.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["bed_id"], ["beds.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["assigned_to"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ("category", "priority", "status", "reported_by", "building_id", "room_id", "bed_id", "assigned_to", "reported_at"):
        op.create_index(f"ix_maintenance_requests_{column}", "maintenance_requests", [column])

    op.create_table(
        "maintenance_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("request_id", sa.Integer(), nullable=False),
        sa.Column("changed_by", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(length=30), nullable=False),
        sa.Column("old_status", sa.String(length=20), nullable=True),
        sa.Column("new_status", sa.String(length=20), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "event_type IN ('Created', 'Details Updated', 'Assigned', 'Status Changed')",
            name="ck_maintenance_events_event_type",
        ),
        sa.ForeignKeyConstraint(["request_id"], ["maintenance_requests.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["changed_by"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_maintenance_events_request_id", "maintenance_events", ["request_id"])
    op.create_index("ix_maintenance_events_changed_by", "maintenance_events", ["changed_by"])
    op.create_index(
        "ix_maintenance_events_request_id_created_at",
        "maintenance_events",
        ["request_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_table("maintenance_events")
    op.drop_table("maintenance_requests")
