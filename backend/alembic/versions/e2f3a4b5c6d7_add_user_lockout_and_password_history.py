"""Add user lockout columns and user_password_history table.

Revision ID: e2f3a4b5c6d7
Revises: d1e2f3a4b5c6
Create Date: 2026-12-14 19:03:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e2f3a4b5c6d7"
down_revision: Union[str, Sequence[str], None] = "d1e2f3a4b5c6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("failed_login_attempts", sa.Integer(), nullable=False, server_default="0"),
        schema="company",
    )
    op.add_column(
        "users",
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        schema="company",
    )
    op.create_table(
        "user_password_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("company.users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("hashed_password", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        schema="company",
    )
    op.create_index(
        "ix_user_password_history_user_created",
        "user_password_history",
        ["user_id", "created_at"],
        schema="company",
    )
    # Backfill initial password hashes for existing users so they cannot
    # immediately reuse their pre-migration password after their first change.
    op.execute(
        """
        INSERT INTO company.user_password_history (id, user_id, hashed_password, created_at)
        SELECT gen_random_uuid(), id, hashed_password, COALESCE(updated_at, created_at, now())
        FROM company.users
        WHERE hashed_password IS NOT NULL AND hashed_password <> ''
        """
    )


def downgrade() -> None:
    op.drop_index(
        "ix_user_password_history_user_created",
        table_name="user_password_history",
        schema="company",
    )
    op.drop_table("user_password_history", schema="company")
    op.drop_column("users", "locked_until", schema="company")
    op.drop_column("users", "failed_login_attempts", schema="company")
