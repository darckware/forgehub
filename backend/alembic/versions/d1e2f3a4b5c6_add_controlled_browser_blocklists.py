"""Add controlled_browser_blocklists table and auto-update settings to policy.

Revision ID: d1e2f3a4b5c6
Revises: c0d1e2f3a4b5
Create Date: 2026-12-14
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d1e2f3a4b5c6"
down_revision: Union[str, Sequence[str], None] = "c0d1e2f3a4b5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "controlled_browser_policy",
        sa.Column("blocklist_auto_update", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        schema="company",
    )
    op.add_column(
        "controlled_browser_policy",
        sa.Column("blocklist_update_interval_hours", sa.Integer(), nullable=False, server_default=sa.text("12")),
        schema="company",
    )

    op.create_table(
        "controlled_browser_blocklists",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("slug", sa.String(120), nullable=False, unique=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("category", sa.String(32), nullable=False, server_default="mixed"),
        sa.Column("source_type", sa.String(32), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("domains", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("ip_cidrs", postgresql.JSONB(astext_type=sa.Text()), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("domains_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("ips_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        schema="company",
    )


def downgrade() -> None:
    op.drop_table("controlled_browser_blocklists", schema="company")
    op.drop_column("controlled_browser_policy", "blocklist_update_interval_hours", schema="company")
    op.drop_column("controlled_browser_policy", "blocklist_auto_update", schema="company")
