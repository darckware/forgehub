"""User management routes — /api/v1/users.

Admin-only CRUD.  GET /api/v1/users/me is the self-service endpoint (any
authenticated user).
"""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas.user import (
    AdminReset2FARequest,
    BlockIpRequest,
    ChangePasswordRequest,
    SelfUserUpdate,
    UserCreate,
    UserOut,
    UserUpdate,
)
from app.core.auth_rate_limit import clear_lockout, enforce_auth_rate_limit
from app.core.config import settings
from app.core.connection_policy import (
    client_public_ip,
    is_ip_allowed_for_policy,
    normalize_connection_policy,
    parse_allowed_ip_ranges,
)
from app.core.deps import get_current_admin, get_current_user, oauth2_scheme
from app.core.password_policy import (
    assert_password_not_reused,
    record_password_history,
    validate_password_policy,
)
from app.core.security import decode_access_token, hash_password, verify_password
from app.db.base import get_db
from app.db.models.user import User

router = APIRouter(prefix="/api/v1/users", tags=["users"])


async def _active_admin_count(db: AsyncSession) -> int:
    res = await db.execute(
        select(func.count(User.id)).where(User.is_admin.is_(True), User.is_active.is_(True))
    )
    return int(res.scalar_one() or 0)


async def _ensure_unique_email(
    db: AsyncSession, email: str | None, exclude_user_id: uuid.UUID | None = None
) -> str | None:
    if email is None:
        return None
    cleaned = email.strip() or None
    if cleaned is None:
        return None
    stmt = select(User).where(func.lower(User.email) == cleaned.lower())
    if exclude_user_id is not None:
        stmt = stmt.where(User.id != exclude_user_id)
    if (await db.execute(stmt)).scalar_one_or_none() is not None:
        raise HTTPException(status_code=400, detail="Email already in use")
    return cleaned


@router.get("", response_model=list[UserOut])
async def list_users(
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(get_current_admin),
) -> list[UserOut]:
    result = await db.execute(select(User).order_by(User.username))
    return [UserOut.model_validate(u) for u in result.scalars().all()]


def _resolve_user_type_and_admin(
    requested_type: str | None,
    requested_admin: bool | None,
    *,
    current_type: str = "user",
    current_admin: bool = False,
) -> tuple[str, bool]:
    """Keep user_type ('admin' | 'user' | 'agent') and is_admin strictly synchronized.

    Security invariant (IDENTITY_ACCESS_AND_SECURITY_STANDARD.md):
    an 'agent' account can NEVER hold admin privileges.
    """
    if requested_type == "agent" and requested_admin is True:
        raise HTTPException(status_code=400, detail="Agent accounts cannot hold administrator privileges")
    if requested_type is not None:
        return requested_type, (requested_type == "admin")
    if requested_admin is not None:
        if requested_admin:
            return "admin", True
        return ("user" if current_type == "admin" else current_type), False
    return current_type, current_admin


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def create_user(
    body: UserCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(get_current_admin),
) -> UserOut:
    validate_password_policy(body.password)
    existing = await db.execute(select(User).where(User.username == body.username))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=400, detail="Username already taken")
    cleaned_email = await _ensure_unique_email(db, body.email)
    resolved_type, resolved_admin = _resolve_user_type_and_admin(body.user_type, body.is_admin)
    if body.forgeauth_identity_id is not None:
        if resolved_type == "agent":
            raise HTTPException(status_code=400, detail="Agent accounts cannot be linked to ForgeAuth human SSO")
        dup = (await db.execute(select(User).where(User.forgeauth_identity_id == body.forgeauth_identity_id))).scalar_one_or_none()
        if dup is not None:
            raise HTTPException(status_code=409, detail="ForgeAuth identity is already linked to another user")
    conn_policy = normalize_connection_policy(body.connection_policy.model_dump() if body.connection_policy else None)
    pw_hash = hash_password(body.password)
    user = User(
        username=body.username,
        hashed_password=pw_hash,
        email=cleaned_email,
        forgeauth_identity_id=body.forgeauth_identity_id,
        full_name=body.full_name, phone=body.phone, job_title=body.job_title, department=body.department,
        avatar_data_url=body.avatar_data_url,
        is_active=body.is_active,
        profile_id=None if resolved_admin else body.profile_id,
        is_admin=resolved_admin,
        user_type=resolved_type,
        must_change_password=body.must_change_password,
        connection_policy=conn_policy,
        ui_language=settings.DEFAULT_UI_LANGUAGE,
    )
    db.add(user)
    await db.flush()
    await record_password_history(db, user.id, pw_hash)
    from app.core.user_audit import record_user_event
    record_user_event(db, "user_created", _admin.username, user.id, request, username=user.username, user_type=resolved_type)
    await db.commit()
    await db.refresh(user)
    return UserOut.model_validate(user)


@router.get("/me", response_model=UserOut)
async def get_me(current_user: User = Depends(get_current_user)) -> UserOut:
    return UserOut.model_validate(current_user)


@router.patch("/me", response_model=UserOut)
async def update_me(
    body: SelfUserUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> UserOut:
    """Self-service profile edit -- any authenticated user, not just admins
    (unlike PATCH /{user_id} below). Deliberately can't touch
    password/is_admin/is_active/profile_id -- see SelfUserUpdate."""
    data = body.model_dump(exclude_unset=True)
    if "email" in data:
        data["email"] = await _ensure_unique_email(db, data["email"], exclude_user_id=current_user.id)
    for k, v in data.items():
        setattr(current_user, k, v)
    await db.commit()
    await db.refresh(current_user)
    return UserOut.model_validate(current_user)


@router.post("/me/change-password", status_code=status.HTTP_204_NO_CONTENT)
async def change_my_password(
    body: ChangePasswordRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    token: str = Depends(oauth2_scheme),
) -> None:
    enforce_auth_rate_limit(request)
    if not verify_password(body.current_password, current_user.hashed_password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect")
    validate_password_policy(body.new_password)
    await assert_password_not_reused(db, current_user, body.new_password)

    # Ensure pre-existing users' current hash is present in history before overwriting.
    from app.db.models.user import UserPasswordHistory
    existing_hist = (
        await db.execute(
            select(UserPasswordHistory.id).where(
                UserPasswordHistory.user_id == current_user.id,
                UserPasswordHistory.hashed_password == current_user.hashed_password,
            ).limit(1)
        )
    ).scalar_one_or_none()
    if existing_hist is None:
        await record_password_history(db, current_user.id, current_user.hashed_password)

    new_hash = hash_password(body.new_password)
    current_user.hashed_password = new_hash
    current_user.must_change_password = False
    await record_password_history(db, current_user.id, new_hash)

    # Revoke all OTHER active sessions for this user (keep current session alive).
    from sqlalchemy import update
    from app.core.user_session import session_hash
    from app.db.models.user_session import UserSession
    payload = decode_access_token(token) or {}
    current_hash = session_hash(payload["sid"]) if payload.get("sid") else None
    revoke_stmt = update(UserSession).where(
        UserSession.user_id == current_user.id,
        UserSession.is_active.is_(True),
    )
    if current_hash:
        revoke_stmt = revoke_stmt.where(UserSession.token_hash != current_hash)
    await db.execute(revoke_stmt.values(is_active=False))

    from app.core.user_audit import record_user_event
    record_user_event(db, "password_changed", current_user.username, current_user.id, request)
    await db.commit()


@router.get("/{user_id}", response_model=UserOut)
async def get_user(
    user_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(get_current_admin),
) -> UserOut:
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return UserOut.model_validate(user)


@router.patch("/{user_id}", response_model=UserOut)
async def update_user(
    user_id: uuid.UUID,
    body: UserUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(get_current_admin),
) -> UserOut:
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    data = body.model_dump(exclude_unset=True)
    if data.get("username") and data["username"] != user.username:
        existing = (await db.execute(select(User).where(User.username == data["username"]))).scalar_one_or_none()
        if existing is not None:
            raise HTTPException(status_code=400, detail="Username already taken")
    if "email" in data:
        data["email"] = await _ensure_unique_email(db, data["email"], exclude_user_id=user.id)
    if "connection_policy" in data:
        normalized_policy = normalize_connection_policy(data["connection_policy"])
        if user.id == _admin.id and (
            normalized_policy.get("allowed_ip_ranges") or normalized_policy.get("blocked_ip_ranges")
        ):
            if not is_ip_allowed_for_policy(client_public_ip(request), normalized_policy):
                raise HTTPException(
                    status_code=400,
                    detail="Cannot save an IP restriction that excludes your current IP address",
                )
        data["connection_policy"] = normalized_policy
    if "user_type" in data or "is_admin" in data:
        next_type, next_admin = _resolve_user_type_and_admin(
            data.get("user_type"),
            data.get("is_admin"),
            current_type=user.user_type,
            current_admin=user.is_admin,
        )
        if user.id == _admin.id and next_type != user.user_type:
            raise HTTPException(status_code=400, detail="Cannot change your own user type")
        data["user_type"] = next_type
        data["is_admin"] = next_admin
        if next_admin:
            data["profile_id"] = None
    if user.is_admin and user.is_active:
        next_is_admin = data.get("is_admin", user.is_admin)
        next_is_active = data.get("is_active", user.is_active)
        if (not next_is_admin or not next_is_active) and await _active_admin_count(db) <= 1:
            raise HTTPException(
                status_code=400,
                detail="Cannot demote or deactivate the last active administrator",
            )
    from sqlalchemy import update
    from app.core.user_audit import record_user_event
    from app.db.models.user_session import UserSession
    prev_active = user.is_active
    if "profile_id" in data and data["profile_id"] != user.profile_id:
        record_user_event(db, "profile_changed", _admin.username, user.id, request)
    if "forgeauth_identity_id" in data:
        new_fa_id = data["forgeauth_identity_id"]
        effective_type = data.get("user_type", user.user_type)
        if new_fa_id is not None:
            if effective_type == "agent":
                raise HTTPException(status_code=400, detail="Agent accounts cannot be linked to ForgeAuth human SSO")
            dup = (
                await db.execute(
                    select(User).where(User.forgeauth_identity_id == new_fa_id, User.id != user.id)
                )
            ).scalar_one_or_none()
            if dup is not None:
                raise HTTPException(status_code=409, detail="ForgeAuth identity is already linked to another user")
        if new_fa_id != user.forgeauth_identity_id:
            record_user_event(
                db,
                "forgeauth_link_updated",
                _admin.username,
                user.id,
                request,
                linked=new_fa_id is not None,
            )
    has_explicit_mcp = "must_change_password" in data and data["must_change_password"] is not None
    if "password" in data:
        raw_password = data.pop("password")
        if raw_password is not None:
            validate_password_policy(raw_password)
            new_hash = hash_password(raw_password)
            user.hashed_password = new_hash
            clear_lockout(user)
            await record_password_history(db, user.id, new_hash)
            await db.execute(update(UserSession).where(UserSession.user_id == user.id).values(is_active=False))
            record_user_event(db, "password_admin_reset", _admin.username, user.id, request)
            if not has_explicit_mcp:
                user.must_change_password = True
    for k, v in data.items():
        if k in {"username", "is_admin", "user_type", "is_active", "must_change_password"} and v is None:
            continue
        setattr(user, k, v)
    if isinstance(user.connection_policy, dict):
        if user.connection_policy.get("concurrency") == "single":
            active_sessions = (
                await db.execute(
                    select(UserSession)
                    .where(UserSession.user_id == user.id, UserSession.is_active.is_(True))
                    .order_by(UserSession.created_at.desc(), UserSession.id.desc())
                )
            ).scalars().all()
            for stale_session in active_sessions[1:]:
                stale_session.is_active = False
        if user.connection_policy.get("blocked_ip_ranges") or user.connection_policy.get("allowed_ip_ranges"):
            active_sessions = (
                await db.execute(
                    select(UserSession).where(
                        UserSession.user_id == user.id,
                        UserSession.is_active.is_(True),
                    )
                )
            ).scalars().all()
            for sess in active_sessions:
                if sess.ip_address and not is_ip_allowed_for_policy(sess.ip_address, user.connection_policy):
                    sess.is_active = False
    if user.is_active != prev_active:
        if not user.is_active:
            await db.execute(update(UserSession).where(UserSession.user_id == user.id).values(is_active=False))
        record_user_event(
            db,
            "user_activated" if user.is_active else "user_deactivated",
            _admin.username,
            user.id,
            request,
        )
    else:
        record_user_event(db, "user_updated", _admin.username, user.id, request)
    await db.commit()
    await db.refresh(user)
    return UserOut.model_validate(user)


@router.post("/{user_id}/unlock", response_model=UserOut)
async def admin_unlock_user(
    user_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_admin: User = Depends(get_current_admin),
) -> UserOut:
    """Clear temporary login lockout for a user."""
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    clear_lockout(user)
    from app.core.user_audit import record_user_event
    record_user_event(db, "user_unlocked", current_admin.username, user.id, request)
    await db.commit()
    await db.refresh(user)
    return UserOut.model_validate(user)


@router.post("/{user_id}/reset-2fa", response_model=UserOut)
async def admin_reset_user_2fa(
    user_id: uuid.UUID,
    body: AdminReset2FARequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_admin: User = Depends(get_current_admin),
) -> UserOut:
    """Disable 2FA for a user (admin recovery), revoking all active sessions."""
    justification = body.justification.strip()
    if len(justification) < 3:
        raise HTTPException(status_code=400, detail="Justification is required (min 3 characters)")
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if not user.totp_enabled:
        raise HTTPException(status_code=400, detail="2FA is not enabled for this user")

    from sqlalchemy import update
    from app.core.user_audit import record_user_event
    from app.db.models.user_session import UserSession

    user.totp_secret = None
    user.totp_enabled = False
    user.totp_recovery_codes = None
    await db.execute(update(UserSession).where(UserSession.user_id == user_id).values(is_active=False))
    record_user_event(
        db,
        "two_factor_admin_reset",
        current_admin.username,
        user.id,
        request,
        justification=justification,
    )
    await db.commit()
    await db.refresh(user)
    return UserOut.model_validate(user)


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(
    user_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_admin: User = Depends(get_current_admin),
) -> None:
    if user_id == current_admin.id:
        raise HTTPException(status_code=400, detail="Cannot delete yourself")
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if user.is_admin and user.is_active and await _active_admin_count(db) <= 1:
        raise HTTPException(status_code=400, detail="Cannot delete the last active administrator")
    from app.core.user_audit import record_user_event
    record_user_event(db, "user_deleted", current_admin.username, user.id, request, username=user.username)
    await db.delete(user)
    await db.commit()


@router.get("/{user_id}/sessions")
async def list_user_sessions(user_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                             current_user: User = Depends(get_current_user), token: str = Depends(oauth2_scheme)):
    from app.db.models.user_session import UserSession
    from app.core.security import decode_access_token
    from app.core.user_session import session_hash
    payload = decode_access_token(token) or {}
    current_hash = session_hash(payload["sid"]) if payload.get("sid") else None
    if current_user.id != user_id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required")
    rows = (await db.execute(select(UserSession).where(UserSession.user_id == user_id)
                             .order_by(UserSession.created_at.desc()))).scalars().all()
    return [{"id": str(row.id), "ip_address": row.ip_address, "user_agent": row.user_agent,
             "device_summary": row.device_summary, "agent_name": row.agent_name,
             "remember_me": row.remember_me, "is_active": row.is_active, "is_current": row.token_hash == current_hash,
             "created_at": row.created_at, "last_activity_at": row.last_activity_at,
             "expires_at": row.expires_at} for row in rows]


@router.delete("/{user_id}/sessions/{session_id}", status_code=204)
async def revoke_user_session(user_id: uuid.UUID, session_id: uuid.UUID, request: Request,
                              db: AsyncSession = Depends(get_db),
                              current_user: User = Depends(get_current_user)):
    from app.db.models.user_session import UserSession
    if current_user.id != user_id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required")
    row = await db.get(UserSession, session_id)
    if row is None or row.user_id != user_id:
        raise HTTPException(status_code=404, detail="Session not found")
    row.is_active = False
    from app.core.user_audit import record_user_event
    record_user_event(db, "session_revoked", current_user.username, user_id, request, session_id=str(session_id))
    await db.commit()


@router.delete("/{user_id}/sessions", status_code=204)
async def revoke_user_sessions(user_id: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db),
                               current_user: User = Depends(get_current_user)):
    from sqlalchemy import update
    from app.db.models.user_session import UserSession
    if current_user.id != user_id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required")
    await db.execute(update(UserSession).where(UserSession.user_id == user_id).values(is_active=False))
    from app.core.user_audit import record_user_event
    record_user_event(db, "sessions_revoked", current_user.username, user_id, request)
    await db.commit()


@router.post("/{user_id}/connections/block-ip")
async def block_user_ip(
    user_id: uuid.UUID,
    body: BlockIpRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Block a public IP/CIDR for a user and immediately revoke active sessions from that IP."""
    from app.core.user_audit import record_user_event
    from app.db.models.user_session import UserSession

    if current_user.id != user_id and not current_user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required")
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    targets = parse_allowed_ip_ranges([body.ip_address])
    if not targets:
        raise HTTPException(status_code=400, detail="Valid public IP or CIDR is required")

    policy = normalize_connection_policy(user.connection_policy if isinstance(user.connection_policy, dict) else None)
    blocked = list(policy.get("blocked_ip_ranges") or [])
    for entry in targets:
        if entry not in blocked:
            blocked.append(entry)
    next_policy = normalize_connection_policy({**policy, "blocked_ip_ranges": blocked})

    if user.id == current_user.id and not is_ip_allowed_for_policy(client_public_ip(request), next_policy):
        raise HTTPException(
            status_code=400,
            detail="Cannot block your current IP address",
        )

    user.connection_policy = next_policy
    active_sessions = (
        await db.execute(
            select(UserSession).where(
                UserSession.user_id == user.id,
                UserSession.is_active.is_(True),
            )
        )
    ).scalars().all()
    revoked_count = 0
    for sess in active_sessions:
        if sess.ip_address and not is_ip_allowed_for_policy(sess.ip_address, next_policy):
            sess.is_active = False
            revoked_count += 1

    record_user_event(
        db,
        "ip_blocked",
        current_user.username,
        user.id,
        request,
        blocked_ip=targets[0],
        revoked_sessions=revoked_count,
    )
    await db.commit()
    return {"connection_policy": next_policy, "revoked_sessions": revoked_count}


@router.get("/audit/events")
async def list_user_audit(event: str | None = None, actor: str | None = None,
                          db: AsyncSession = Depends(get_db),
                          _admin: User = Depends(get_current_admin)):
    from app.db.models.governance import AuditEvent
    query = select(AuditEvent).where(AuditEvent.entity_type == "user_access")
    if event:
        query = query.where(AuditEvent.event_type == event)
    if actor:
        query = query.where(AuditEvent.actor.ilike(f"%{actor}%"))
    rows = (await db.execute(query.order_by(AuditEvent.created_at.desc()).limit(200))).scalars().all()
    return [{"id": str(row.id), "user_id": str(row.entity_id), "event": row.event_type,
             "actor": row.actor, "details": row.payload, "created_at": row.created_at} for row in rows]
