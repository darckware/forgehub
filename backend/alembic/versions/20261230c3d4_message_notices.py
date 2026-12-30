"""Notices and returns are not tasks (MSG-071): agent_demands.is_notice.

Revision ID: 20261230c3d4
Revises: 20261230b2c3
"""
import sqlalchemy as sa

from alembic import op

revision = "20261230c3d4"
down_revision = "20261230b2c3"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("agent_demands", sa.Column("is_notice", sa.Boolean(), nullable=False, server_default=sa.false()),
                  schema="company")
    op.create_check_constraint(
        "ck_agent_demands_notice_never_runs", "agent_demands",
        "NOT is_notice OR (agent_run_id IS NULL AND scheduled_at IS NULL"
        " AND (dispatch_status IS NULL OR dispatch_status = 'completed'))", schema="company")
    op.create_index("ix_agent_demands_undelivered_notice", "agent_demands", ["target_agent_id"], schema="company",
                    postgresql_where=sa.text("is_notice AND agent_processed_at IS NULL"))


def downgrade():
    # Rows stay archived; an older backend never runs an archived message.
    op.drop_index("ix_agent_demands_undelivered_notice", table_name="agent_demands", schema="company")
    op.drop_constraint("ck_agent_demands_notice_never_runs", "agent_demands", schema="company", type_="check")
    op.drop_column("agent_demands", "is_notice", schema="company")
