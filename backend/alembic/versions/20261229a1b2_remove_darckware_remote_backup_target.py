"""Remove obsolete darckware-remote offsite backup target.

Revision ID: 20261229a1b2
Revises: 20261228e5f6
"""
import sqlalchemy as sa
from alembic import op

revision = "20261229a1b2"
down_revision = "20261228e5f6"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(
        sa.text("DELETE FROM company.offsite_backup_targets WHERE name = 'darckware-remote'")
    )


def downgrade():
    pass
