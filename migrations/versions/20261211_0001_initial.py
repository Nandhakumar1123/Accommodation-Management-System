"""Initial schema baseline; application tables will be added in later revisions."""

from collections.abc import Sequence
from typing import Union

from alembic import op

revision: str = "20261211_0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass