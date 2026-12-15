"""Ensure rooms enforce capacities from two through four beds.

Revision ID: 20261215_0014
Revises: 88c1f9710f62
"""
from collections.abc import Sequence
from typing import Union

from alembic import op


revision: str = "20261215_0014"
down_revision: Union[str, None] = "88c1f9710f62"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_UPGRADE_SQL = r"""
DO $migration$
DECLARE
    rooms_oid oid := to_regclass(format('%I.%I', current_schema(), 'rooms'));
    existing_definition text;
    existing_validated boolean;
    normalized_definition text;
BEGIN
    IF rooms_oid IS NULL THEN
        RAISE EXCEPTION 'Cannot ensure ck_rooms_capacity_2_to_4: table rooms does not exist';
    END IF;

    SELECT pg_get_constraintdef(constraint_row.oid), constraint_row.convalidated
      INTO existing_definition, existing_validated
      FROM pg_constraint AS constraint_row
     WHERE constraint_row.conrelid = rooms_oid
       AND constraint_row.conname = 'ck_rooms_capacity_2_to_4';

    IF FOUND THEN
        normalized_definition := regexp_replace(
            lower(existing_definition), '[[:space:]()]', '', 'g'
        );
        IF normalized_definition <> 'checkcapacity>=2andcapacity<=4'
           OR NOT existing_validated THEN
            RAISE EXCEPTION
                'Constraint ck_rooms_capacity_2_to_4 exists with an unexpected or unvalidated definition: %',
                existing_definition;
        END IF;
    ELSE
        EXECUTE format(
            'ALTER TABLE %I.%I ADD CONSTRAINT ck_rooms_capacity_2_to_4 CHECK (capacity >= 2 AND capacity <= 4)',
            current_schema(), 'rooms'
        );
        EXECUTE format(
            'COMMENT ON CONSTRAINT ck_rooms_capacity_2_to_4 ON %I.%I IS %L',
            current_schema(), 'rooms', 'managed-by:20261215_0014'
        );
    END IF;
END
$migration$
"""


_DOWNGRADE_SQL = r"""
DO $migration$
DECLARE
    rooms_oid oid := to_regclass(format('%I.%I', current_schema(), 'rooms'));
    existing_definition text;
    existing_validated boolean;
    existing_comment text;
    normalized_definition text;
BEGIN
    IF rooms_oid IS NULL THEN
        RETURN;
    END IF;

    SELECT pg_get_constraintdef(constraint_row.oid),
           constraint_row.convalidated,
           obj_description(constraint_row.oid, 'pg_constraint')
      INTO existing_definition, existing_validated, existing_comment
      FROM pg_constraint AS constraint_row
     WHERE constraint_row.conrelid = rooms_oid
       AND constraint_row.conname = 'ck_rooms_capacity_2_to_4';

    IF NOT FOUND OR existing_comment IS DISTINCT FROM 'managed-by:20261215_0014' THEN
        RETURN;
    END IF;

    normalized_definition := regexp_replace(
        lower(existing_definition), '[[:space:]()]', '', 'g'
    );
    IF normalized_definition <> 'checkcapacity>=2andcapacity<=4'
       OR NOT existing_validated THEN
        RAISE EXCEPTION
            'Refusing to remove migration-owned ck_rooms_capacity_2_to_4 because its definition changed: %',
            existing_definition;
    END IF;

    EXECUTE format(
        'ALTER TABLE %I.%I DROP CONSTRAINT ck_rooms_capacity_2_to_4',
        current_schema(), 'rooms'
    );
END
$migration$
"""


def upgrade() -> None:
    op.execute(_UPGRADE_SQL)


def downgrade() -> None:
    op.execute(_DOWNGRADE_SQL)
