"""Add user_type column (admin | user | agent) to company.users.

Revision ID: a1b2c3d4e5f7
Revises: f3a4b5c6d7e8
Create Date: 2026-12-14 20:15:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "a1b2c3d4e5f7"
down_revision: Union[str, Sequence[str], None] = "f3a4b5c6d7e8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("user_type", sa.String(length=20), nullable=False, server_default="user"),
        schema="company",
    )
    op.execute("UPDATE company.users SET user_type = 'admin' WHERE is_admin IS TRUE")
    op.create_check_constraint(
        "ck_users_user_type",
        "users",
        "user_type IN ('admin', 'user', 'agent')",
        schema="company",
    )


def downgrade() -> None:
    op.drop_constraint("ck_users_user_type", "users", schema="company", type_="check")
    op.drop_column("users", "user_type", schema="company")
