"""Store the optional sex selected for each agent's character."""

import sqlalchemy as sa
from alembic import op

revision = "d71e395fb842"
down_revision = "b2c3d4e5f6a8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("agents", sa.Column("sex", sa.String(6), nullable=True), schema="company")
    op.create_check_constraint(
        "ck_agents_sex", "agents", "sex IN ('male', 'female')", schema="company"
    )


def downgrade() -> None:
    op.drop_constraint("ck_agents_sex", "agents", type_="check", schema="company")
    op.drop_column("agents", "sex", schema="company")
