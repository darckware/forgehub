"""Auditor ECO-075 for Foundation and Knowledge Base private Git repositories.

Marcelo, 2026-12-29: add daily Auditor check ECO-075 (owner aegis) verifying that
/root/memory/foundation (darckware/hermes-foundation) and /root/memory/knowledge_base
(darckware/hermes-knowledge-base) are non-symlink Git repos with zero secrets/symlinks,
executable pre-commit hooks, configured remotes, and healthy Athos sync crons.

Revision ID: 20261229b2c3
Revises: 20261229a1b2
Create Date: 2026-12-29 23:20:00.000000
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261229b2c3"
down_revision: Union[str, Sequence[str], None] = "20261229a1b2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ECO_075_DESCRIPTION = (
    "Foundation (/root/memory/foundation) and Knowledge Base (/root/memory/knowledge_base) "
    "private Git repositories have no symlinks or secrets, pre-commit hooks active, "
    "GitHub remotes configured and Athos sync crons healthy"
)
ECO_075_COMMAND = "python3 /root/.hermes/profiles/athos/scripts/checklist_verifier.py --check ECO-075"


def upgrade() -> None:
    op.execute(
        sa.text(
            """
            INSERT INTO company.audit_checks
                (id, name, description, category, command, agent_profile, enabled, timeout_seconds, frequency)
            VALUES
                (gen_random_uuid(), 'ECO-075', :description, 'security', :command, 'aegis', true, 60, 'daily')
            ON CONFLICT (name) DO UPDATE SET
                description = EXCLUDED.description,
                category = EXCLUDED.category,
                command = EXCLUDED.command,
                agent_profile = EXCLUDED.agent_profile,
                enabled = true,
                timeout_seconds = EXCLUDED.timeout_seconds,
                frequency = EXCLUDED.frequency,
                updated_at = now()
            """
        ).bindparams(description=ECO_075_DESCRIPTION, command=ECO_075_COMMAND)
    )


def downgrade() -> None:
    op.execute(sa.text("UPDATE company.audit_checks SET enabled = false WHERE name = 'ECO-075'"))
