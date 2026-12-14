"""Add must_change_password column to company.users.

Revision ID: a8b9c0d1e2f3
Revises: f2c4a6e8b0d1
Create Date: 2026-12-14
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a8b9c0d1e2f3"
down_revision: Union[str, Sequence[str], None] = "f2c4a6e8b0d1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "must_change_password",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        schema="company",
    )


def downgrade() -> None:
    op.drop_column("users", "must_change_password", schema="company")
