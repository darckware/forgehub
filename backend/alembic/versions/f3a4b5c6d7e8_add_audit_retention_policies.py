"""Add audit_retention_policies table for configurable audit auto-purge.

Revision ID: f3a4b5c6d7e8
Revises: e2f3a4b5c6d7
Create Date: 2026-12-14 20:00:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "f3a4b5c6d7e8"
down_revision: Union[str, Sequence[str], None] = "e2f3a4b5c6d7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "audit_retention_policies",
        sa.Column("scope", sa.String(length=64), primary_key=True),
        sa.Column("retention_days", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_purged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_by", sa.String(length=150), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        schema="company",
    )


def downgrade() -> None:
    op.drop_table("audit_retention_policies", schema="company")
