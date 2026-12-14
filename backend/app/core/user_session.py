"""Creation and validation of revocable browser sessions."""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select

from app.core.agent_session import is_agent_session, request_origin
from app.core.config import settings
from app.core.security import create_access_token
from app.db.models.user_session import UserSession

SESSION_RETENTION_DAYS = 90


def session_hash(identifier: str) -> str:
    return hashlib.sha256(identifier.encode()).hexdigest()


async def create_session(db, user, request, *, agent_id=None, agent_name=None, lifetime=None, claims=None, remember_me=False):
    identifier = secrets.token_urlsafe(32)
    policy = getattr(user, "connection_policy", None) if agent_id is None else None
    lifetime = lifetime or session_lifetime(remember_me, policy)
    max_concurrent = 1 if (policy and policy.get("concurrency") == "single") else settings.SESSION_MAX_CONCURRENT
    if agent_id is None and max_concurrent:
        from app.db.models.user import User
        await db.execute(select(User.id).where(User.id == user.id).with_for_update())
        active = (await db.execute(select(UserSession).where(
            UserSession.user_id == user.id, UserSession.is_active.is_(True),
            UserSession.expires_at > datetime.now(timezone.utc),
        ).order_by(UserSession.created_at, UserSession.id))).scalars().all()
        for old in active[:max(0, len(active) - max_concurrent + 1)]:
            old.is_active = False
            from app.core.user_audit import record_user_event
            record_user_event(db, "session_revoked", user.username, user.id, request, session_id=str(old.id))
    origin = request_origin(request)
    db.add(UserSession(user_id=None if agent_id else user.id, agent_id=agent_id, token_hash=session_hash(identifier),
                       ip_address=origin["ip_address"], user_agent=origin["user_agent"],
                       device_summary=origin["user_agent"], agent_name=agent_name, remember_me=remember_me,
                       expires_at=datetime.now(timezone.utc) + lifetime))
    await db.commit()
    return create_access_token(user.username, expires_delta=lifetime,
                               extra_claims={**(claims or {}), "sid": identifier})


async def session_is_live(db, payload):
    identifier = payload.get("sid")
    if identifier is None:
        # A JWT from before sessions has no row to revoke; /auth/me moves it to one.
        from app.db.models.user import User
        return await db.scalar(select(User.is_active).where(User.username == payload.get("sub"))) is True
    if not isinstance(identifier, str) or len(identifier) > 128:
        return False
    from app.db.models.user import User
    query = select(UserSession).where(
        UserSession.token_hash == session_hash(identifier), UserSession.is_active.is_(True),
        UserSession.expires_at > datetime.now(timezone.utc),
    )
    if is_agent_session(payload):
        query = query.where(UserSession.agent_id == payload.get("agent_id"))
    else:
        query = query.join(User, User.id == UserSession.user_id).where(
            User.username == payload.get("sub"), User.is_active.is_(True))
    row = (await db.execute(query)).scalar_one_or_none()
    if row is None:
        return False
    now = datetime.now(timezone.utc)
    if row.last_activity_at < now - timedelta(minutes=5):
        row.last_activity_at = now
        await db.commit()
    return True


async def purge_old_sessions(db):
    """Drops sessions that ended over SESSION_RETENTION_DAYS ago; the access audit keeps the history."""
    limit = datetime.now(timezone.utc) - timedelta(days=SESSION_RETENTION_DAYS)
    result = await db.execute(delete(UserSession).where(UserSession.expires_at < limit))
    await db.commit()
    return result.rowcount


def session_lifetime(remember_me, policy: dict | None = None):
    if (
        policy
        and isinstance(policy.get("timeout_hours"), int)
        and not isinstance(policy.get("timeout_hours"), bool)
        and policy["timeout_hours"] > 0
    ):
        return timedelta(hours=policy["timeout_hours"])
    if remember_me:
        return timedelta(days=settings.SESSION_REMEMBER_DAYS)
    return timedelta(minutes=settings.SESSION_TIMEOUT_MINUTES)


async def refresh_session(db, identifier, policy: dict | None = None):
    now = datetime.now(timezone.utc)
    row = (await db.execute(select(UserSession).where(
        UserSession.token_hash == session_hash(identifier), UserSession.is_active.is_(True),
        UserSession.expires_at > now,
    ).with_for_update())).scalar_one_or_none()
    if row is None:
        return None
    lifetime = session_lifetime(row.remember_me, policy)
    row.expires_at = now + lifetime
    await db.commit()
    return lifetime
