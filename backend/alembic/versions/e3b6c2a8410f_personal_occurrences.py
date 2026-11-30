"""Store personal WhatsApp occurrences and their source history."""
import sqlalchemy as sa
from alembic import op

revision = "e3b6c2a8410f"
down_revision = "d5f7a9b1c3e5"
branch_labels = None
depends_on = None


def timestamps():
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    ]


def upgrade():
    op.create_table(
        "personal_occurrences",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("source_kind", sa.String(10), nullable=False),
        sa.Column("source_id", sa.String(160), nullable=False),
        sa.Column("source_name", sa.String(255), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("unit", sa.String(160), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("archived", sa.Boolean(), nullable=False),
        sa.Column("demand_id", sa.Uuid(), sa.ForeignKey("company.agent_demands.id", ondelete="SET NULL"), unique=True),
        *timestamps(), schema="company",
    )
    op.create_index("ix_company_personal_occurrences_source_id", "personal_occurrences", ["source_id"], schema="company")
    op.create_table(
        "personal_occurrence_reports",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("occurrence_id", sa.Uuid(), sa.ForeignKey("company.personal_occurrences.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_key", sa.String(64), nullable=False, unique=True),
        sa.Column("message_ref", sa.String(64), nullable=False),
        sa.Column("author", sa.String(255), nullable=False),
        sa.Column("reported_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("details", sa.Text(), nullable=False),
        *timestamps(), schema="company",
    )
    op.create_index("ix_company_personal_occurrence_reports_occurrence_id", "personal_occurrence_reports", ["occurrence_id"], schema="company")
    op.create_table(
        "personal_occurrence_cursors",
        sa.Column("group_id", sa.String(160), primary_key=True),
        sa.Column("source_at", sa.Float(), nullable=False),
        sa.Column("source_ref", sa.String(64), nullable=False),
        schema="company",
    )


def downgrade():
    for name in ("personal_occurrence_cursors", "personal_occurrence_reports", "personal_occurrences"):
        op.drop_table(name, schema="company")
