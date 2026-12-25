"""API routes for Security CVEs & GitHub Dependabot monitoring (/api/v1/security-cves)."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import case, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_admin, require_perm
from app.core.forgevault import VaultUnavailable
from app.core.security_cves import (
    SyncAlreadyRunningError,
    TokenResolutionError,
    _sanitize_error,
    discover_github_repos,
    ensure_default_repos,
    get_or_create_config,
    run_security_cve_sync,
    store_github_token_in_vault,
    test_github_connection,
    validate_github_slug,
    validate_vault_secret_name,
)
from app.db.base import get_db
from app.db.models.project import Project
from app.db.models.security_cve import (
    SecurityCveAlert,
    SecurityCveConfig,
    SecurityMonitoredRepo,
    SecuritySyncRun,
)
from app.db.models.user import User

router = APIRouter(prefix="/api/v1/security-cves", tags=["security-cves"])

RepoCategory = Literal["site", "platform", "product", "client", "other"]


class SecurityCveConfigOut(BaseModel):
    vault_secret_name: str
    github_org: str
    auto_sync_enabled: bool
    sync_interval_hours: int
    notify_on_critical_high: bool
    last_sync_at: datetime | None
    last_auto_sync_at: datetime | None
    last_test_at: datetime | None
    last_test_ok: bool | None
    last_test_message: str | None


class SecurityCveConfigUpdateIn(BaseModel):
    vault_secret_name: str | None = Field(default=None, min_length=3, max_length=120)
    github_org: str | None = Field(default=None, min_length=1, max_length=120)
    auto_sync_enabled: bool | None = None
    sync_interval_hours: int | None = Field(default=None, ge=1, le=720)
    notify_on_critical_high: bool | None = None


class VaultTokenStoreIn(BaseModel):
    token: str = Field(min_length=10, max_length=500)
    vault_secret_name: str | None = Field(default=None, min_length=3, max_length=120)


class VaultTokenStoreOut(BaseModel):
    stored: bool
    vault_secret_name: str
    vault_secret_id: str


class ConnectionTestOut(BaseModel):
    ok: bool
    source: str | None
    vault_secret_name: str
    message: str
    rate_limit_remaining: int | None
    github_login: str | None


class MonitoredRepoOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID | None
    owner: str
    repo: str
    full_name: str
    display_name: str
    category: str
    visibility: str
    enabled: bool
    last_synced_at: datetime | None
    last_sync_status: str
    last_error: str | None
    open_count: int
    critical_count: int
    high_count: int
    medium_count: int
    low_count: int
    fixed_count: int
    dismissed_count: int
    github_dependabot_url: str


class MonitoredRepoCreateIn(BaseModel):
    owner: str = Field(min_length=1, max_length=120)
    repo: str = Field(min_length=1, max_length=160)
    display_name: str = Field(min_length=1, max_length=180)
    category: RepoCategory = "product"
    visibility: Literal["private", "public", "unknown"] = "unknown"
    project_id: uuid.UUID | None = None
    enabled: bool = True


class MonitoredRepoUpdateIn(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=180)
    category: RepoCategory | None = None
    project_id: uuid.UUID | None = None
    enabled: bool | None = None


class SecurityAlertOut(BaseModel):
    id: uuid.UUID
    repo_id: uuid.UUID
    repo_full_name: str
    repo_display_name: str
    repo_category: str
    github_alert_number: int
    state: str
    severity: str
    cve_id: str | None
    ghsa_id: str | None
    package_name: str
    ecosystem: str
    manifest_path: str | None
    vulnerable_range: str | None
    patched_version: str | None
    cvss_score: float | None
    summary: str | None
    html_url: str | None
    first_detected_at: datetime | None
    fixed_at: datetime | None
    dismissed_at: datetime | None
    last_seen_at: datetime


class SecurityAlertsPageOut(BaseModel):
    items: list[SecurityAlertOut]
    total: int
    limit: int
    offset: int


class SecuritySyncRunOut(BaseModel):
    id: uuid.UUID
    trigger: str
    triggered_by: str | None
    status: str
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int | None
    repos_synced: int
    repos_failed: int
    alerts_total_open: int
    new_alerts_count: int
    fixed_alerts_count: int
    error_summary: str | None


class SecurityOverviewOut(BaseModel):
    total_repos: int
    enabled_repos: int
    clean_repos: int
    affected_repos: int
    error_repos: int
    open_total: int
    critical_open: int
    high_open: int
    medium_open: int
    low_open: int
    fixed_total: int
    dismissed_total: int
    last_sync_at: datetime | None
    auto_sync_enabled: bool
    sync_interval_hours: int
    vault_secret_name: str
    last_test_ok: bool | None


def _to_repo_out(r: SecurityMonitoredRepo) -> MonitoredRepoOut:
    return MonitoredRepoOut(
        id=r.id,
        project_id=r.project_id,
        owner=r.owner,
        repo=r.repo,
        full_name=f"{r.owner}/{r.repo}",
        display_name=r.display_name,
        category=r.category,
        visibility=r.visibility,
        enabled=r.enabled,
        last_synced_at=r.last_synced_at,
        last_sync_status=r.last_sync_status,
        last_error=r.last_error,
        open_count=r.open_count,
        critical_count=r.critical_count,
        high_count=r.high_count,
        medium_count=r.medium_count,
        low_count=r.low_count,
        fixed_count=r.fixed_count,
        dismissed_count=r.dismissed_count,
        github_dependabot_url=f"https://github.com/{r.owner}/{r.repo}/security/dependabot",
    )


def _to_config_out(c: SecurityCveConfig) -> SecurityCveConfigOut:
    return SecurityCveConfigOut(
        vault_secret_name=c.vault_secret_name,
        github_org=c.github_org,
        auto_sync_enabled=c.auto_sync_enabled,
        sync_interval_hours=c.sync_interval_hours,
        notify_on_critical_high=c.notify_on_critical_high,
        last_sync_at=c.last_sync_at,
        last_auto_sync_at=c.last_auto_sync_at,
        last_test_at=c.last_test_at,
        last_test_ok=c.last_test_ok,
        last_test_message=c.last_test_message,
    )


def _to_run_out(r: SecuritySyncRun) -> SecuritySyncRunOut:
    return SecuritySyncRunOut(
        id=r.id,
        trigger=r.trigger,
        triggered_by=r.triggered_by,
        status=r.status,
        started_at=r.started_at,
        finished_at=r.finished_at,
        duration_ms=r.duration_ms,
        repos_synced=r.repos_synced,
        repos_failed=r.repos_failed,
        alerts_total_open=r.alerts_total_open,
        new_alerts_count=r.new_alerts_count,
        fixed_alerts_count=r.fixed_alerts_count,
        error_summary=r.error_summary,
    )


@router.get("/overview", response_model=SecurityOverviewOut)
async def get_security_overview(
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_perm("security_cves", "view")),
) -> SecurityOverviewOut:
    repos = await ensure_default_repos(db)
    cfg = await get_or_create_config(db)
    enabled = [r for r in repos if r.enabled]
    return SecurityOverviewOut(
        total_repos=len(repos),
        enabled_repos=len(enabled),
        clean_repos=sum(1 for r in enabled if r.last_sync_status == "ok" and r.open_count == 0),
        affected_repos=sum(1 for r in enabled if r.open_count > 0),
        error_repos=sum(1 for r in enabled if r.last_sync_status == "error"),
        open_total=sum(r.open_count for r in enabled),
        critical_open=sum(r.critical_count for r in enabled),
        high_open=sum(r.high_count for r in enabled),
        medium_open=sum(r.medium_count for r in enabled),
        low_open=sum(r.low_count for r in enabled),
        fixed_total=sum(r.fixed_count for r in enabled),
        dismissed_total=sum(r.dismissed_count for r in enabled),
        last_sync_at=cfg.last_sync_at,
        auto_sync_enabled=cfg.auto_sync_enabled,
        sync_interval_hours=cfg.sync_interval_hours,
        vault_secret_name=cfg.vault_secret_name,
        last_test_ok=cfg.last_test_ok,
    )


@router.get("/repos", response_model=list[MonitoredRepoOut])
async def list_monitored_repos(
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_perm("security_cves", "view")),
) -> list[MonitoredRepoOut]:
    repos = await ensure_default_repos(db)
    return [_to_repo_out(r) for r in repos]


@router.post("/repos", response_model=MonitoredRepoOut, status_code=status.HTTP_201_CREATED)
async def create_monitored_repo(
    body: MonitoredRepoCreateIn,
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(get_current_admin),
) -> MonitoredRepoOut:
    await ensure_default_repos(db)
    try:
        owner, repo = validate_github_slug(body.owner, body.repo)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    existing = (
        await db.execute(
            select(SecurityMonitoredRepo).where(
                func.lower(SecurityMonitoredRepo.owner) == owner.lower(),
                func.lower(SecurityMonitoredRepo.repo) == repo.lower(),
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=409, detail=f"Repositório '{owner}/{repo}' já está monitorado.")
    if body.project_id is not None and await db.get(Project, body.project_id) is None:
        raise HTTPException(status_code=404, detail="Projeto vinculado não encontrado.")

    row = SecurityMonitoredRepo(
        owner=owner,
        repo=repo,
        display_name=body.display_name.strip(),
        category=body.category,
        visibility=body.visibility,
        project_id=body.project_id,
        enabled=body.enabled,
        last_sync_status="never",
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return _to_repo_out(row)


@router.patch("/repos/{repo_id}", response_model=MonitoredRepoOut)
async def update_monitored_repo(
    repo_id: uuid.UUID,
    body: MonitoredRepoUpdateIn,
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(get_current_admin),
) -> MonitoredRepoOut:
    row = await db.get(SecurityMonitoredRepo, repo_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Repositório monitorado não encontrado.")
    if body.display_name is not None:
        row.display_name = body.display_name.strip()
    if body.category is not None:
        row.category = body.category
    if body.project_id is not None:
        if await db.get(Project, body.project_id) is None:
            raise HTTPException(status_code=404, detail="Projeto vinculado não encontrado.")
        row.project_id = body.project_id
    if body.enabled is not None:
        row.enabled = body.enabled
    await db.commit()
    await db.refresh(row)
    return _to_repo_out(row)


@router.delete("/repos/{repo_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_monitored_repo(
    repo_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(get_current_admin),
) -> None:
    row = await db.get(SecurityMonitoredRepo, repo_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Repositório monitorado não encontrado.")
    await db.delete(row)
    await db.commit()


@router.post("/repos/discover")
async def discover_repos(
    owner: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(get_current_admin),
) -> list[dict]:
    try:
        return await discover_github_repos(db, owner=owner)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except TokenResolutionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/alerts", response_model=SecurityAlertsPageOut)
async def list_security_alerts(
    repo_id: uuid.UUID | None = Query(default=None),
    state: str | None = Query(default="open"),
    severity: str | None = Query(default=None),
    ecosystem: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_perm("security_cves", "view")),
) -> SecurityAlertsPageOut:
    await ensure_default_repos(db)

    base = (
        select(SecurityCveAlert, SecurityMonitoredRepo)
        .join(SecurityMonitoredRepo, SecurityCveAlert.repo_id == SecurityMonitoredRepo.id)
    )
    filters = []
    if repo_id is not None:
        filters.append(SecurityCveAlert.repo_id == repo_id)
    if state and state != "all":
        filters.append(SecurityCveAlert.state == state)
    if severity and severity != "all":
        filters.append(SecurityCveAlert.severity == severity)
    if ecosystem and ecosystem != "all":
        filters.append(SecurityCveAlert.ecosystem == ecosystem.lower())
    if search and search.strip():
        pat = f"%{search.strip()}%"
        filters.append(
            or_(
                SecurityCveAlert.package_name.ilike(pat),
                SecurityCveAlert.cve_id.ilike(pat),
                SecurityCveAlert.ghsa_id.ilike(pat),
                SecurityCveAlert.summary.ilike(pat),
                SecurityCveAlert.manifest_path.ilike(pat),
                SecurityMonitoredRepo.display_name.ilike(pat),
                SecurityMonitoredRepo.repo.ilike(pat),
            )
        )
    if filters:
        base = base.where(*filters)

    count_q = select(func.count()).select_from(base.subquery())
    total = int((await db.execute(count_q)).scalar_one() or 0)

    severity_rank = case(
        (SecurityCveAlert.severity == "critical", 1),
        (SecurityCveAlert.severity == "high", 2),
        (SecurityCveAlert.severity == "medium", 3),
        (SecurityCveAlert.severity == "low", 4),
        else_=99,
    )
    rows = (
        await db.execute(
            base.order_by(severity_rank.asc(), desc(SecurityCveAlert.first_detected_at), desc(SecurityCveAlert.github_alert_number))
            .limit(limit)
            .offset(offset)
        )
    ).all()

    items = [
        SecurityAlertOut(
            id=alert.id,
            repo_id=alert.repo_id,
            repo_full_name=f"{repo.owner}/{repo.repo}",
            repo_display_name=repo.display_name,
            repo_category=repo.category,
            github_alert_number=alert.github_alert_number,
            state=alert.state,
            severity=alert.severity,
            cve_id=alert.cve_id,
            ghsa_id=alert.ghsa_id,
            package_name=alert.package_name,
            ecosystem=alert.ecosystem,
            manifest_path=alert.manifest_path,
            vulnerable_range=alert.vulnerable_range,
            patched_version=alert.patched_version,
            cvss_score=alert.cvss_score,
            summary=alert.summary,
            html_url=alert.html_url,
            first_detected_at=alert.first_detected_at,
            fixed_at=alert.fixed_at,
            dismissed_at=alert.dismissed_at,
            last_seen_at=alert.last_seen_at,
        )
        for alert, repo in rows
    ]
    return SecurityAlertsPageOut(items=items, total=total, limit=limit, offset=offset)


@router.post("/sync", response_model=SecuritySyncRunOut)
async def trigger_full_sync(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_perm("security_cves", "write")),
) -> SecuritySyncRunOut:
    try:
        run = await run_security_cve_sync(db, trigger="manual", triggered_by=user.username)
    except SyncAlreadyRunningError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _to_run_out(run)


@router.post("/repos/{repo_id}/sync", response_model=SecuritySyncRunOut)
async def trigger_repo_sync(
    repo_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_perm("security_cves", "write")),
) -> SecuritySyncRunOut:
    row = await db.get(SecurityMonitoredRepo, repo_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Repositório monitorado não encontrado.")
    try:
        run = await run_security_cve_sync(db, trigger="repo", triggered_by=user.username, repo_id=repo_id)
    except SyncAlreadyRunningError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _to_run_out(run)


@router.get("/sync-runs", response_model=list[SecuritySyncRunOut])
async def list_sync_runs(
    limit: int = Query(default=25, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_perm("security_cves", "view")),
) -> list[SecuritySyncRunOut]:
    rows = (
        await db.execute(select(SecuritySyncRun).order_by(desc(SecuritySyncRun.started_at)).limit(limit))
    ).scalars().all()
    return [_to_run_out(r) for r in rows]


@router.get("/config", response_model=SecurityCveConfigOut)
async def get_security_config(
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(require_perm("security_cves", "view")),
) -> SecurityCveConfigOut:
    cfg = await get_or_create_config(db)
    await db.commit()
    return _to_config_out(cfg)


@router.put("/config", response_model=SecurityCveConfigOut)
async def update_security_config(
    body: SecurityCveConfigUpdateIn,
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(get_current_admin),
) -> SecurityCveConfigOut:
    cfg = await get_or_create_config(db)
    if body.vault_secret_name is not None:
        try:
            cfg.vault_secret_name = validate_vault_secret_name(body.vault_secret_name)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    if body.github_org is not None:
        org = body.github_org.strip()
        try:
            validate_github_slug(org, "probe")
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        cfg.github_org = org
    if body.auto_sync_enabled is not None:
        cfg.auto_sync_enabled = body.auto_sync_enabled
    if body.sync_interval_hours is not None:
        cfg.sync_interval_hours = body.sync_interval_hours
    if body.notify_on_critical_high is not None:
        cfg.notify_on_critical_high = body.notify_on_critical_high
    await db.commit()
    await db.refresh(cfg)
    return _to_config_out(cfg)


@router.post("/config/vault-token", response_model=VaultTokenStoreOut)
async def save_token_in_forgevault(
    body: VaultTokenStoreIn,
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(get_current_admin),
) -> VaultTokenStoreOut:
    """Store or rotate the GitHub PAT inside ForgeVault (never in ForgeHub DB)."""
    cfg = await get_or_create_config(db)
    target_name = body.vault_secret_name or cfg.vault_secret_name
    try:
        clean_name = validate_vault_secret_name(target_name)
        secret_id = await store_github_token_in_vault(clean_name, body.token)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except VaultUnavailable as exc:
        raise HTTPException(status_code=503, detail=_sanitize_error(exc.detail, body.token)) from exc

    if cfg.vault_secret_name != clean_name:
        cfg.vault_secret_name = clean_name
        await db.commit()

    return VaultTokenStoreOut(
        stored=True,
        vault_secret_name=clean_name,
        vault_secret_id=secret_id,
    )


@router.post("/config/test", response_model=ConnectionTestOut)
async def test_security_connection(
    db: AsyncSession = Depends(get_db),
    _admin: User = Depends(get_current_admin),
) -> ConnectionTestOut:
    result = await test_github_connection(db)
    return ConnectionTestOut(**result)
