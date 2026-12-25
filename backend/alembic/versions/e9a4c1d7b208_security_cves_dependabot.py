"""Add security CVE & GitHub Dependabot monitoring tables.

Revision ID: e9a4c1d7b208
Revises: d71e395fb842
Create Date: 2026-12-25 20:20:00.000000
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e9a4c1d7b208"
down_revision: Union[str, Sequence[str], None] = "d71e395fb842"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCHEMA = "company"


def upgrade() -> None:
    op.create_table(
        "security_cve_config",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("singleton_key", sa.String(length=32), nullable=False, unique=True),
        sa.Column("vault_secret_name", sa.String(length=120), nullable=False, server_default="GITHUB_DEPENDABOT_TOKEN"),
        sa.Column("github_org", sa.String(length=120), nullable=False, server_default="darckware"),
        sa.Column("auto_sync_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("sync_interval_hours", sa.Integer(), nullable=False, server_default="168"),
        sa.Column("notify_on_critical_high", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_auto_sync_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_test_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_test_ok", sa.Boolean(), nullable=True),
        sa.Column("last_test_message", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "sync_interval_hours >= 1 AND sync_interval_hours <= 720",
            name="ck_security_cve_config_interval",
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "security_monitored_repos",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.projects.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("owner", sa.String(length=120), nullable=False),
        sa.Column("repo", sa.String(length=160), nullable=False),
        sa.Column("display_name", sa.String(length=180), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False, server_default="product"),
        sa.Column("visibility", sa.String(length=20), nullable=False, server_default="unknown"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_sync_status", sa.String(length=20), nullable=False, server_default="never"),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("open_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("critical_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("high_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("medium_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("low_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("fixed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("dismissed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("owner", "repo", name="uq_security_monitored_repos_owner_repo"),
        sa.CheckConstraint(
            "category IN ('site', 'platform', 'product', 'client', 'other')",
            name="ck_security_monitored_repos_category",
        ),
        sa.CheckConstraint(
            "visibility IN ('private', 'public', 'unknown')",
            name="ck_security_monitored_repos_visibility",
        ),
        sa.CheckConstraint(
            "last_sync_status IN ('never', 'ok', 'error')",
            name="ck_security_monitored_repos_sync_status",
        ),
        schema=SCHEMA,
    )

    op.create_table(
        "security_cve_alerts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "repo_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(f"{SCHEMA}.security_monitored_repos.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("github_alert_number", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(length=24), nullable=False, server_default="open"),
        sa.Column("severity", sa.String(length=16), nullable=False, server_default="medium"),
        sa.Column("cve_id", sa.String(length=64), nullable=True),
        sa.Column("ghsa_id", sa.String(length=64), nullable=True),
        sa.Column("package_name", sa.String(length=255), nullable=False),
        sa.Column("ecosystem", sa.String(length=64), nullable=False, server_default="unknown"),
        sa.Column("manifest_path", sa.String(length=500), nullable=True),
        sa.Column("vulnerable_range", sa.String(length=255), nullable=True),
        sa.Column("patched_version", sa.String(length=120), nullable=True),
        sa.Column("cvss_score", sa.Float(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("html_url", sa.String(length=600), nullable=True),
        sa.Column("first_detected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fixed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dismissed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.UniqueConstraint("repo_id", "github_alert_number", name="uq_security_cve_alerts_repo_number"),
        sa.CheckConstraint(
            "state IN ('open', 'fixed', 'dismissed', 'auto_dismissed')",
            name="ck_security_cve_alerts_state",
        ),
        sa.CheckConstraint(
            "severity IN ('critical', 'high', 'medium', 'low')",
            name="ck_security_cve_alerts_severity",
        ),
        schema=SCHEMA,
    )
    op.create_index("ix_security_cve_alerts_state_severity", "security_cve_alerts", ["state", "severity"], schema=SCHEMA)
    op.create_index("ix_security_cve_alerts_repo_state", "security_cve_alerts", ["repo_id", "state"], schema=SCHEMA)

    op.create_table(
        "security_sync_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("trigger", sa.String(length=24), nullable=False, server_default="manual"),
        sa.Column("triggered_by", sa.String(length=120), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="running"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("repos_synced", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("repos_failed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("alerts_total_open", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("new_alerts_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("fixed_alerts_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("trigger IN ('manual', 'scheduled', 'repo')", name="ck_security_sync_runs_trigger"),
        sa.CheckConstraint(
            "status IN ('running', 'completed', 'partial', 'failed')",
            name="ck_security_sync_runs_status",
        ),
        schema=SCHEMA,
    )
    op.create_index("ix_security_sync_runs_started_at", "security_sync_runs", ["started_at"], schema=SCHEMA)


def downgrade() -> None:
    op.drop_index("ix_security_sync_runs_started_at", table_name="security_sync_runs", schema=SCHEMA)
    op.drop_table("security_sync_runs", schema=SCHEMA)
    op.drop_index("ix_security_cve_alerts_repo_state", table_name="security_cve_alerts", schema=SCHEMA)
    op.drop_index("ix_security_cve_alerts_state_severity", table_name="security_cve_alerts", schema=SCHEMA)
    op.drop_table("security_cve_alerts", schema=SCHEMA)
    op.drop_table("security_monitored_repos", schema=SCHEMA)
    op.drop_table("security_cve_config", schema=SCHEMA)
