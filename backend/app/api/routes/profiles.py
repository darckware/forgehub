"""Profile management routes — /api/v1/profiles.

Admin-only CRUD.  Profiles define per-module permissions for non-admin
users.  Admin users (is_admin=True) bypass all profile checks.
"""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.schemas.profile import ProfileCreate, ProfileOut, ProfileUpdate
from app.core.deps import get_current_admin
from app.db.base import get_db
from app.db.models.profile import Profile, ProfileActionPermission, ProfilePermission, SENSITIVE_ACTIONS
from app.db.models.user import User

router = APIRouter(prefix="/api/v1/profiles", tags=["profiles"])


async def _get_or_404(db: AsyncSession, profile_id: uuid.UUID) -> Profile:
    result = await db.execute(
        select(Profile)
        .where(Profile.id == profile_id)
        .options(selectinload(Profile.permissions), selectinload(Profile.action_permissions))
    )
    profile = result.scalar_one_or_none()
    if profile is None:
        raise HTTPException(status_code=404, detail="Profile not found")
    return profile


async def _profile_user_counts(
    db: AsyncSession, profile_ids: list[uuid.UUID]
) -> dict[uuid.UUID, int]:
    if not profile_ids:
        return {}
    rows = await db.execute(
        select(User.profile_id, func.count(User.id))
        .where(User.profile_id.in_(profile_ids))
        .group_by(User.profile_id)
    )
    return {pid: int(cnt) for pid, cnt in rows.all() if pid is not None}


def _to_profile_out(profile: Profile, counts: dict[uuid.UUID, int]) -> ProfileOut:
    out = ProfileOut.model_validate(profile)
    out.users_count = counts.get(profile.id, 0)
    return out


@router.get("", response_model=list[ProfileOut])
async def list_profiles(
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(get_current_admin),
) -> list[ProfileOut]:
    result = await db.execute(
        select(Profile)
        .options(selectinload(Profile.permissions), selectinload(Profile.action_permissions))
        .order_by(Profile.name)
    )
    profiles = list(result.scalars().all())
    counts = await _profile_user_counts(db, [p.id for p in profiles])
    return [_to_profile_out(p, counts) for p in profiles]


@router.post("", response_model=ProfileOut, status_code=status.HTTP_201_CREATED)
async def create_profile(
    body: ProfileCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(get_current_admin),
) -> ProfileOut:
    existing = await db.execute(select(Profile).where(Profile.name == body.name))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=400, detail="Profile name already exists")

    profile = Profile(name=body.name, description=body.description)
    db.add(profile)
    await db.flush()

    for perm_in in body.permissions:
        db.add(ProfilePermission(
            profile_id=profile.id,
            module=perm_in.module,
            can_view=perm_in.can_view,
            can_query=perm_in.can_query,
            can_write=perm_in.can_write,
            can_delete=perm_in.can_delete,
        ))
    for action in body.action_permissions:
        if action.action_key not in SENSITIVE_ACTIONS:
            raise HTTPException(422, f"Unknown sensitive action: {action.action_key}")
        db.add(ProfileActionPermission(
            profile_id=profile.id, action_key=action.action_key, allowed=action.allowed
        ))

    from app.core.user_audit import record_user_event
    record_user_event(db, "profile_created", _admin.username, profile.id, request, profile_name=profile.name)
    await db.commit()
    created = await _get_or_404(db, profile.id)
    return _to_profile_out(created, await _profile_user_counts(db, [created.id]))


@router.get("/{profile_id}", response_model=ProfileOut)
async def get_profile(
    profile_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(get_current_admin),
) -> ProfileOut:
    profile = await _get_or_404(db, profile_id)
    return _to_profile_out(profile, await _profile_user_counts(db, [profile.id]))


@router.patch("/{profile_id}", response_model=ProfileOut)
async def update_profile(
    profile_id: uuid.UUID,
    body: ProfileUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(get_current_admin),
) -> ProfileOut:
    profile = await _get_or_404(db, profile_id)

    if body.name is not None and body.name != profile.name:
        dup = await db.execute(select(Profile).where(Profile.name == body.name))
        if dup.scalar_one_or_none() is not None:
            raise HTTPException(status_code=400, detail="Profile name already exists")
        profile.name = body.name
    if body.description is not None:
        profile.description = body.description

    if body.permissions is not None:
        # Full replace: delete existing then re-create
        await db.execute(
            ProfilePermission.__table__.delete().where(
                ProfilePermission.profile_id == profile_id
            )
        )
        for perm_in in body.permissions:
            db.add(ProfilePermission(
                profile_id=profile_id,
                module=perm_in.module,
                can_view=perm_in.can_view,
                can_query=perm_in.can_query,
                can_write=perm_in.can_write,
                can_delete=perm_in.can_delete,
            ))

    if body.action_permissions is not None:
        await db.execute(ProfileActionPermission.__table__.delete().where(
            ProfileActionPermission.profile_id == profile_id
        ))
        for action in body.action_permissions:
            if action.action_key not in SENSITIVE_ACTIONS:
                raise HTTPException(422, f"Unknown sensitive action: {action.action_key}")
            db.add(ProfileActionPermission(
                profile_id=profile_id, action_key=action.action_key, allowed=action.allowed
            ))

    from app.core.user_audit import record_user_event
    record_user_event(db, "profile_updated", _admin.username, profile.id, request, profile_name=profile.name)
    await db.commit()
    updated = await _get_or_404(db, profile_id)
    return _to_profile_out(updated, await _profile_user_counts(db, [updated.id]))


@router.delete("/{profile_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_profile(
    profile_id: uuid.UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(get_current_admin),
) -> None:
    profile = await _get_or_404(db, profile_id)
    from app.core.user_audit import record_user_event
    record_user_event(db, "profile_deleted", _admin.username, profile.id, request, profile_name=profile.name)
    await db.delete(profile)
    await db.commit()
