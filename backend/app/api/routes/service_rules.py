"""Pessoal -> Regras de atendimento: SemVer version control for Lara & Maia rules and SOUL.md.

Only Marcelo reads, edits, diffs, imports, and rolls back rules here (``personal_actor`` + owner check).
Each save mirrors the text into the agent's profile (``SOUL.md`` or ``ATENDIMENTO_<CANAL>.md``),
records an immutable snapshot in ``agent_rule_revisions``, and emits an audit event.
"""
from typing import Literal
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes.personal import OWNER, personal_actor
from app.api.schemas.service_rules import (
    ServiceRuleDiffLineOut,
    ServiceRuleDiffOut,
    ServiceRuleHistoryOut,
    ServiceRuleImport,
    ServiceRuleOut,
    ServiceRuleRevisionOut,
    ServiceRuleRollback,
    ServiceRuleUpdate,
)
from app.core import service_rules as rules
from app.db.base import get_db
from app.db.models.personal import AgentRuleRevision, AgentServiceRule

router = APIRouter(prefix="/api/v1/personal/service-rules", tags=["personal"])


def _owner(actor: str = Depends(personal_actor)) -> str:
    if actor != OWNER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Service rules are managed by Marcelo")
    return actor


def _out(
    agent: str,
    channel: str,
    row: AgentServiceRule | None,
    revisions_count: int = 0,
) -> ServiceRuleOut:
    target = rules.rule_file(agent, channel)
    content = row.content if row else ""
    return ServiceRuleOut(
        agent=agent,
        channel=channel,
        file_name=target.name,
        file_path=target.host_path,
        content=content,
        content_hash=row.content_hash if row else None,
        current_version=row.current_version if row else None,
        last_change_summary=row.last_change_summary if row else None,
        revisions_count=revisions_count,
        chars=len(content.strip()),
        max_chars=rules.max_chars_for(channel),
        updated_at=row.updated_at if row else None,
        updated_by=row.updated_by if row else None,
        file_state=rules.file_state(agent, channel, row),
    )


def _revision_out(rev: AgentRuleRevision) -> ServiceRuleRevisionOut:
    return ServiceRuleRevisionOut(
        id=rev.id,
        agent=rev.agent_slug,
        channel=rev.channel,
        version=rev.version,
        bump_type=rev.bump_type,  # type: ignore[arg-type]
        content_hash=rev.content_hash,
        previous_version=rev.previous_version,
        previous_hash=rev.previous_hash,
        change_summary=rev.change_summary,
        rolled_back_from_version=rev.rolled_back_from_version,
        actor=rev.actor,
        chars=len(rev.content.strip()),
        created_at=rev.created_at,
    )


def _pair(agent: str, channel: str) -> None:
    try:
        rules.check_pair(agent, channel)
    except rules.ServiceRuleError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.get("", response_model=list[ServiceRuleOut])
async def list_service_rules(
    actor: str = Depends(_owner),
    db: AsyncSession = Depends(get_db),
) -> list[ServiceRuleOut]:
    counts = await rules.count_revisions_map(db)
    return [
        _out(agent, channel, row, revisions_count=counts.get((agent, channel), 0))
        for agent, channel, row in await rules.list_rules(db)
    ]


@router.put("/{agent}/{channel}", response_model=ServiceRuleOut)
async def update_service_rule(
    agent: str,
    channel: str,
    payload: ServiceRuleUpdate,
    actor: str = Depends(_owner),
    db: AsyncSession = Depends(get_db),
) -> ServiceRuleOut:
    _pair(agent, channel)
    try:
        result = await rules.save_rule(
            db,
            agent,
            channel,
            payload.content,
            actor,
            expected_hash=payload.expected_hash,
            bump_type=payload.bump_type,
            change_summary=payload.change_summary,
        )
    except rules.ServiceRuleError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    except rules.ServiceRuleConflict as exc:
        await db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "SERVICE_RULE_CHANGED", "message": str(exc), "current_hash": exc.current_hash},
        ) from exc
    except rules.ServiceRuleFileError as exc:
        await db.rollback()
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            {"code": "SERVICE_RULE_FILE_NOT_WRITTEN", "message": str(exc)},
        ) from exc
    try:
        await db.commit()
    except Exception as exc:
        await db.rollback()
        rules.restore_file(agent, channel, result.previous_content)
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            {
                "code": "SERVICE_RULE_NOT_SAVED",
                "message": "The rules were not saved; the agent's file was put back as it was.",
            },
        ) from exc
    await db.refresh(result.row)
    rev_count = await rules.count_revisions(db, agent, channel)
    return _out(agent, channel, result.row, revisions_count=rev_count)


@router.post("/{agent}/{channel}/import-disk", response_model=ServiceRuleOut)
async def import_service_rule_from_disk(
    agent: str,
    channel: str,
    payload: ServiceRuleImport | None = None,
    actor: str = Depends(_owner),
    db: AsyncSession = Depends(get_db),
) -> ServiceRuleOut:
    _pair(agent, channel)
    try:
        result = await rules.import_from_disk(
            db,
            agent,
            channel,
            actor,
            change_summary=payload.change_summary if payload else None,
        )
    except rules.ServiceRuleError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    except rules.ServiceRuleFileNotFound as exc:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            {"code": "SERVICE_RULE_FILE_MISSING", "message": str(exc)},
        ) from exc
    except rules.ServiceRuleFileError as exc:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            {"code": "SERVICE_RULE_FILE_UNREADABLE", "message": str(exc)},
        ) from exc
    await db.commit()
    await db.refresh(result.row)
    rev_count = await rules.count_revisions(db, agent, channel)
    return _out(agent, channel, result.row, revisions_count=rev_count)


@router.get("/{agent}/{channel}/revisions", response_model=list[ServiceRuleRevisionOut])
async def list_service_rule_revisions(
    agent: str,
    channel: str,
    limit: int = Query(default=50, ge=1, le=200),
    actor: str = Depends(_owner),
    db: AsyncSession = Depends(get_db),
) -> list[ServiceRuleRevisionOut]:
    _pair(agent, channel)
    revs = await rules.list_revisions(db, agent, channel, limit=limit)
    return [_revision_out(r) for r in revs]


@router.get("/{agent}/{channel}/revisions/{revision_id}/diff", response_model=ServiceRuleDiffOut)
async def service_rule_revision_diff(
    agent: str,
    channel: str,
    revision_id: uuid.UUID,
    compare_to: Literal["previous", "current"] = Query(default="previous"),
    actor: str = Depends(_owner),
    db: AsyncSession = Depends(get_db),
) -> ServiceRuleDiffOut:
    _pair(agent, channel)
    try:
        diff = await rules.get_revision_diff(db, agent, channel, revision_id, compare_to=compare_to)
    except rules.ServiceRuleNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except rules.ServiceRuleError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    return ServiceRuleDiffOut(
        from_label=diff.from_label,
        to_label=diff.to_label,
        added_lines=diff.added_lines,
        removed_lines=diff.removed_lines,
        lines=[
            ServiceRuleDiffLineOut(
                kind=line.kind,  # type: ignore[arg-type]
                text=line.text,
                old_line=line.old_line,
                new_line=line.new_line,
            )
            for line in diff.lines
        ],
    )


@router.post("/{agent}/{channel}/rollback", response_model=ServiceRuleOut)
async def rollback_service_rule(
    agent: str,
    channel: str,
    payload: ServiceRuleRollback,
    actor: str = Depends(_owner),
    db: AsyncSession = Depends(get_db),
) -> ServiceRuleOut:
    _pair(agent, channel)
    try:
        result = await rules.rollback_rule(
            db,
            agent,
            channel,
            payload.target_revision_id,
            actor,
            expected_hash=payload.expected_hash,
            change_summary=payload.change_summary,
        )
    except rules.ServiceRuleNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except rules.ServiceRuleError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    except rules.ServiceRuleConflict as exc:
        await db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "SERVICE_RULE_CHANGED", "message": str(exc), "current_hash": exc.current_hash},
        ) from exc
    except rules.ServiceRuleFileError as exc:
        await db.rollback()
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            {"code": "SERVICE_RULE_FILE_NOT_WRITTEN", "message": str(exc)},
        ) from exc
    try:
        await db.commit()
    except Exception as exc:
        await db.rollback()
        rules.restore_file(agent, channel, result.previous_content)
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            {
                "code": "SERVICE_RULE_NOT_SAVED",
                "message": "The rollback was not saved; the agent's file was put back as it was.",
            },
        ) from exc
    await db.refresh(result.row)
    rev_count = await rules.count_revisions(db, agent, channel)
    return _out(agent, channel, result.row, revisions_count=rev_count)


@router.get("/{agent}/{channel}/history", response_model=list[ServiceRuleHistoryOut])
async def service_rule_history(
    agent: str,
    channel: str,
    actor: str = Depends(_owner),
    db: AsyncSession = Depends(get_db),
) -> list[ServiceRuleHistoryOut]:
    _pair(agent, channel)
    events = await rules.history(db, agent, channel)
    return [
        ServiceRuleHistoryOut(
            at=e.created_at,
            actor=e.actor,
            content_hash=(e.payload or {}).get("content_hash", ""),
            previous_hash=(e.payload or {}).get("previous_hash"),
            chars=int((e.payload or {}).get("chars") or 0),
            version=(e.payload or {}).get("version"),
            previous_version=(e.payload or {}).get("previous_version"),
            bump_type=(e.payload or {}).get("bump_type"),
            change_summary=(e.payload or {}).get("change_summary"),
            rolled_back_from_version=(e.payload or {}).get("rolled_back_from_version"),
        )
        for e in events
    ]
