"""User model for authentication and access control."""
import json
import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.db.base import Base, TimestampMixin

UI_LANGUAGES = ("en", "pt-BR", "es")
USER_TYPES = ("admin", "user", "agent")


class User(Base, TimestampMixin):
    """Application user — owns an auth token and optionally has admin rights."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    username: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)
    forgeauth_identity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), unique=True, nullable=True)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(255), nullable=True)
    job_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    department: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Self-uploaded profile photo, stored as a "data:image/...;base64,..."
    # URI directly in the row -- no static-file mount exists for user
    # content yet, and avatars are small enough that this is simpler than
    # standing up file storage just for this.
    avatar_data_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    # TOTP two-factor authentication fields.
    totp_secret: Mapped[str | None] = mapped_column(String(64), nullable=True)
    totp_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    totp_recovery_codes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_admin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    user_type: Mapped[str] = mapped_column(
        String(20), nullable=False, default="user", server_default="user"
    )
    must_change_password: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    failed_login_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    connection_policy: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    profile_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("company.profiles.id", ondelete="SET NULL"),
        nullable=True,
    )
    # App shell language (sidebar, dialogs, forms) -- independent of the
    # AI chat's response language (SystemConfig.chat_response_language).
    # Frontend applies it via i18next; see frontend/src/i18n/index.ts.
    ui_language: Mapped[str] = mapped_column(
        String(8), nullable=False, default="pt-BR", server_default="pt-BR"
    )

    profile: Mapped[object] = relationship(
        "Profile", foreign_keys=[profile_id], lazy="select"
    )

    __table_args__ = (
        CheckConstraint("ui_language IN ('en', 'pt-BR', 'es')", name="ck_users_ui_language"),
        CheckConstraint("user_type IN ('admin', 'user', 'agent')", name="ck_users_user_type"),
    )

    @property
    def is_locked(self) -> bool:
        if self.locked_until is None:
            return False
        locked_at = self.locked_until
        if locked_at.tzinfo is None:
            locked_at = locked_at.replace(tzinfo=timezone.utc)
        return locked_at > datetime.now(timezone.utc)

    @property
    def totp_recovery_codes_remaining(self) -> int:
        if not self.totp_enabled or not self.totp_recovery_codes:
            return 0
        try:
            parsed = json.loads(self.totp_recovery_codes)
            return len(parsed) if isinstance(parsed, list) else 0
        except (ValueError, TypeError):
            return 0


class UserPasswordHistory(Base):
    """Stores recent password hashes (last 5) to prevent password reuse."""

    __tablename__ = "user_password_history"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("company.users.id", ondelete="CASCADE"),
        nullable=False,
    )
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
