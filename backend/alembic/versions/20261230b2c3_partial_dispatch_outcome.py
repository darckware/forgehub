"""Unfinished work is told apart from a failed run (MSG-075): dispatch_outcome 'partial'.

Revision ID: 20261230b2c3
Revises: 20261230a1b2
"""
from alembic import op

revision = "20261230b2c3"
down_revision = "20261230a1b2"
branch_labels = None
depends_on = None

_NAME = "ck_agent_demands_dispatch_outcome"
_BEFORE = ("awaiting_authorization", "authorized", "authorization_refused", "waiting_reply")


def _allow(outcomes):
    op.drop_constraint(_NAME, "agent_demands", schema="company", type_="check")
    op.create_check_constraint(_NAME, "agent_demands",
                               f"dispatch_outcome IS NULL OR dispatch_outcome IN {outcomes}", schema="company")


def upgrade():
    _allow((*_BEFORE, "partial"))


def downgrade():
    # Back to a plain known failure; an original still waiting returns to the decision screen.
    op.execute("""UPDATE company.agent_demands SET dispatch_outcome = NULL,
        done_by_id = CASE WHEN status = 'archived' THEN done_by_id END WHERE dispatch_outcome = 'partial'""")
    _allow(_BEFORE)
