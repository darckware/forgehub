"""Add forgeauth_identity_id to company.users for ForgeAuth OIDC SSO linking.

Revision ID: f1b2c3d4e5a6
Revises: e9a4c1d7b208
Create Date: 2026-12-25 22:15:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f1b2c3d4e5a6"
down_revision: Union[str, Sequence[str], None] = "e9a4c1d7b208"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCHEMA = "company"


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("forgeauth_identity_id", postgresql.UUID(as_uuid=True), nullable=True),
        schema=SCHEMA,
    )
    op.create_unique_constraint(
        "uq_users_forgeauth_identity_id",
        "users",
        ["forgeauth_identity_id"],
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_constraint("uq_users_forgeauth_identity_id", "users", schema=SCHEMA, type_="unique")
    op.drop_column("users", "forgeauth_identity_id", schema=SCHEMA)
