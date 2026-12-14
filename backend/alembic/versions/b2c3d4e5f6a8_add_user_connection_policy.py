"""Add connection_policy JSONB column to company.users.

Revision ID: b2c3d4e5f6a8
Revises: a1b2c3d4e5f7
Create Date: 2026-12-14 20:42:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b2c3d4e5f6a8"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("connection_policy", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        schema="company",
    )


def downgrade() -> None:
    op.drop_column("users", "connection_policy", schema="company")
