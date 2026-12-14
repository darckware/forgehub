"""Ensure controlled_browser_policy lives in the company schema."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "c0d1e2f3a4b5"
down_revision = "b9c0d1e2f3a4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS company")
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'public' AND table_name = 'controlled_browser_policy'
            ) AND NOT EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'company' AND table_name = 'controlled_browser_policy'
            ) THEN
                ALTER TABLE public.controlled_browser_policy SET SCHEMA company;
            END IF;
        END $$;
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS company.controlled_browser_policy (
            id INTEGER PRIMARY KEY,
            enabled BOOLEAN NOT NULL DEFAULT false,
            policy_mode VARCHAR(20) NOT NULL DEFAULT 'allowlist',
            allowed_domains JSONB NOT NULL DEFAULT '[]'::jsonb,
            blocked_domains JSONB NOT NULL DEFAULT '[]'::jsonb,
            allowed_agent_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
            session_ttl_seconds INTEGER NOT NULL DEFAULT 1800,
            updated_by VARCHAR(150),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS company.controlled_browser_policy")
