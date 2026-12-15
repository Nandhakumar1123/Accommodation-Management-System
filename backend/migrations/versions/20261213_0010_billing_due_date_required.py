"""Require due dates for resident charges after legacy records are backfilled."""

from collections.abc import Sequence
from typing import Union

from alembic import op


revision: str = "20261213_0010"
down_revision: Union[str, None] = "20261213_0009"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, None] = None


def upgrade() -> None:
    op.alter_column("resident_charges", "due_date", nullable=False)


def downgrade() -> None:
    op.alter_column("resident_charges", "due_date", nullable=True)
