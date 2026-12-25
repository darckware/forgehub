"""Security CVE & GitHub Dependabot monitoring models.

Tracks monitored application repositories (including the Darckware site and
internal/client platforms), mirrors their GitHub Dependabot alerts for instant
filtering and historical trend tracking, records sync runs, and stores
non-secret schedule/ForgeVault reference configuration.

GitHub Personal Access Tokens are NEVER stored in PostgreSQL — only the
ForgeVault secret name (`vault_secret_name`, default `GITHUB_DEPENDABOT_TOKEN`)
lives here; the token itself is stored and revealed exclusively via ForgeVault.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

REPO_CATEGORIES = ("site", "platform", "product", "client", "other")
REPO_VISIBILITIES = ("private", "public", "unknown")
SYNC_STATUSES = ("never", "ok", "error")
ALERT_STATES = ("open", "fixed", "dismissed", "auto_dismissed")
ALERT_SEVERITIES = ("critical", "high", "medium", "low")
SYNC_TRIGGERS = ("manual", "scheduled", "repo")
SYNC_RUN_STATUSES = ("running", "completed", "partial", "failed")


class SecurityCveConfig(Base, TimestampMixin):
    """Singleton settings row for CVE & Dependabot monitoring."""

    __tablename__ = "security_cve_config"
    __table_args__ = (
        CheckConstraint("sync_interval_hours >= 1 AND sync_interval_hours <= 720", name="ck_security_cve_config_interval"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    singleton_key: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, default="default")
    # ForgeVault secret name (UPPER_SNAKE_CASE) — never the secret value itself.
    vault_secret_name: Mapped[str] = mapped_column(String(120), nullable=False, default="GITHUB_DEPENDABOT_TOKEN")
    github_org: Mapped[str] = mapped_column(String(120), nullable=False, default="darckware")
    auto_sync_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Default: 168 hours (weekly), adjustable from ForgeHub Settings.
    sync_interval_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=168)
    notify_on_critical_high: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_auto_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_test_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_test_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    last_test_message: Mapped[str | None] = mapped_column(String(500), nullable=True)


class SecurityMonitoredRepo(Base, TimestampMixin):
    """One GitHub repository monitored for Dependabot CVE alerts."""

    __tablename__ = "security_monitored_repos"
    __table_args__ = (
        UniqueConstraint("owner", "repo", name="uq_security_monitored_repos_owner_repo"),
        CheckConstraint(
            "category IN ('site', 'platform', 'product', 'client', 'other')",
            name="ck_security_monitored_repos_category",
        ),
        CheckConstraint(
            "visibility IN ('private', 'public', 'unknown')",
            name="ck_security_monitored_repos_visibility",
        ),
        CheckConstraint(
            "last_sync_status IN ('never', 'ok', 'error')",
            name="ck_security_monitored_repos_sync_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("company.projects.id", ondelete="SET NULL"), nullable=True
    )
    owner: Mapped[str] = mapped_column(String(120), nullable=False)
    repo: Mapped[str] = mapped_column(String(160), nullable=False)
    display_name: Mapped[str] = mapped_column(String(180), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="product")
    visibility: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_sync_status: Mapped[str] = mapped_column(String(20), nullable=False, default="never")
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    open_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    critical_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    high_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    medium_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    low_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    fixed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    dismissed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    alerts: Mapped[list["SecurityCveAlert"]] = relationship(
        "SecurityCveAlert", back_populates="monitored_repo", cascade="all, delete-orphan"
    )


class SecurityCveAlert(Base, TimestampMixin):
    """Mirrored GitHub Dependabot alert for a monitored repository."""

    __tablename__ = "security_cve_alerts"
    __table_args__ = (
        UniqueConstraint("repo_id", "github_alert_number", name="uq_security_cve_alerts_repo_number"),
        CheckConstraint(
            "state IN ('open', 'fixed', 'dismissed', 'auto_dismissed')",
            name="ck_security_cve_alerts_state",
        ),
        CheckConstraint(
            "severity IN ('critical', 'high', 'medium', 'low')",
            name="ck_security_cve_alerts_severity",
        ),
        Index("ix_security_cve_alerts_state_severity", "state", "severity"),
        Index("ix_security_cve_alerts_repo_state", "repo_id", "state"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    repo_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("company.security_monitored_repos.id", ondelete="CASCADE"), nullable=False
    )
    github_alert_number: Mapped[int] = mapped_column(Integer, nullable=False)
    state: Mapped[str] = mapped_column(String(24), nullable=False, default="open")
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")
    cve_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ghsa_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    package_name: Mapped[str] = mapped_column(String(255), nullable=False)
    ecosystem: Mapped[str] = mapped_column(String(64), nullable=False, default="unknown")
    manifest_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    vulnerable_range: Mapped[str | None] = mapped_column(String(255), nullable=True)
    patched_version: Mapped[str | None] = mapped_column(String(120), nullable=True)
    cvss_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    html_url: Mapped[str | None] = mapped_column(String(600), nullable=True)
    first_detected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fixed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dismissed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    monitored_repo: Mapped[SecurityMonitoredRepo] = relationship("SecurityMonitoredRepo", back_populates="alerts")


class SecuritySyncRun(Base, TimestampMixin):
    """Audit trail of each Dependabot synchronization pass."""

    __tablename__ = "security_sync_runs"
    __table_args__ = (
        CheckConstraint("trigger IN ('manual', 'scheduled', 'repo')", name="ck_security_sync_runs_trigger"),
        CheckConstraint(
            "status IN ('running', 'completed', 'partial', 'failed')",
            name="ck_security_sync_runs_status",
        ),
        Index("ix_security_sync_runs_started_at", "started_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    trigger: Mapped[str] = mapped_column(String(24), nullable=False, default="manual")
    triggered_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="running")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    repos_synced: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    repos_failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    alerts_total_open: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    new_alerts_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    fixed_alerts_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
