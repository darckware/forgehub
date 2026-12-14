"""Governance policy and blocklist feeds for the Controlled Browser."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class ControlledBrowserPolicy(Base):
    __tablename__ = "controlled_browser_policy"

    # Singleton row (id=1) — fail-closed defaults: disabled, empty domain & agent allowlists.
    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    policy_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="allowlist")
    allowed_domains: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    blocked_domains: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    allowed_agent_ids: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    session_ttl_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=1800)
    blocklist_auto_update: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    blocklist_update_interval_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=12, server_default="12")
    updated_by: Mapped[str | None] = mapped_column(String(150), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )


class ControlledBrowserBlocklist(Base, TimestampMixin):
    """Named domain/IP/CIDR blocklist — either a curated public threat feed or a custom .txt upload."""

    __tablename__ = "controlled_browser_blocklists"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="mixed")
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)  # "feed" | "custom_txt"
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    domains: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    ip_cidrs: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    domains_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    ips_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
