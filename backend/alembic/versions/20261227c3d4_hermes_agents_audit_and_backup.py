"""Auditor ECO-074 and Google Drive offsite backup target for hermes-agents.

Marcelo, 2026-12-27: centralize governance of /root/project/hermes-agents inside ForgeHub:
- Auditor check ECO-074 (daily, owner aegis): no symlinks, no secrets, pre-commit active,
  Athos sync cron healthy, and Google Drive offsite backup target enabled.
- Offsite backup target ``hermes-agents`` in company.offsite_backup_targets for encrypted
  restic snapshots on Google Drive.

Revision ID: 20261227c3d4
Revises: 20261227a1b2
Create Date: 2026-12-27 23:58:00.000000
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261227c3d4"
down_revision: Union[str, Sequence[str], None] = "20261227a1b2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ECO_074_DESCRIPTION = (
    "Hermes agents Git repository (/root/project/hermes-agents) has no symlinks or secrets, "
    "pre-commit hook active, sync cron healthy and Google Drive offsite backup target enabled"
)
ECO_074_COMMAND = "python3 /root/.hermes/profiles/athos/scripts/checklist_verifier.py --check ECO-074"


def upgrade() -> None:
    op.execute(
        sa.text(
            """
            INSERT INTO company.audit_checks
                (id, name, description, category, command, agent_profile, enabled, timeout_seconds, frequency)
            VALUES
                (gen_random_uuid(), 'ECO-074', :description, 'security', :command, 'aegis', true, 60, 'daily')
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
        ).bindparams(description=ECO_074_DESCRIPTION, command=ECO_074_COMMAND)
    )

    op.execute(
        sa.text(
            """
            INSERT INTO company.offsite_backup_targets
                (id, name, label, paths, excludes, postgres_container, include_system_state, enabled, sort_order)
            VALUES (
                gen_random_uuid(),
                'hermes-agents',
                'Hermes Agents (Repositório dos 11 Agentes)',
                '["/root/project/hermes-agents"]'::jsonb,
                '[]'::jsonb,
                NULL,
                false,
                true,
                155
            )
            ON CONFLICT (name) DO NOTHING
            """
        )
    )


def downgrade() -> None:
    op.execute(sa.text("UPDATE company.audit_checks SET enabled = false WHERE name = 'ECO-074'"))
    # Preserve target row (disabled) if backup runs already reference it; delete only when untouched.
    op.execute(
        sa.text(
            """
            DELETE FROM company.offsite_backup_targets t
            WHERE t.name = 'hermes-agents'
              AND NOT EXISTS (
                  SELECT 1 FROM company.offsite_backup_runs r
                  WHERE r.target_id = t.id OR r.target_name = 'hermes-agents'
              )
            """
        )
    )
    op.execute(
        sa.text("UPDATE company.offsite_backup_targets SET enabled = false WHERE name = 'hermes-agents'")
    )
