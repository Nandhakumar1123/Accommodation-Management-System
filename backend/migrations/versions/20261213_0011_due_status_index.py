"""Index billing due dates and charge status for statement and overdue queries."""

from collections.abc import Sequence
from typing import Union

from alembic import op


revision: str = "20261213_0011"
down_revision: Union[str, None] = "20261213_0010"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.create_index(
        "ix_resident_charges_due_status",
        "resident_charges",
        ["due_date", "status"],
    )


def downgrade() -> None:
    op.drop_index("ix_resident_charges_due_status", table_name="resident_charges")
