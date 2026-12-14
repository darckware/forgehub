"""Governance policy for the Controlled Browser (isolated incognito browser for authorized agents)."""
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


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
    updated_by: Mapped[str | None] = mapped_column(String(150), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
