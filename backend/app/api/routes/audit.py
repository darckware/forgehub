"""Audit domain routes: ecosystem checkpoints and their executions.

The checklist (audit_checks) is fully editable from the Auditor page;
POST /run executes every enabled check by shipping its command to the
host through the chat bridge's /v1/exec (exit 0 = ok) and recording an
audit_check_runs row per check; ``?frequency=`` limits it to one tier.
/run-internal is the same trigger for the legacy `hermes cron` job
(ecosystem-weekly-audit in the athos store) -- it bypasses user auth but
requires the shared bridge token, the same trust boundary the bridge itself
uses. Since 2026-11-13 each tier is normally run by its Operação 24x7 audit
routine through ``run_audit_batch`` (core/audit_routines.py).
"""
import asyncio
import shlex
import time
import uuid
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas.audit import (
    AuditCheckCreate,
    AuditCheckFrequencyIn,
    AuditCheckOut,
    AuditCheckUpdate,
    AuditRunAllOut,
    AuditRunOut,
    AuditRemediationOut,
    AuditStatusOut,
    AuditTierOut,
)
from app.api.schemas.demand import DemandSubmitIn
from app.api.routes import foundation
from app.api.routes.demand import create_demand_and_notify
from app.core.athos_audit_monitor import inspect_athos_audit_job
from app.core.audit_freshness import evidence_freshness
from app.core.audit_routines import audit_batch_lock
from app.core.audit_remediation import (
    referenced_files,
    remediation_problems,
    structural_remediation_problems,
)
from app.core.config import settings
from app.core.routine_schedule import next_occurrences
from app.core.deps import get_current_admin
from app.db.base import get_db
from app.db.models.audit import AUDIT_FREQUENCIES, AuditCheck, AuditCheckRun
from app.db.models.agent import Agent
from app.db.models.demand import AgentDemand
from app.db.models.notification import Notification
from app.db.models.operations import AgentRoutine

router = APIRouter(prefix="/api/v1/audit", tags=["audit"])

_OUTPUT_LIMIT = 10_000
# Most checks retain the 55-second default. Long bounded remediations such as
# pruning a large Docker build cache may explicitly request up to 10 minutes.
_MAX_TIMEOUT = 600
_ATHOS_TIMEOUT = 650.0


async def _execute_command(
    check: AuditCheck, command: str, requested_by: str
) -> AuditCheckRun:
    """Run one check on the host via the bridge and build (not persist)
    its AuditCheckRun. `timeout(1)` wraps the command so a hung check
    yields exit 124 -> "timeout" instead of tripping the bridge's cap."""
    seconds = min(check.timeout_seconds or _MAX_TIMEOUT, _MAX_TIMEOUT)
    # The verifier records the check's real tier as Foundation's check_interval.
    frequency = check.frequency if check.frequency in AUDIT_FREQUENCIES else "weekly"
    wrapped = f"FORGEHUB_AUDIT_FREQUENCY={frequency} timeout {seconds} bash -c {shlex.quote(command)}"
    started = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=seconds + 15) as client:
            resp = await client.post(
                f"{settings.CHAT_BRIDGE_URL}/v1/exec",
                json={"command": wrapped, "cwd": check.workdir, "timeout_seconds": seconds + 5},
                headers={"X-Bridge-Token": settings.CHAT_BRIDGE_TOKEN},
            )
        resp.raise_for_status()
        data = resp.json()
        exit_code = data.get("exit_code")
        output = ((data.get("stdout") or "") + (data.get("stderr") or ""))[:_OUTPUT_LIMIT]
        if exit_code == 0:
            run_status = "ok"
        elif exit_code == 124:
            run_status = "timeout"
        else:
            run_status = "fail"
    except (httpx.HTTPError, ValueError) as exc:
        exit_code = None
        output = f"bridge error: {exc}"[:_OUTPUT_LIMIT]
        run_status = "error"
    return AuditCheckRun(
        check_id=check.id,
        status=run_status,
        exit_code=exit_code,
        output=output or None,
        duration_ms=round((time.monotonic() - started) * 1000),
        requested_by=requested_by,
        created_at=datetime.now(timezone.utc),
    )


async def _execute_check(check: AuditCheck, requested_by: str) -> AuditCheckRun:
    return await _execute_command(check, check.command, requested_by)


async def _host_path_exists(path: str) -> bool:
    """Existence on the host, via the bridge -- this container sees the
    profiles under a different mount. An unreachable bridge answers True:
    the remediation cannot run then anyway, and the delegation reports the
    real transport error instead of a misleading "file missing"."""
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(
                f"{settings.CHAT_BRIDGE_URL}/v1/exec",
                json={"command": f"test -e {shlex.quote(path)}", "timeout_seconds": 10},
                headers={"X-Bridge-Token": settings.CHAT_BRIDGE_TOKEN},
            )
        resp.raise_for_status()
        return resp.json().get("exit_code") == 0
    except (httpx.HTTPError, ValueError):
        return True


async def _remediation_problems_on_host(command: str | None) -> list[str]:
    existing = {path for path in referenced_files(command) if await _host_path_exists(path)}
    return remediation_problems(command, path_exists=existing.__contains__)


def _reject_structural_remediation(command: str | None) -> None:
    problems = structural_remediation_problems(command)
    if problems:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"message": "Remediation command is not allowed", "problems": problems},
        )


def _athos_remediation_prompt(
    check: AuditCheck, previous_run: AuditCheckRun | None
) -> str:
    previous_evidence = previous_run.output if previous_run and previous_run.output else "No output recorded."
    suggested_action = check.remediation_command or "No predefined command; diagnose and apply the smallest safe correction."
    return f"""You are Athos, the ecosystem orchestrator. ForgeHub's administrator has approved an internal correction for this failed audit control.

Control: {check.name}
Description: {check.description or "Not provided"}
Category: {check.category or "Not provided"}
Responsible profile: {check.agent_profile}
Working directory: {check.workdir or "/root"}
Verification command (ForgeHub will run it after you finish):
{check.command}

Configured correction context:
{check.remediation_description or "Not provided"}

Suggested correction command or procedure:
{suggested_action}

Latest failure evidence:
{previous_evidence[:_OUTPUT_LIMIT]}

Diagnose and APPLY the smallest correction needed inside the configured ecosystem. Do not merely explain it. Stay within this control's scope, preserve databases and persistent volumes, do not delete user data, and do not perform unrelated upgrades. There is a single multiplex Hermes gateway: never start another one, never kill its processes, and never touch per-profile hermes-gateway-<profile> units -- the only permitted restart is `systemctl --user restart hermes-gateway`. Finish with a concise account of what you changed and any remaining risk. ForgeHub will independently rerun the verification command."""


async def _delegate_remediation_to_athos(
    check: AuditCheck, previous_run: AuditCheckRun | None
) -> AuditCheckRun:
    """Ask Athos to diagnose and apply the approved repair on the host."""
    started = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=_ATHOS_TIMEOUT) as client:
            response = await client.post(
                f"{settings.CHAT_BRIDGE_URL}/v1/audit/remediate",
                json={
                    "profile": "athos",
                    "message": _athos_remediation_prompt(check, previous_run),
                    "session_id": None,
                },
                headers={"X-Bridge-Token": settings.CHAT_BRIDGE_TOKEN},
            )
        response.raise_for_status()
        reply = str(response.json().get("reply") or "Athos completed without a written response.")
        run_status = "ok"
        exit_code = 0
    except (httpx.HTTPError, ValueError) as exc:
        reply = f"Athos remediation failed: {exc}"
        run_status = "error"
        exit_code = None
    return AuditCheckRun(
        check_id=check.id,
        status=run_status,
        exit_code=exit_code,
        output=reply[:_OUTPUT_LIMIT],
        duration_ms=round((time.monotonic() - started) * 1000),
        requested_by="athos-remediation",
        created_at=datetime.now(timezone.utc),
    )


def _inbox_escalation_body(
    check: AuditCheck,
    previous_run: AuditCheckRun | None,
    repair: AuditCheckRun,
    verification: AuditCheckRun,
) -> str:
    return f"""Athos attempted the administrator-approved correction, but the control is still unhealthy and requires manual follow-up.

Control: {check.name} ({check.id})
Description: {check.description or "Not provided"}
Category: {check.category or "Not provided"}
Responsible profile: {check.agent_profile}
Working directory: {check.workdir or "/root"}

Verification command:
{check.command}

Configured correction:
{check.remediation_description or "Not provided"}
{check.remediation_command or "No predefined correction command."}

Evidence before correction:
{previous_run.output if previous_run and previous_run.output else "No previous output recorded."}

Athos result ({repair.status}):
{repair.output or "No output recorded."}

Verification after correction ({verification.status}, exit={verification.exit_code}):
{verification.output or "No output recorded."}
"""


async def _run_enabled_checks(
    db: AsyncSession,
    requested_by: str,
    frequency: str | None = None,
    batch_id: uuid.UUID | None = None,
) -> list[AuditCheckRun]:
    query = select(AuditCheck).where(AuditCheck.enabled == True)  # noqa: E712
    if frequency is not None:
        query = query.where(AuditCheck.frequency == frequency)
    checks = list((await db.execute(query.order_by(AuditCheck.name))).scalars().all())
    # Bounded concurrency: the bridge runs each command in a thread.
    sem = asyncio.Semaphore(4)

    async def _one(check: AuditCheck) -> AuditCheckRun:
        async with sem:
            return await _execute_check(check, requested_by)

    runs = await asyncio.gather(*(_one(c) for c in checks))
    # Batch identity must never re-date evidence collected before another
    # concurrent verification. Each command retains its own completion time.
    batch_id = batch_id or uuid.uuid4()
    for run in runs:
        run.batch_id = batch_id
    dispatch_needed = False
    for check, run in zip(checks, runs, strict=True):
        db.add(run)
        dispatch_needed |= await _sync_check_incident(db, check, run)
    await db.commit()
    if dispatch_needed:
        from app.core.dispatch_signal import wake_scheduled_dispatch

        wake_scheduled_dispatch()
    for run in runs:
        await db.refresh(run)
    return list(runs)


async def run_audit_batch(
    db: AsyncSession, frequency: str, requested_by: str, batch_id: uuid.UUID | None = None
) -> list[AuditCheckRun]:
    """Every enabled check of one tier as one batch -- the API an audit
    routine occurrence uses (core/audit_routines.py). ``batch_id`` lets the
    caller name the batch before it starts."""
    if frequency not in AUDIT_FREQUENCIES:
        raise ValueError(f"unknown audit frequency: {frequency}")
    return await _run_enabled_checks(db, requested_by, frequency=frequency, batch_id=batch_id)


def _frequency_or_422(frequency: str | None) -> str | None:
    if frequency is not None and frequency not in AUDIT_FREQUENCIES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"frequency must be one of {', '.join(AUDIT_FREQUENCIES)}",
        )
    return frequency


_RECOVERY_MARKER = "[Auditor recovery]"


async def _latest_verification(db: AsyncSession, check_id: uuid.UUID) -> AuditCheckRun | None:
    return (await db.execute(
        select(AuditCheckRun)
        .where(AuditCheckRun.check_id == check_id, AuditCheckRun.requested_by != "athos-remediation")
        .order_by(AuditCheckRun.created_at.desc(), AuditCheckRun.id.desc())
        .limit(1)
    )).scalar_one_or_none()


async def _sync_check_incident(db: AsyncSession, check: AuditCheck, run: AuditCheckRun) -> bool:
    """Keep one owner Task per uninterrupted failure, including concurrent triggers."""
    # Persist the run UUID before referencing it in durable recovery evidence.
    await db.flush()
    # NO KEY UPDATE serializes incident decisions without conflicting with
    # the FK key-share locks held by concurrent evidence inserts.
    await db.execute(select(AuditCheck.id).where(AuditCheck.id == check.id).with_for_update(key_share=True))
    # A verification can finish earlier but reach this mutex later. Re-read
    # after acquiring it (READ COMMITTED) so an old verdict cannot reverse a
    # newer incident decision. Use the same total order as current evidence.
    newest = await _latest_verification(db, check.id)
    if newest is None or newest.id != run.id:
        return False
    prefix = f"[Auditor:{check.id}]"
    demand = (await db.execute(
        select(AgentDemand)
        .where(AgentDemand.subject.startswith(prefix))
        .order_by(AgentDemand.created_at.desc())
        .limit(1)
    )).scalar_one_or_none()
    active = demand is not None and _RECOVERY_MARKER not in demand.body

    if run.status == "ok":
        if active:
            demand.body += f"\n\n{_RECOVERY_MARKER} Check passed.\nRun: {run.id}\nEvidence:\n{run.output or 'Exit 0, no output.'}"
            from app.core.demand_workflow import archive_with_reason
            archive_with_reason(db, demand, actor="auditor", source="auditor_check_recovered",
                reason=f"A checagem do Auditor voltou a passar (execução {run.id}).", extra={"audit_run_id": str(run.id)})
            # If the worker has not claimed this Task, remove it from the due
            # queue. A running agent is left alone; its own result is retained.
            if demand.dispatch_status is None:
                demand.scheduled_at = None
        return False

    if active:
        # An archived Restore task stays archived: someone (Marcelo, the batch) decided on it.
        # Reopening it on every failing run is what kept 31 "Restore ECO" tasks open (auditoria
        # de 29/12/2026). The escalation below still tells the operator the check is red.
        archived = demand.status == "archived"
        ended = demand.dispatch_status in ("completed", "failed")
        if ended or archived:
            # Archived, nobody is working on it: remind once per ISO week while it stays red,
            # so a red check is never left silent for weeks (independent review, 29/12/2026).
            week = "%d-W%02d" % datetime.now(timezone.utc).isocalendar()[:2]
            event_key = f"audit-escalation:{demand.id}" + (f":{week}" if archived else "")
            already_escalated = (await db.execute(
                select(Notification.id).where(Notification.event_key == event_key)
            )).scalar_one_or_none()
            if already_escalated is None:
                db.add(Notification(
                    source="system", severity="error",
                    title=f"Audit still failing: {check.name}"[:255],
                    message=(
                        f"The owner's Task #{demand.number} "
                        + (f"ended ({demand.dispatch_status}) and was archived, " if ended and archived else
                           "was archived without a fix, " if archived else f"ended ({demand.dispatch_status}), ") +
                        f"but the check remains {run.status}. Escalate the correction.\n"
                        f"Verification: {check.command}\nEvidence: {run.output or 'No output recorded.'}"
                    ),
                    event_key=event_key,
                    occurred_at=datetime.now(timezone.utc),
                ))
        return False

    owner_exists = (await db.execute(
        select(Agent.id).where(Agent.profile_slug == check.agent_profile)
    )).scalar_one_or_none()
    if owner_exists is None:
        event_key = f"audit-unowned:{check.id}"
        warned = (await db.execute(
            select(Notification.id).where(Notification.event_key == event_key)
        )).scalar_one_or_none()
        if warned is None:
            db.add(Notification(
                source="system", severity="error",
                title=f"Audit control has no agent: {check.name}"[:255],
                message=(
                    f"Assign a registered agent to {check.name} ({check.id}). "
                    f"Configured profile: {check.agent_profile}. Latest result: {run.status}."
                ),
                event_key=event_key, occurred_at=datetime.now(timezone.utc),
            ))
        return False

    await create_demand_and_notify(
        db,
        DemandSubmitIn(
            from_agent="athos",
            origin_type="task",
            target_agent_slug=check.agent_profile,
            subject=f"{prefix} Restore {check.name}"[:255],
            body=(
                f"Audit control failed ({run.status}, exit={run.exit_code}).\n"
                f"Control: {check.name}\nDescription: {check.description or 'Not provided'}\n"
                f"Verification command: {check.command}\nWorking directory: {check.workdir or '/root'}\n"
                f"Evidence:\n{run.output or 'No output recorded.'}\n\n"
                "Diagnose within your charter, apply only authorized changes, and rerun the control. "
                "Escalate unsafe or out-of-scope corrections."
            ),
        ),
        commit=False,
        notify=False,
    )
    return True


async def _get_check_or_404(db: AsyncSession, check_id: uuid.UUID) -> AuditCheck:
    check = (
        await db.execute(select(AuditCheck).where(AuditCheck.id == check_id))
    ).scalar_one_or_none()
    if check is None:
        raise HTTPException(status_code=404, detail="Audit check not found")
    return check


async def _latest_runs_by_check(db: AsyncSession) -> dict[uuid.UUID, AuditCheckRun]:
    """Newest run per check (Postgres DISTINCT ON)."""
    result = await db.execute(
        select(AuditCheckRun)
        .where(AuditCheckRun.requested_by != "athos-remediation")
        .distinct(AuditCheckRun.check_id)
        .order_by(AuditCheckRun.check_id, AuditCheckRun.created_at.desc(), AuditCheckRun.id.desc())
    )
    return {run.check_id: run for run in result.scalars().all()}


def _check_out(check: AuditCheck, last_run: AuditCheckRun | None) -> AuditCheckOut:
    out = AuditCheckOut.model_validate(check)
    out.last_run = AuditRunOut.model_validate(last_run) if last_run else None
    out.evidence_state, out.expires_at = evidence_freshness(
        last_run.created_at if last_run else None, datetime.now(timezone.utc), check.frequency
    )
    return out


@router.get("/checks", response_model=list[AuditCheckOut])
async def list_checks(db: AsyncSession = Depends(get_db)) -> list[AuditCheckOut]:
    """Full checklist with each check's latest run embedded."""
    result = await db.execute(select(AuditCheck).order_by(AuditCheck.name))
    latest = await _latest_runs_by_check(db)
    return [_check_out(c, latest.get(c.id)) for c in result.scalars().all()]


@router.post("/checks", response_model=AuditCheckOut, status_code=status.HTTP_201_CREATED)
async def create_check(
    payload: AuditCheckCreate, db: AsyncSession = Depends(get_db)
) -> AuditCheckOut:
    _reject_structural_remediation(payload.remediation_command)
    check = AuditCheck(**payload.model_dump())
    db.add(check)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An audit check with this name already exists",
        ) from None
    await db.refresh(check)
    return _check_out(check, None)


@router.patch("/checks/{check_id}", response_model=AuditCheckOut)
async def update_check(
    check_id: uuid.UUID, payload: AuditCheckUpdate, db: AsyncSession = Depends(get_db)
) -> AuditCheckOut:
    check = await _get_check_or_404(db, check_id)
    changes = payload.model_dump(exclude_unset=True)
    if "remediation_command" in changes:
        _reject_structural_remediation(changes["remediation_command"])
    for field, value in changes.items():
        setattr(check, field, value)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An audit check with this name already exists",
        ) from None
    await db.refresh(check)
    latest = await _latest_runs_by_check(db)
    return _check_out(check, latest.get(check.id))


@router.put("/checks/{check_id}/frequency", response_model=AuditCheckOut)
async def set_check_frequency(
    check_id: uuid.UUID,
    payload: AuditCheckFrequencyIn,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(get_current_admin),
) -> AuditCheckOut:
    """Move a check to another tier (admin): from the next occurrence on, the
    new tier's audit routine runs it."""
    check = await _get_check_or_404(db, check_id)
    check.frequency = payload.frequency
    await db.commit()
    await db.refresh(check)
    latest = await _latest_runs_by_check(db)
    return _check_out(check, latest.get(check.id))


@router.delete("/checks/{check_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_check(check_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> None:
    check = await _get_check_or_404(db, check_id)
    await db.delete(check)
    await db.commit()


@router.post("/checks/{check_id}/run", response_model=AuditRunOut)
async def run_check(check_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> AuditRunOut:
    """Execute a single check now and record its run."""
    check = await _get_check_or_404(db, check_id)
    run = await _execute_check(check, "manual")
    db.add(run)
    dispatch_needed = await _sync_check_incident(db, check, run)
    await db.commit()
    if dispatch_needed:
        from app.core.dispatch_signal import wake_scheduled_dispatch

        wake_scheduled_dispatch()
    await db.refresh(run)
    return AuditRunOut.model_validate(run)


@router.post("/checks/{check_id}/remediate", response_model=AuditRemediationOut)
async def remediate_check(
    check_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(get_current_admin),
) -> AuditRemediationOut:
    """Delegate correction to Athos, verify it, and escalate failure to Inbox.

    Refused (409) before anything runs when the suggested correction targets
    retired infrastructure, violates the gateway policy, or calls a file the
    host does not have -- Athos would otherwise act on the stale suggestion."""
    check = await _get_check_or_404(db, check_id)
    problems = await _remediation_problems_on_host(check.remediation_command)
    if problems:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"message": f"Remediation for {check.name} cannot be delegated", "problems": problems},
        )
    previous_run = await _latest_verification(db, check.id)
    repair = await _delegate_remediation_to_athos(check, previous_run)
    db.add(repair)
    await db.flush()
    verification = await _execute_check(check, "remediation-verification")
    db.add(verification)
    await db.flush()

    dispatch_needed = await _sync_check_incident(db, check, verification)
    inbox_demand_id = None
    # _sync retains the incident mutex until commit. A delayed failure may
    # remain in history but cannot escalate after a newer verification.
    newest = await _latest_verification(db, check.id)
    if verification.status != "ok" and newest is not None and newest.id == verification.id:
        demand = await create_demand_and_notify(
            db,
            DemandSubmitIn(
                from_agent="athos",
                subject=f"[Auditor] Manual correction required: {check.name}"[:255],
                body=_inbox_escalation_body(check, previous_run, repair, verification),
            ),
        )
        inbox_demand_id = demand.id
    else:
        await db.commit()
    if dispatch_needed:
        from app.core.dispatch_signal import wake_scheduled_dispatch

        wake_scheduled_dispatch()
    await db.refresh(repair)
    await db.refresh(verification)
    return AuditRemediationOut(
        remediation_run=AuditRunOut.model_validate(repair),
        verification_run=AuditRunOut.model_validate(verification),
        escalated_to_inbox=inbox_demand_id is not None,
        inbox_demand_id=inbox_demand_id,
    )


@router.post("/run", response_model=AuditRunAllOut)
async def run_all(frequency: str | None = None, db: AsyncSession = Depends(get_db)) -> AuditRunAllOut:
    """Execute every enabled check ("solicitar checagem"), or only one tier's
    with ``?frequency=``: dispatches them (bounded concurrency) and records
    one run per check, all in one batch."""
    frequency = _frequency_or_422(frequency)
    lock = audit_batch_lock()
    if lock.locked():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An Auditor batch is already running; try again when it finishes",
        )
    async with lock:
        runs = await _run_enabled_checks(db, "manual", frequency=frequency)
    return AuditRunAllOut(runs=[AuditRunOut.model_validate(r) for r in runs])


@router.post("/run-internal", response_model=AuditRunAllOut)
async def run_internal(
    frequency: str | None = None,
    x_bridge_token: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> AuditRunAllOut:
    """Cron trigger (see module docstring): listed in main.py's
    _PUBLIC_API_PATHS, so it must validate the shared bridge token itself."""
    if not settings.CHAT_BRIDGE_TOKEN or x_bridge_token != settings.CHAT_BRIDGE_TOKEN:
        raise HTTPException(status_code=401, detail="Invalid bridge token")
    frequency = _frequency_or_422(frequency)
    # The legacy cron waits for a routine batch instead of failing its job.
    async with audit_batch_lock():
        runs = await _run_enabled_checks(db, "cron", frequency=frequency)
    return AuditRunAllOut(runs=[AuditRunOut.model_validate(r) for r in runs])


@router.get("/runs", response_model=list[AuditRunOut])
async def list_runs(
    batch_id: uuid.UUID | None = None,
    check_id: uuid.UUID | None = None,
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
) -> list[AuditRunOut]:
    query = select(AuditCheckRun).order_by(AuditCheckRun.created_at.desc(), AuditCheckRun.id.desc())
    query = query.limit(max(1, min(limit, 200)))
    if batch_id is not None:
        query = query.where(AuditCheckRun.batch_id == batch_id)
    if check_id is not None:
        query = query.where(AuditCheckRun.check_id == check_id)
    result = await db.execute(query)
    return [AuditRunOut.model_validate(r) for r in result.scalars().all()]


# Batches that count as the tier's schedule having run: an audit routine
# occurrence, or the legacy Sunday cron (which ran every tier at once).
_SCHEDULED_SOURCES = ("cron", "routine")


async def _last_complete_tier_batch(db: AsyncSession, check_ids: list[uuid.UUID], now: datetime) -> datetime | None:
    completed_at = func.max(AuditCheckRun.created_at)
    batches = (
        select(completed_at.label("completed_at"))
        .where(
            AuditCheckRun.requested_by.in_(_SCHEDULED_SOURCES),
            AuditCheckRun.check_id.in_(check_ids),
            AuditCheckRun.batch_id.is_not(None),
        )
        .group_by(AuditCheckRun.batch_id)
        .having(func.count(func.distinct(AuditCheckRun.check_id)) == len(check_ids), completed_at <= now)
        .subquery()
    )
    return (await db.execute(select(func.max(batches.c.completed_at)))).scalar_one_or_none()


async def audit_tiers(
    db: AsyncSession, checks: list[AuditCheck], now: datetime
) -> tuple[list[AuditTierOut], str]:
    """Per frequency: enabled checks, the tier's routine and next occurrence,
    and its last complete scheduled batch. The source is "routines" only once
    all four audit routines are enabled."""
    routines = {
        routine.audit_frequency: routine
        for routine in (await db.execute(select(AgentRoutine).where(AgentRoutine.kind == "audit"))).scalars()
    }
    tiers = []
    for frequency in AUDIT_FREQUENCIES:
        ids = [check.id for check in checks if check.enabled and check.frequency == frequency]
        last = await _last_complete_tier_batch(db, ids, now) if ids else None
        routine = routines.get(frequency)
        enabled = bool(routine and routine.enabled)
        tiers.append(AuditTierOut(
            frequency=frequency,
            enabled_checks=len(ids),
            last_complete_run_at=last,
            routine_id=routine.id if routine else None,
            routine_title=routine.title if routine else None,
            routine_enabled=enabled,
            schedule=routine.schedule if routine else None,
            timezone=routine.timezone if routine else None,
            next_due_at=next_occurrences(routine.schedule, routine.timezone, now, 1)[0] if enabled else None,
            overdue=last is not None and evidence_freshness(last, now, frequency)[0] == "stale",
        ))
    source = "routines" if all(tier.routine_enabled for tier in tiers) else "hermes_cron"
    return tiers, source


@router.get("/status", response_model=AuditStatusOut)
async def audit_status(db: AsyncSession = Depends(get_db)) -> AuditStatusOut:
    """Summary for the Auditor header and any future dashboard card."""
    checks = (await db.execute(select(AuditCheck))).scalars().all()
    latest = await _latest_runs_by_check(db)
    enabled = [c for c in checks if c.enabled]
    now = datetime.now(timezone.utc)
    states = {
        c.id: evidence_freshness(latest[c.id].created_at if c.id in latest else None, now, c.frequency)[0]
        for c in enabled
    }
    ok = sum(1 for c in enabled if states[c.id] == "fresh" and latest[c.id].status == "ok")
    fail = sum(1 for c in enabled if states[c.id] == "fresh" and latest[c.id].status != "ok")
    stale = sum(1 for state in states.values() if state == "stale")
    never = sum(1 for c in enabled if c.id not in latest)
    last_at = (
        await db.execute(select(func.max(AuditCheckRun.created_at)))
    ).scalar_one_or_none()
    # A recent single cron result is not proof that the checklist completed.
    # Require every currently enabled control in the same atomic batch.
    complete_at = None
    if enabled:
        scope = (
            AuditCheckRun.requested_by == "cron",
            AuditCheckRun.check_id.in_([c.id for c in enabled]),
        )
        completed_at = func.max(AuditCheckRun.created_at)
        complete_batch = (
            select(completed_at.label("completed_at"))
            .where(*scope, AuditCheckRun.batch_id.is_not(None))
            .group_by(AuditCheckRun.batch_id)
            .having(func.count(func.distinct(AuditCheckRun.check_id)) == len(enabled), completed_at <= now)
        )
        # Before batch_id existed, one transaction supplied the same now()
        # to every run in an atomic full batch. Preserve only that proof.
        legacy_batch = (
            select(AuditCheckRun.created_at.label("completed_at"))
            .where(*scope, AuditCheckRun.batch_id.is_(None), AuditCheckRun.created_at <= now)
            .group_by(AuditCheckRun.created_at)
            .having(func.count(func.distinct(AuditCheckRun.check_id)) == len(enabled))
        )
        candidates = complete_batch.union_all(legacy_batch).subquery()
        complete_at = (await db.execute(select(func.max(candidates.c.completed_at)))).scalar_one_or_none()
    tiers, source = await audit_tiers(db, list(checks), now)
    monitor = inspect_athos_audit_job(
        foundation._list_cron_jobs(),
        foundation._cron_store_errors(),
        complete_at,
        now,
        replaced_by_routines=source == "routines",
    )
    return AuditStatusOut(
        total=len(checks),
        enabled=len(enabled),
        ok=ok,
        fail=fail,
        never_ran=never,
        stale=stale,
        last_complete_cron_run_at=complete_at,
        last_run_at=last_at,
        athos_monitor=monitor,
        schedule_source=source,
        tiers=tiers,
    )
