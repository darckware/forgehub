"""Agents: autonomous_runs on for every agent, and by default for new ones.

Marcelo (2026-12-28): "deixar todos os agentes novos com execução autônoma", then "tem que
ser todos os agentes". Before this, only porthus, aramis and dartan had it on (set by
e4b8c1d7a9f3); downgrade puts exactly that back.

Revision ID: 20261228e5f6
Revises: 20261228d1e2
"""
from alembic import op

revision = "20261228e5f6"
down_revision = "20261228d1e2"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE company.agents ALTER COLUMN autonomous_runs SET DEFAULT true")
    op.execute("UPDATE company.agents SET autonomous_runs = true WHERE NOT autonomous_runs")


def downgrade():
    op.execute("ALTER TABLE company.agents ALTER COLUMN autonomous_runs SET DEFAULT false")
    op.execute(
        "UPDATE company.agents SET autonomous_runs = (profile_slug IN ('porthus', 'aramis', 'dartan'))"
    )
