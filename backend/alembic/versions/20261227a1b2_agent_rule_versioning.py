"""Add SemVer versioning, immutable revisions, and SOUL.md support to agent_service_rules.

Revision ID: 20261227a1b2
Revises: f1b2c3d4e5a6
Create Date: 2026-12-27 22:25:00.000000
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261227a1b2"
down_revision: Union[str, Sequence[str], None] = "f1b2c3d4e5a6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint(
        "ck_agent_service_rules_channel",
        "agent_service_rules",
        schema="company",
        type_="check",
    )
    op.create_check_constraint(
        "ck_agent_service_rules_channel",
        "agent_service_rules",
        "channel IN ('soul','whatsapp','site','email')",
        schema="company",
    )
    op.add_column(
        "agent_service_rules",
        sa.Column("current_version", sa.String(length=32), nullable=False, server_default="1.0.0"),
        schema="company",
    )
    op.add_column(
        "agent_service_rules",
        sa.Column("last_change_summary", sa.Text(), nullable=True),
        schema="company",
    )

    op.create_table(
        "agent_rule_revisions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("agent_slug", sa.String(length=50), nullable=False),
        sa.Column("channel", sa.String(length=20), nullable=False),
        sa.Column("version", sa.String(length=32), nullable=False),
        sa.Column("bump_type", sa.String(length=16), nullable=False, server_default="patch"),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("previous_version", sa.String(length=32), nullable=True),
        sa.Column("previous_hash", sa.String(length=64), nullable=True),
        sa.Column("change_summary", sa.Text(), nullable=True),
        sa.Column("rolled_back_from_version", sa.String(length=32), nullable=True),
        sa.Column("actor", sa.String(length=150), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint(
            "agent_slug",
            "channel",
            "version",
            name="uq_agent_rule_revisions_agent_channel_version",
        ),
        sa.CheckConstraint(
            "channel IN ('soul','whatsapp','site','email')",
            name="ck_agent_rule_revisions_channel",
        ),
        sa.CheckConstraint(
            "bump_type IN ('baseline','major','minor','patch','rollback')",
            name="ck_agent_rule_revisions_bump_type",
        ),
        schema="company",
    )
    op.create_index(
        "ix_agent_rule_revisions_lookup",
        "agent_rule_revisions",
        ["agent_slug", "channel", sa.text("created_at DESC")],
        schema="company",
    )

    # Backfill baseline v1.0.0 snapshot for every existing service rule without touching profile files.
    op.execute(
        sa.text(
            """
            INSERT INTO company.agent_rule_revisions (
                agent_slug,
                channel,
                version,
                bump_type,
                content,
                content_hash,
                previous_version,
                previous_hash,
                change_summary,
                actor,
                created_at
            )
            SELECT
                r.agent_slug,
                r.channel,
                r.current_version,
                'baseline',
                r.content,
                r.content_hash,
                NULL,
                NULL,
                'Baseline inicial migrada automaticamente para controle de versões',
                COALESCE(r.updated_by, 'marcelo'),
                COALESCE(r.updated_at, r.created_at, now())
            FROM company.agent_service_rules r
            ON CONFLICT (agent_slug, channel, version) DO NOTHING
            """
        )
    )


def downgrade() -> None:
    conn = op.get_bind()
    soul_count = int(
        conn.execute(
            sa.text("SELECT COUNT(*) FROM company.agent_service_rules WHERE channel = 'soul'")
        ).scalar_one()
        or 0
    )
    if soul_count > 0:
        raise RuntimeError(
            f"Refusing to downgrade migration 20261227a1b2 while {soul_count} channel='soul' row(s) "
            "exist in company.agent_service_rules. Export and remove them explicitly before downgrading."
        )
    op.drop_index(
        "ix_agent_rule_revisions_lookup",
        table_name="agent_rule_revisions",
        schema="company",
    )
    op.drop_table("agent_rule_revisions", schema="company")
    op.drop_column("agent_service_rules", "last_change_summary", schema="company")
    op.drop_column("agent_service_rules", "current_version", schema="company")
    op.drop_constraint(
        "ck_agent_service_rules_channel",
        "agent_service_rules",
        schema="company",
        type_="check",
    )
    op.create_check_constraint(
        "ck_agent_service_rules_channel",
        "agent_service_rules",
        "channel IN ('whatsapp','site','email')",
        schema="company",
    )
