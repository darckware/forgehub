"""Admin routes for audit export (CSV/JSON), controlled purge, and retention policies."""
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit_maintenance import (
    export_audit_events,
    get_retention_policy,
    purge_audit_events,
    set_retention_policy,
)
from app.core.deps import get_current_admin
from app.db.base import get_db
from app.db.models.user import User

router = APIRouter(prefix="/api/v1/audit-maintenance", tags=["audit-maintenance"])


class AuditPurgeRequest(BaseModel):
    older_than_days: int | None = Field(default=None, ge=1, le=3650)
    justification: str = Field(..., min_length=3, max_length=500)


class AuditRetentionRequest(BaseModel):
    retention_days: int = Field(..., ge=0, le=3650)


@router.get("/{scope}/export")
async def export_scope_audit(
    scope: str,
    format: Literal["csv", "json"] = Query(default="csv"),
    actor: str | None = Query(default=None),
    event: str | None = Query(default=None),
    older_than_days: int | None = Query(default=None, ge=1, le=3650),
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(get_current_admin),
) -> Response:
    filename, media_type, content = await export_audit_events(
        db,
        scope=scope,
        fmt=format,
        actor=actor,
        event=event,
        older_than_days=older_than_days,
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/{scope}/purge")
async def purge_scope_audit(
    scope: str,
    body: AuditPurgeRequest,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> dict:
    return await purge_audit_events(
        db,
        scope=scope,
        actor_name=admin.username,
        justification=body.justification,
        older_than_days=body.older_than_days,
    )


@router.get("/{scope}/retention")
async def get_scope_retention(
    scope: str,
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(get_current_admin),
) -> dict:
    return await get_retention_policy(db, scope)


@router.put("/{scope}/retention")
async def update_scope_retention(
    scope: str,
    body: AuditRetentionRequest,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> dict:
    return await set_retention_policy(
        db,
        scope=scope,
        retention_days=body.retention_days,
        actor_name=admin.username,
    )
