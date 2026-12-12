"""Add the building, floor, room and bed hierarchy."""
from collections.abc import Sequence
from typing import Union
from alembic import op
import sqlalchemy as sa

revision: str = "20261212_0003"
down_revision: Union[str, None] = "20261212_0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

def upgrade() -> None:
    op.create_table("buildings",
        sa.Column("id", sa.Integer(), primary_key=True), sa.Column("name", sa.String(160), nullable=False),
        sa.Column("building_code", sa.String(40), nullable=False), sa.Column("address", sa.String(500), nullable=False),
        sa.Column("total_floors", sa.Integer(), nullable=False), sa.Column("status", sa.String(30), nullable=False, server_default="Active"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("building_code", name="uq_buildings_building_code"))
    op.create_index("ix_buildings_name", "buildings", ["name"]); op.create_index("ix_buildings_building_code", "buildings", ["building_code"]); op.create_index("ix_buildings_status", "buildings", ["status"])
    op.create_table("floors", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("building_id", sa.Integer(), nullable=False),
        sa.Column("floor_number", sa.Integer(), nullable=False), sa.Column("floor_name", sa.String(100), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["building_id"], ["buildings.id"], ondelete="CASCADE"), sa.UniqueConstraint("building_id", "floor_number", name="uq_floors_building_number"))
    op.create_index("ix_floors_building_id", "floors", ["building_id"])
    op.create_table("rooms", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("floor_id", sa.Integer(), nullable=False),
        sa.Column("room_number", sa.String(40), nullable=False), sa.Column("room_type", sa.String(20), nullable=False), sa.Column("capacity", sa.Integer(), nullable=False),
        sa.Column("amenities", sa.JSON(), nullable=False), sa.Column("gender_policy", sa.String(20), nullable=False), sa.Column("status", sa.String(30), nullable=False, server_default="Available"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False), sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["floor_id"], ["floors.id"], ondelete="CASCADE"), sa.UniqueConstraint("floor_id", "room_number", name="uq_rooms_floor_number"))
    op.create_index("ix_rooms_floor_id", "rooms", ["floor_id"]); op.create_index("ix_rooms_room_type", "rooms", ["room_type"]); op.create_index("ix_rooms_status", "rooms", ["status"])
    op.create_table("beds", sa.Column("id", sa.Integer(), primary_key=True), sa.Column("room_id", sa.Integer(), nullable=False), sa.Column("bed_number", sa.String(40), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default="Available"), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False), sa.ForeignKeyConstraint(["room_id"], ["rooms.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("room_id", "bed_number", name="uq_beds_room_number"))
    op.create_index("ix_beds_room_id", "beds", ["room_id"]); op.create_index("ix_beds_status", "beds", ["status"])

def downgrade() -> None:
    op.drop_table("beds"); op.drop_table("rooms"); op.drop_table("floors"); op.drop_table("buildings")
