"""Unified Darckware audit export, manual purge, and automatic retention service."""
from __future__ import annotations

import csv
import io
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.governance import AuditEvent, AuditRetentionPolicy

AUDIT_SCOPES: dict[str, tuple[str, ...]] = {
    "user_access": ("user_access",),
    "controlled_browser": ("controlled_browser", "controlled_browser_policy"),
}

_PRIMARY_ENTITY_TYPE: dict[str, str] = {
    "user_access": "user_access",
    "controlled_browser": "controlled_browser_policy",
}

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def resolve_scope_entity_types(scope: str) -> tuple[str, ...]:
    entity_types = AUDIT_SCOPES.get(scope)
    if not entity_types:
        raise HTTPException(status_code=404, detail=f"Unknown audit scope: {scope}")
    return entity_types


def _safe_csv_cell(value: object) -> str:
    text = "" if value is None else str(value)
    if text and text[0] in _FORMULA_PREFIXES:
        return "'" + text
    return text


async def export_audit_events(
    db: AsyncSession,
    *,
    scope: str,
    fmt: Literal["csv", "json"],
    actor: str | None = None,
    event: str | None = None,
    older_than_days: int | None = None,
    limit: int = 10_000,
) -> tuple[str, str, bytes]:
    """Export audit events for `scope` as UTF-8-BOM CSV or structured JSON."""
    entity_types = resolve_scope_entity_types(scope)
    stmt = select(AuditEvent).where(AuditEvent.entity_type.in_(entity_types))
    if actor:
        stmt = stmt.where(AuditEvent.actor.ilike(f"%{actor.strip()}%"))
    if event:
        stmt = stmt.where(AuditEvent.event_type == event.strip())
    if older_than_days is not None and older_than_days > 0:
        cutoff = datetime.now(timezone.utc) - timedelta(days=older_than_days)
        stmt = stmt.where(AuditEvent.created_at < cutoff)
    stmt = stmt.order_by(AuditEvent.created_at.desc()).limit(limit)

    rows = (await db.execute(stmt)).scalars().all()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")

    if fmt == "json":
        payload = {
            "scope": scope,
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "count": len(rows),
            "filters": {
                "actor": actor or None,
                "event": event or None,
                "older_than_days": older_than_days,
            },
            "events": [
                {
                    "id": str(r.id),
                    "entity_type": r.entity_type,
                    "entity_id": str(r.entity_id),
                    "event_type": r.event_type,
                    "actor": r.actor,
                    "payload": r.payload or {},
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                }
                for r in rows
            ],
        }
        body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        return f"forgehub-audit-{scope}-{stamp}.json", "application/json; charset=utf-8", body

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["created_at", "scope", "event_type", "actor", "entity_type", "entity_id", "details_json"])
    for r in rows:
        writer.writerow([
            _safe_csv_cell(r.created_at.isoformat() if r.created_at else ""),
            _safe_csv_cell(scope),
            _safe_csv_cell(r.event_type),
            _safe_csv_cell(r.actor),
            _safe_csv_cell(r.entity_type),
            _safe_csv_cell(str(r.entity_id)),
            _safe_csv_cell(json.dumps(r.payload or {}, ensure_ascii=False)),
        ])
    # UTF-8 BOM so Microsoft Excel opens Portuguese accents cleanly.
    return f"forgehub-audit-{scope}-{stamp}.csv", "text/csv; charset=utf-8", buf.getvalue().encode("utf-8-sig")


async def purge_audit_events(
    db: AsyncSession,
    *,
    scope: str,
    actor_name: str,
    justification: str,
    older_than_days: int | None = None,
) -> dict:
    """Purge matching audit events and record a residual `audit_purged` event."""
    entity_types = resolve_scope_entity_types(scope)
    clean_reason = (justification or "").strip()
    if len(clean_reason) < 3:
        raise HTTPException(status_code=400, detail="Justification is required (min 3 characters)")

    del_stmt = delete(AuditEvent).where(AuditEvent.entity_type.in_(entity_types))
    if older_than_days is not None and older_than_days > 0:
        cutoff = datetime.now(timezone.utc) - timedelta(days=older_than_days)
        del_stmt = del_stmt.where(AuditEvent.created_at < cutoff)

    result = await db.execute(del_stmt)
    deleted_count = int(result.rowcount or 0)

    # Record a residual audit event so every purge remains traceable.
    db.add(
        AuditEvent(
            entity_type=_PRIMARY_ENTITY_TYPE[scope],
            entity_id=uuid.uuid5(uuid.NAMESPACE_DNS, f"forgehub.audit_purge.{scope}"),
            event_type="audit_purged",
            actor=actor_name[:150],
            payload={
                "scope": scope,
                "deleted_count": deleted_count,
                "older_than_days": older_than_days,
                "justification": clean_reason,
            },
        )
    )

    policy = await db.get(AuditRetentionPolicy, scope)
    now = datetime.now(timezone.utc)
    if policy is not None:
        policy.last_purged_at = now
    await db.commit()

    return {
        "scope": scope,
        "deleted_count": deleted_count,
        "older_than_days": older_than_days,
        "purged_at": now.isoformat(),
    }


async def get_retention_policy(db: AsyncSession, scope: str) -> dict:
    resolve_scope_entity_types(scope)
    policy = await db.get(AuditRetentionPolicy, scope)
    return {
        "scope": scope,
        "retention_days": policy.retention_days if policy else 0,
        "last_purged_at": policy.last_purged_at.isoformat() if policy and policy.last_purged_at else None,
        "updated_by": policy.updated_by if policy else None,
        "updated_at": policy.updated_at.isoformat() if policy and policy.updated_at else None,
    }


async def set_retention_policy(
    db: AsyncSession,
    *,
    scope: str,
    retention_days: int,
    actor_name: str,
) -> dict:
    resolve_scope_entity_types(scope)
    if retention_days != 0 and not (7 <= retention_days <= 3650):
        raise HTTPException(status_code=400, detail="retention_days must be 0 (disabled) or between 7 and 3650")

    policy = await db.get(AuditRetentionPolicy, scope)
    now = datetime.now(timezone.utc)
    if policy is None:
        policy = AuditRetentionPolicy(
            scope=scope,
            retention_days=retention_days,
            updated_by=actor_name[:150],
            updated_at=now,
        )
        db.add(policy)
    else:
        policy.retention_days = retention_days
        policy.updated_by = actor_name[:150]
        policy.updated_at = now

    await db.commit()
    await db.refresh(policy)
    return {
        "scope": scope,
        "retention_days": policy.retention_days,
        "last_purged_at": policy.last_purged_at.isoformat() if policy.last_purged_at else None,
        "updated_by": policy.updated_by,
        "updated_at": policy.updated_at.isoformat() if policy.updated_at else None,
    }


async def run_due_audit_retentions(db: AsyncSession) -> int:
    """Execute scheduled retention purges for all scopes with retention_days > 0."""
    policies = (
        await db.execute(select(AuditRetentionPolicy).where(AuditRetentionPolicy.retention_days > 0))
    ).scalars().all()
    total_deleted = 0
    for policy in policies:
        if policy.scope not in AUDIT_SCOPES:
            continue
        entity_types = AUDIT_SCOPES[policy.scope]
        cutoff = datetime.now(timezone.utc) - timedelta(days=policy.retention_days)
        res = await db.execute(
            delete(AuditEvent).where(
                AuditEvent.entity_type.in_(entity_types),
                AuditEvent.created_at < cutoff,
            )
        )
        deleted = int(res.rowcount or 0)
        if deleted > 0:
            db.add(
                AuditEvent(
                    entity_type=_PRIMARY_ENTITY_TYPE[policy.scope],
                    entity_id=uuid.uuid5(uuid.NAMESPACE_DNS, f"forgehub.audit_purge.{policy.scope}"),
                    event_type="audit_purged",
                    actor="system:retention",
                    payload={
                        "scope": policy.scope,
                        "deleted_count": deleted,
                        "older_than_days": policy.retention_days,
                        "justification": f"Automatic retention purge (> {policy.retention_days} days)",
                    },
                )
            )
            policy.last_purged_at = datetime.now(timezone.utc)
            total_deleted += deleted
    if total_deleted > 0:
        await db.commit()
    return total_deleted
