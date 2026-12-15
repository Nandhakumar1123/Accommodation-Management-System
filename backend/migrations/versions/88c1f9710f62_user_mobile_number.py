"""add optional mobile number to user accounts

Revision ID: 88c1f9710f62
Revises: 7698f5c73806
Create Date: 2026-12-15
"""
from collections.abc import Sequence
from typing import Union

from alembic import op
import sqlalchemy as sa


revision: str = "88c1f9710f62"
down_revision: Union[str, None] = "7698f5c73806"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("mobile_number", sa.String(length=30), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "mobile_number")
