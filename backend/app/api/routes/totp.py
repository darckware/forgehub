"""TOTP two-factor authentication routes — /api/v1/auth/totp.

Setup, enable, disable, and verify endpoints that let users manage
TOTP-based 2FA from the UserSettingsMenu and complete the second login
step when 2FA is active.
"""
import json

from fastapi import Request, APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas.user import (
    TotpDisableRequest,
    TotpEnableRequest,
    TotpRecoveryCodesOut,
    TotpRegenerateRecoveryCodesRequest,
    TotpSetupOut,
    TotpVerifyRequest,
    TokenOut,
    UserOut,
)
from app.core.auth_rate_limit import clear_lockout, enforce_auth_rate_limit, record_failed_login
from app.core.connection_policy import client_public_ip, is_ip_allowed_for_policy
from app.core.deps import get_current_user
from app.core.security import decode_access_token, verify_password
from app.core.totp import (
    generate_provisioning_uri,
    generate_qr_code_data_url,
    generate_recovery_codes,
    generate_totp_secret,
    hash_recovery_code,
    verify_recovery_code,
    verify_totp_code,
)
from app.db.base import get_db
from app.db.models.user import User

router = APIRouter(prefix="/api/v1/auth/totp", tags=["totp"])


@router.post("/setup", response_model=TotpSetupOut)
async def totp_setup(
    current_user: User = Depends(get_current_user),
) -> TotpSetupOut:
    """Generate a new TOTP secret, QR code, and recovery codes.

    Does NOT enable 2FA yet — the user must call /enable with a valid
    code to prove they scanned the QR successfully.
    """
    secret = generate_totp_secret()
    uri = generate_provisioning_uri(secret, current_user.username)
    qr = generate_qr_code_data_url(uri)
    codes = generate_recovery_codes()
    return TotpSetupOut(
        secret=secret,
        provisioning_uri=uri,
        qr_code_data_url=qr,
        recovery_codes=codes,
    )


@router.post("/enable", status_code=status.HTTP_200_OK)
async def totp_enable(
    body: TotpEnableRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, bool]:
    """Validate a TOTP code against the pending secret and enable 2FA.

    The frontend sends the secret it received from /setup together with
    the 6-digit code the user typed after scanning the QR.
    """
    if current_user.totp_enabled:
        raise HTTPException(status_code=400, detail="2FA is already enabled")

    if not verify_totp_code(body.secret, body.code):
        raise HTTPException(status_code=400, detail="Invalid TOTP code")

    # Persist the secret and generate/save hashed recovery codes.
    codes = body.recovery_codes if body.recovery_codes else generate_recovery_codes()
    hashed = [hash_recovery_code(c) for c in codes]
    current_user.totp_secret = body.secret
    current_user.totp_enabled = True
    current_user.totp_recovery_codes = json.dumps(hashed)
    from app.core.user_audit import record_user_event
    record_user_event(db, "two_factor_enabled", current_user.username, current_user.id, request)
    await db.commit()

    return {"enabled": True}


@router.post("/disable", status_code=status.HTTP_200_OK)
async def totp_disable(
    body: TotpDisableRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, bool]:
    """Disable 2FA — requires the current password plus a valid TOTP code."""
    enforce_auth_rate_limit(request)
    if not current_user.totp_enabled:
        raise HTTPException(status_code=400, detail="2FA is not enabled")

    if not verify_password(body.password, current_user.hashed_password):
        raise HTTPException(status_code=400, detail="Incorrect password")

    if not verify_totp_code(current_user.totp_secret or "", body.code):
        raise HTTPException(status_code=400, detail="Invalid TOTP code")

    current_user.totp_secret = None
    current_user.totp_enabled = False
    current_user.totp_recovery_codes = None
    from app.core.user_audit import record_user_event
    record_user_event(db, "two_factor_disabled", current_user.username, current_user.id, request)
    await db.commit()

    return {"enabled": False}


@router.post("/recovery-codes", response_model=TotpRecoveryCodesOut)
async def totp_regenerate_recovery_codes(
    body: TotpRegenerateRecoveryCodesRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> TotpRecoveryCodesOut:
    """Regenerate single-use recovery codes — requires current password."""
    enforce_auth_rate_limit(request)
    if not current_user.totp_enabled:
        raise HTTPException(status_code=400, detail="2FA is not enabled")

    if not verify_password(body.password, current_user.hashed_password):
        raise HTTPException(status_code=400, detail="Incorrect password")

    codes = generate_recovery_codes()
    current_user.totp_recovery_codes = json.dumps([hash_recovery_code(c) for c in codes])
    from app.core.user_audit import record_user_event
    record_user_event(db, "two_factor_recovery_codes_regenerated", current_user.username, current_user.id, request)
    await db.commit()
    return TotpRecoveryCodesOut(recovery_codes=codes)


@router.post("/verify", response_model=TokenOut)
async def totp_verify(
    body: TotpVerifyRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> TokenOut:
    """Second step of the 2FA login flow.

    Validates the TOTP code (or a recovery code) against the pending
    token issued by /auth/token, and returns a full access token.
    """
    enforce_auth_rate_limit(request)

    from app.api.routes.auth import _build_action_permissions, _build_permissions

    payload = decode_access_token(body.totp_pending_token)
    if payload is None or payload.get("purpose") != "totp_pending":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired pending token",
        )

    from sqlalchemy import select
    username = payload["sub"]
    result = await db.execute(select(User).where(User.username == username))
    user = result.scalar_one_or_none()
    if user is None or not user.is_active or not user.totp_enabled:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid user")

    if user.is_locked:
        from app.core.user_audit import record_user_event
        record_user_event(db, "login_locked", user.username, user.id, request)
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail="Account temporarily locked due to too many failed attempts",
        )

    req_ip = client_public_ip(request)
    if not is_ip_allowed_for_policy(req_ip, user.connection_policy):
        from app.core.user_audit import record_user_event
        record_user_event(db, "login_ip_blocked", user.username, user.id, request, blocked_ip=req_ip)
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: public IP address is not authorized for this account",
        )

    clean_code = body.code.strip().replace("-", "").replace(" ", "")

    # Try TOTP code first, then recovery code.
    code_valid = verify_totp_code(user.totp_secret or "", clean_code)

    if not code_valid:
        # Try recovery codes.
        stored_hashes: list[str] = json.loads(user.totp_recovery_codes or "[]")
        matched_idx = None
        for idx, h in enumerate(stored_hashes):
            if verify_recovery_code(clean_code, h):
                matched_idx = idx
                break
        if matched_idx is not None:
            # Consume the used recovery code.
            stored_hashes.pop(matched_idx)
            user.totp_recovery_codes = json.dumps(stored_hashes)
            await db.commit()
            await db.refresh(user)
            code_valid = True

    if not code_valid:
        from app.core.user_audit import record_user_event
        just_locked = record_failed_login(user)
        record_user_event(db, "login_refused", user.username, user.id, request)
        if just_locked:
            record_user_event(db, "login_locked", user.username, user.id, request)
        await db.commit()
        if just_locked:
            raise HTTPException(
                status_code=status.HTTP_423_LOCKED,
                detail="Account temporarily locked due to too many failed attempts",
            )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid TOTP code")

    if user.failed_login_attempts or user.locked_until is not None:
        clear_lockout(user)

    # Issue the real access token.
    from app.core.user_session import create_session
    from app.core.user_audit import record_user_event
    record_user_event(db, "login_accepted", user.username, user.id, request)
    token = await create_session(db, user, request, remember_me=bool(payload.get("remember_me")))
    permissions = await _build_permissions(user, db)
    actions = await _build_action_permissions(user, db)
    return TokenOut(
        access_token=token,
        token_type="bearer",
        user=UserOut.model_validate(user),
        permissions=permissions,
        actions=actions,
    )
