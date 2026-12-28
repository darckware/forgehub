"""Who asked for a Messages item: Marcelo (owner) or an agent.

Marcelo, 2026-12-28: "quando eu solicitar uma tarefa não precisa pedir autorização. somente quando
um agente cria que precisa ser verificado por um outro agente." ``requested_by`` records it at
creation: ``owner:<username>`` (an admin on the logged-in screen), ``user:<username>`` (another
person), ``agent:<slug>`` (the bridge-token path). A continuation inherits its source's value.
NULL = created before this column (treated as an agent's request).

Revision ID: 20261228d1e2
Revises: 20261227c3d4
Create Date: 2026-12-28 15:00:00.000000
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261228d1e2"
down_revision: Union[str, Sequence[str], None] = "20261227c3d4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("agent_demands", sa.Column("requested_by", sa.String(length=120), nullable=True),
                  schema="company")


def downgrade() -> None:
    op.drop_column("agent_demands", "requested_by", schema="company")
