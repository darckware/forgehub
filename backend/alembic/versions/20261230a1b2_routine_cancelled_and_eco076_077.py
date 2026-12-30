"""Routine runs "cancelled" + Auditor ECO-076/ECO-077 (auditoria e Operação 24x7, 29/12/2026).

- ``agent_routine_runs.status`` gains ``cancelled``: an occurrence whose Messages task was
  archived before it ran. Left ``scheduled`` it read as overdue forever and kept ECO-066 red.
- ECO-076 (daily, athos): the authorization review and batch resolution loops are enabled and
  healthy (their worker observations).
- ECO-077 (daily, athos): no routine occurrence waits on a task archived before it ran.

Revision ID: 20261230a1b2
Revises: 20261229b2c3
Create Date: 2026-12-29 06:20:00.000000
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261230a1b2"
down_revision: Union[str, Sequence[str], None] = "20261229b2c3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OLD = "('scheduled', 'running', 'completed', 'failed', 'missed', 'skipped_budget')"
_NEW = "('scheduled', 'running', 'completed', 'failed', 'missed', 'skipped_budget', 'cancelled')"
_CHECKS = (
    ("ECO-076", "agents",
     "Messages controls run: authorization review and batch resolution loops enabled and healthy"),
    ("ECO-077", "operations",
     "No routine occurrence waits on a Messages task archived before it ran"),
)


def upgrade() -> None:
    op.drop_constraint("ck_agent_routine_runs_status", "agent_routine_runs", schema="company", type_="check")
    op.create_check_constraint("ck_agent_routine_runs_status", "agent_routine_runs", f"status IN {_NEW}",
                               schema="company")
    for name, category, description in _CHECKS:
        op.execute(sa.text(
            """
            INSERT INTO company.audit_checks
                (id, name, description, category, command, agent_profile, enabled, timeout_seconds, frequency)
            VALUES (gen_random_uuid(), :name, :description, :category, :command, 'athos', true, 55, 'daily')
            ON CONFLICT (name) DO UPDATE SET description = EXCLUDED.description, category = EXCLUDED.category,
                command = EXCLUDED.command, agent_profile = EXCLUDED.agent_profile, enabled = true,
                timeout_seconds = EXCLUDED.timeout_seconds, frequency = EXCLUDED.frequency, updated_at = now()
            """
        ).bindparams(name=name, category=category, description=description,
                     command=f"python3 /root/.hermes/profiles/athos/scripts/checklist_verifier.py --check {name}"))


def downgrade() -> None:
    op.execute(sa.text("UPDATE company.audit_checks SET enabled = false WHERE name IN ('ECO-076', 'ECO-077')"))
    # A cancelled run never executed; the closest older state that is not a false "overdue" is missed.
    op.execute(sa.text("UPDATE company.agent_routine_runs SET status = 'missed' WHERE status = 'cancelled'"))
    op.drop_constraint("ck_agent_routine_runs_status", "agent_routine_runs", schema="company", type_="check")
    op.create_check_constraint("ck_agent_routine_runs_status", "agent_routine_runs", f"status IN {_OLD}",
                               schema="company")
