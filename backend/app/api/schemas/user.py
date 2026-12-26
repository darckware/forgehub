"""Pydantic schemas for the User domain."""
import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.db.models.user import UI_LANGUAGES, USER_TYPES


class ConnectionPolicySchema(BaseModel):
    concurrency: str = "multiple"
    timeout_hours: int = 8
    revoke_existing_on_reset: bool = True
    allowed_ip_ranges: list[str] = Field(default_factory=list)
    blocked_ip_ranges: list[str] = Field(default_factory=list)


class BlockIpRequest(BaseModel):
    ip_address: str = Field(..., min_length=1, max_length=128)


class UserCreate(BaseModel):
    username: str
    password: str
    email: str | None = None
    full_name: str | None = None
    phone: str | None = Field(default=None, max_length=255)
    job_title: str | None = Field(default=None, max_length=255)
    department: str | None = Field(default=None, max_length=255)
    avatar_data_url: str | None = None
    is_active: bool = True
    is_admin: bool = False
    user_type: str | None = None
    must_change_password: bool = True
    profile_id: uuid.UUID | None = None
    connection_policy: ConnectionPolicySchema | None = None
    forgeauth_identity_id: uuid.UUID | None = None

    @field_validator("user_type")
    @classmethod
    def _check_create_user_type(cls, v: str | None) -> str | None:
        if v is not None and v not in USER_TYPES:
            raise ValueError(f"user_type must be one of {USER_TYPES}")
        return v


class UserUpdate(BaseModel):
    username: str | None = Field(default=None, min_length=1, max_length=100)
    phone: str | None = Field(default=None, max_length=255)
    job_title: str | None = Field(default=None, max_length=255)
    department: str | None = Field(default=None, max_length=255)
    avatar_data_url: str | None = None
    email: str | None = None
    full_name: str | None = None
    is_active: bool | None = None
    is_admin: bool | None = None
    user_type: str | None = None
    must_change_password: bool | None = None
    password: str | None = None
    profile_id: uuid.UUID | None = None
    connection_policy: ConnectionPolicySchema | None = None
    forgeauth_identity_id: uuid.UUID | None = None

    @field_validator("user_type")
    @classmethod
    def _check_update_user_type(cls, v: str | None) -> str | None:
        if v is not None and v not in USER_TYPES:
            raise ValueError(f"user_type must be one of {USER_TYPES}")
        return v


class UserOut(BaseModel):
    id: uuid.UUID
    username: str
    email: str | None
    forgeauth_identity_id: uuid.UUID | None = None
    full_name: str | None
    phone: str | None
    job_title: str | None
    department: str | None
    avatar_data_url: str | None
    totp_enabled: bool
    totp_recovery_codes_remaining: int = 0
    is_active: bool
    is_admin: bool
    user_type: str = "user"
    must_change_password: bool = False
    is_locked: bool = False
    locked_until: datetime | None = None
    connection_policy: ConnectionPolicySchema | None = None
    profile_id: uuid.UUID | None
    ui_language: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class SelfUserUpdate(BaseModel):
    """Self-service profile edit (GET/PATCH /users/me) -- deliberately
    excludes password/is_admin/is_active/profile_id, which stay behind
    get_current_admin on the /{user_id} routes."""

    email: str | None = None
    full_name: str | None = None
    phone: str | None = Field(default=None, max_length=255)
    job_title: str | None = Field(default=None, max_length=255)
    department: str | None = Field(default=None, max_length=255)
    avatar_data_url: str | None = None
    ui_language: str | None = None

    @field_validator("ui_language")
    @classmethod
    def _check_ui_language(cls, v: str | None) -> str | None:
        if v is not None and v not in UI_LANGUAGES:
            raise ValueError(f"ui_language must be one of {UI_LANGUAGES}")
        return v


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str


# Flat permissions map returned on login / GET /auth/me
PermissionMap = dict[str, dict[str, bool]]


class TokenOut(BaseModel):
    access_token: str
    token_type: str
    user: UserOut | None = None
    permissions: PermissionMap | None = None
    actions: dict[str, bool] = Field(default_factory=dict)
    requires_totp: bool = False
    totp_pending_token: str | None = None


class TotpSetupOut(BaseModel):
    """Returned by POST /auth/totp/setup."""
    secret: str
    provisioning_uri: str
    qr_code_data_url: str
    recovery_codes: list[str]


class TotpEnableRequest(BaseModel):
    """Sent to POST /auth/totp/enable after scanning the QR."""
    secret: str
    code: str
    recovery_codes: list[str] | None = None


class TotpDisableRequest(BaseModel):
    """Sent to POST /auth/totp/disable — requires current password + TOTP code."""
    password: str
    code: str


class TotpVerifyRequest(BaseModel):
    """Second step of the 2FA login — validates a TOTP or recovery code."""
    totp_pending_token: str
    code: str


class TotpRegenerateRecoveryCodesRequest(BaseModel):
    """Sent to POST /auth/totp/recovery-codes — requires current password."""
    password: str


class TotpRecoveryCodesOut(BaseModel):
    """Returned by POST /auth/totp/recovery-codes with fresh single-use codes."""
    recovery_codes: list[str]


class AdminReset2FARequest(BaseModel):
    """Sent to POST /users/{id}/reset-2fa — requires an audit justification."""
    justification: str = Field(..., min_length=3, max_length=500)
