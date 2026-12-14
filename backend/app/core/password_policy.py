"""Unified Darckware password policy & history enforcement.

Standard (IDENTITY_ACCESS_AND_SECURITY_STANDARD.md):
- Length: 12..128 characters
- Complexity: uppercase, lowercase, digit, and non-alphanumeric symbol
- History: blocks reuse of the current password or any of the last 5 passwords
"""
import re
import uuid

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import verify_password
from app.db.models.user import User, UserPasswordHistory

PASSWORD_MIN_LENGTH = 12
PASSWORD_MAX_BYTES = 72
PASSWORD_HISTORY_DEPTH = 5


def validate_password_policy(password: str) -> None:
    """Validate password against the Darckware standard policy."""
    if not isinstance(password, str) or len(password) < PASSWORD_MIN_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Password must be at least {PASSWORD_MIN_LENGTH} characters long",
        )
    if len(password.encode("utf-8")) > PASSWORD_MAX_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Password must be at most {PASSWORD_MAX_BYTES} bytes long",
        )
    if not re.search(r"[A-Z]", password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must include at least one uppercase letter",
        )
    if not re.search(r"[a-z]", password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must include at least one lowercase letter",
        )
    if not re.search(r"\d", password, re.ASCII):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must include at least one number",
        )
    if not re.search(r"[^A-Za-z0-9\s]", password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must include at least one special character",
        )


async def assert_password_not_reused(
    db: AsyncSession,
    user: User,
    new_password: str,
    depth: int = PASSWORD_HISTORY_DEPTH,
) -> None:
    """Reject reuse of the current password or any of the last `depth` hashes."""
    if user.hashed_password and verify_password(new_password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"New password cannot reuse any of your last {depth} passwords",
        )

    rows = (
        await db.execute(
            select(UserPasswordHistory.hashed_password)
            .where(UserPasswordHistory.user_id == user.id)
            .order_by(UserPasswordHistory.created_at.desc())
            .limit(depth)
        )
    ).scalars().all()

    for old_hash in rows:
        if verify_password(new_password, old_hash):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"New password cannot reuse any of your last {depth} passwords",
            )


async def record_password_history(
    db: AsyncSession,
    user_id: uuid.UUID,
    hashed_password: str,
    keep: int = PASSWORD_HISTORY_DEPTH,
) -> None:
    """Append a password hash to history and prune entries older than `keep`."""
    db.add(UserPasswordHistory(user_id=user_id, hashed_password=hashed_password))
    await db.flush()

    keep_ids = (
        await db.execute(
            select(UserPasswordHistory.id)
            .where(UserPasswordHistory.user_id == user_id)
            .order_by(UserPasswordHistory.created_at.desc(), UserPasswordHistory.id.desc())
            .limit(keep)
        )
    ).scalars().all()

    if keep_ids:
        await db.execute(
            delete(UserPasswordHistory).where(
                UserPasswordHistory.user_id == user_id,
                UserPasswordHistory.id.notin_(keep_ids),
            )
        )
