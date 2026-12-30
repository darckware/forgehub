"""Operations domain routes: 24x7 agent operation.

Charters (what each agent is for), routines (recurring work it owes), runs
(one per occurrence) and the shared policy. Two background passes, wired in
main.py, keep it moving:

- run_routine_generation_pass turns every due occurrence into an ordinary
  Messages Task addressed to the routine's agent -- Messages remains the only
  executor, so a routine run gets the same deadline, per-agent concurrency
  cap, failure notification and Agent Activity visibility as any task.
- run_routine_sync_pass copies each linked task's outcome back onto its run.

Exception (2026-11-13): an "audit" routine's occurrence is not a Messages
task. It runs its tier's Auditor checks as one batch, with no LLM in the
loop (core/audit_routines.py, started by run_audit_routine_pass).

Spec: docs/superpowers/specs/2026-10-02-agent-operations-24x7-design.md.
Cost budgets are stored on the charter but only the run budget is enforced
here; cost enforcement arrives with the self-improvement phase, which is
where per-run cost from ForgeRouter is collected.
"""
import logging
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes.demand import create_demand_and_notify
from app.api.schemas.demand import DemandSubmitIn
from app.api.schemas.operations import (
    AgentChangeProposalIn,
    AgentRoutineCommandIn,
    AgentRoutineCreate,
    AgentRoutineUpdate,
    AgentOperationsSummary,
    QuestionAnalysisOut,
    QuestionAnswerIn,
    QuestionBulkCancelIn,
    QuestionBulkCancelOut,
    QuestionBulkCancelResult,
    QuestionCancelIn,
    QuestionAskIn,
    QuestionOut,
    QuestionRelayAnswerIn,
    CharterIn,
    CharterOut,
    OperationsOverview,
    PolicyIn,
    PolicyOut,
    RoutineCreate,
    RoutineOut,
    RoutineRunOut,
    RoutineUpdate,
)
from app.core.bridge_caller import assert_acts_as
from app.core import agent_questions
from app.core.briefing_evidence import BRIEFING_ACTION_CONTRACT, BRIEFING_TITLE
from app.core.operations_evolution import execution_signals
from app.core.command_receipts import begin_command, enforce_command_limits, record_command, request_hash
from app.core.config import settings
from app.core.deps import ActorPrincipal, authorize_action, get_actor_principal, get_current_admin
from app.core.routine_schedule import (
    local_day_bounds,
    next_occurrences,
    occurrences_between,
    validate_schedule,
)
from app.db.base import get_db
from app.db.models.agent import Agent
from app.db.models.audit import AuditCheck, AuditCheckRun
from app.db.models.demand import AgentDemand
from app.db.models.governance import AuditEvent
from app.db.models.notification import Notification
from app.db.models.operations import (
    ROUTINE_RUN_TERMINAL_STATUSES,
    AgentCharter,
    AgentQuestion,
    AgentRoutine,
    AgentRoutineRun,
    OperationsChange,
    OperationsPolicy,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/operations", tags=["operations"])

COORDINATOR_SLUG = "athos"
# Runs that never executed don't consume the agent's daily budget.
_NON_BUDGET_STATUSES = ("missed", "skipped_budget", "cancelled")
# At most this many past-due occurrences are recorded as "missed" per pass
# (an hourly routine after a day of downtime), so a long outage can't write
# an unbounded batch in one transaction.
_MAX_MISSED_RECORDED = 50


# ---------------------------------------------------------------- helpers


async def _agent_or_404(db: AsyncSession, agent_id: uuid.UUID) -> Agent:
    agent = await db.get(Agent, agent_id)
    if agent is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")
    return agent


async def _owned_checks(db: AsyncSession, profile_slug: str | None) -> list[str]:
    if not profile_slug:
        return []
    rows = await db.execute(
        select(AuditCheck.name)
        .where(AuditCheck.agent_profile == profile_slug, AuditCheck.enabled.is_(True))
        .order_by(AuditCheck.name)
    )
    return list(rows.scalars())


async def _charter_out(db: AsyncSession, charter: AgentCharter, agent: Agent) -> CharterOut:
    out = CharterOut.model_validate(charter)
    out.agent_name = agent.name
    out.owned_audit_checks = await _owned_checks(db, agent.profile_slug)
    return out


def _routine_out(routine: AgentRoutine, agent_name: str | None) -> RoutineOut:
    out = RoutineOut.model_validate(routine)
    out.agent_name = agent_name
    if routine.enabled:
        out.next_occurrences = next_occurrences(
            routine.schedule, routine.timezone, datetime.now(timezone.utc), 5
        )
    return out


async def _current_policy(db: AsyncSession) -> OperationsPolicy | None:
    return (
        await db.execute(select(OperationsPolicy).order_by(OperationsPolicy.version.desc()).limit(1))
    ).scalar_one_or_none()


def _bullets(items: list[str]) -> str:
    return "\n".join(f"- {item}" for item in items) if items else "- (não definido)"


def compose_routine_message(
    routine: AgentRoutine,
    agent: Agent,
    occurrence_at: datetime,
    charter: AgentCharter | None,
    policy: OperationsPolicy | None,
) -> str:
    """The task body an agent receives for one occurrence: what to do, the
    evidence that counts as done, its own charter and the shared policy --
    so every run carries the full context, never just a title."""
    local = occurrence_at.astimezone(ZoneInfo(routine.timezone))
    parts = [
        f"# Rotina: {routine.title}",
        f"Agente: {agent.name} · Ocorrência: {local:%Y-%m-%d %H:%M} ({routine.timezone}) · "
        f"Prazo: {routine.deadline_minutes} min · Tipo: {routine.kind}",
        "",
        "## O que fazer",
        routine.instructions.strip(),
        "",
        "## Evidência esperada",
        (routine.expected_evidence or "Relate o que foi verificado, o que foi feito e o resultado.").strip(),
    ]
    if routine.linked_audit_checks:
        parts += ["", "## Checks de auditoria vinculados", _bullets(routine.linked_audit_checks)]
    if routine.title == BRIEFING_TITLE:
        parts += ["", BRIEFING_ACTION_CONTRACT]
    if charter is not None:
        parts += [
            "",
            "## Sua carta de funções",
            f"Missão: {charter.mission.strip()}",
            "Responsabilidades:",
            _bullets(charter.responsibilities),
            "Nunca faz:",
            _bullets(charter.never_does),
        ]
    if policy is not None:
        parts += ["", f"## Instruções comuns (política v{policy.version})", policy.content.strip()]
    return "\n".join(parts)


# ---------------------------------------------------------------- passes


async def _runs_counted_today(db: AsyncSession, agent_id: uuid.UUID, tz: str, now: datetime) -> int:
    start, end = local_day_bounds(now, tz)
    return (
        await db.execute(
            select(func.count(AgentRoutineRun.id))
            .join(AgentRoutine, AgentRoutine.id == AgentRoutineRun.routine_id)
            .where(
                AgentRoutine.agent_id == agent_id,
                # Audit batches spend no LLM run: they never use the budget.
                AgentRoutine.kind != "audit",
                AgentRoutineRun.occurrence_at >= start,
                AgentRoutineRun.occurrence_at < end,
                AgentRoutineRun.status.notin_(_NON_BUDGET_STATUSES),
            )
        )
    ).scalar_one()


async def _materialize_occurrence(
    db: AsyncSession,
    routine: AgentRoutine,
    occurrence_at: datetime,
    now: datetime,
    coordinator: Agent | None,
) -> AgentRoutineRun:
    """Create the run for the newest due occurrence: a Messages task, unless
    its window already closed (missed) or the agent's budget is spent."""
    run = AgentRoutineRun(routine_id=routine.id, occurrence_at=occurrence_at)
    if now - occurrence_at > timedelta(minutes=routine.deadline_minutes):
        run.status, run.detail, run.finished_at = "missed", "occurrence window closed before generation", now
        return run
    if routine.kind == "audit":
        from app.core.audit_routines import new_audit_run

        return new_audit_run(routine, occurrence_at)

    agent = await db.get(Agent, routine.agent_id)
    charter = (
        await db.execute(select(AgentCharter).where(AgentCharter.agent_id == routine.agent_id))
    ).scalar_one_or_none()
    if charter is not None and await _runs_counted_today(db, routine.agent_id, routine.timezone, now) >= charter.daily_run_budget:
        run.status = "skipped_budget"
        run.detail = f"daily run budget of {charter.daily_run_budget} reached"
        run.finished_at = now
        return run

    # An agent-created routine is sent from the agent that scheduled it, so
    # Messages shows who programmed it; admin and mission routines keep the
    # coordinator (2026-11-13).
    creator = await db.get(Agent, routine.created_by_agent_id) if routine.created_by_agent_id else None
    sender = creator or coordinator or agent
    demand = await create_demand_and_notify(
        db,
        DemandSubmitIn(
            from_agent=sender.profile_slug or sender.name,
            from_agent_id=sender.id,
            target_agent_id=agent.id,
            subject=f"[Rotina] {routine.title}"[:255],
            body=compose_routine_message(routine, agent, occurrence_at, charter, await _current_policy(db)),
            origin_type="task",
            scheduled_at=occurrence_at,
        ),
        commit=False,
        notify=False,
    )
    run.demand_id = demand.id
    run.status = "scheduled"
    return run


async def run_routine_generation_pass(db: AsyncSession, now: datetime | None = None) -> int:
    """Materialize every due occurrence of every enabled routine. Returns the
    number of tasks created. Each routine commits on its own, so one bad
    routine never blocks the rest; the UNIQUE (routine_id, occurrence_at)
    makes a concurrent or repeated pass harmless."""
    now = now or datetime.now(timezone.utc)
    coordinator = (
        await db.execute(select(Agent).where(Agent.profile_slug == COORDINATOR_SLUG))
    ).scalar_one_or_none()
    routine_ids = list(
        (await db.execute(select(AgentRoutine.id).where(AgentRoutine.enabled.is_(True)))).scalars()
    )
    created = 0
    for routine_id in routine_ids:
        routine = await db.get(AgentRoutine, routine_id)
        if routine is None or not routine.enabled:
            continue
        cursor = routine.last_occurrence_at or routine.created_at
        due = occurrences_between(routine.schedule, routine.timezone, cursor, now, limit=_MAX_MISSED_RECORDED + 1)
        if not due:
            continue
        try:
            for past in due[:-1]:
                db.add(AgentRoutineRun(
                    routine_id=routine.id, occurrence_at=past, status="missed",
                    detail="generator was not running at this occurrence", finished_at=now,
                ))
            run = await _materialize_occurrence(db, routine, due[-1], now, coordinator)
            db.add(run)
            routine.last_occurrence_at = due[-1]
            await db.commit()
            created += run.status == "scheduled"
        except IntegrityError:
            # Another pass already materialized it: just advance the cursor.
            await db.rollback()
            routine = await db.get(AgentRoutine, routine_id)
            routine.last_occurrence_at = due[-1]
            await db.commit()
        except Exception:
            await db.rollback()
            logger.exception("Routine %s generation failed", routine_id)
    if created:
        from app.core.dispatch_signal import wake_scheduled_dispatch

        wake_scheduled_dispatch()
    return created


_DISPATCH_TO_RUN = {"dispatched": "running", "running": "running", "completed": "completed", "failed": "failed"}


async def run_routine_sync_pass(db: AsyncSession) -> int:
    """Copy each open run's Messages outcome onto the run. Returns how many
    runs changed."""
    rows = (
        await db.execute(
            select(AgentRoutineRun, AgentDemand)
            .outerjoin(AgentDemand, AgentDemand.id == AgentRoutineRun.demand_id)
            .where(
                # A cancelled run whose task was restored is open again.
                or_(AgentRoutineRun.status.in_(("scheduled", "running")),
                    and_(AgentRoutineRun.status == "cancelled", AgentDemand.status != "archived")),
                # Audit runs have no task; core/audit_routines.py closes them.
                AgentRoutineRun.audit_batch_id.is_(None),
            )
        )
    ).all()
    now = datetime.now(timezone.utc)
    changed = 0
    for run, demand in rows:
        if demand is None:
            new_status, detail = "failed", "the routine's message was deleted"
        elif demand.status == "archived" and demand.dispatch_status not in _DISPATCH_TO_RUN:
            # Archived (also while waiting for quota): it will not run. Left "scheduled" it read
            # as overdue forever (ECO-066, auditoria de 29/12/2026). One that already ran once
            # spent budget and didn't finish, so it is a failure, never "cancelled before running".
            if demand.dispatch_attempts:
                new_status, detail = "failed", "a tarefa da rotina foi arquivada depois de iniciar, sem concluir"
            else:
                new_status, detail = "cancelled", "a tarefa da rotina foi arquivada antes de executar"
        else:
            new_status = _DISPATCH_TO_RUN.get(demand.dispatch_status or "", "scheduled")
            detail = demand.dispatch_error if new_status == "failed" else None if run.status == "cancelled" else run.detail
        if new_status != run.status:
            run.status, run.detail = new_status, detail
            run.finished_at = None
            if new_status in ROUTINE_RUN_TERMINAL_STATUSES:
                run.finished_at = now
                if demand is not None and new_status in ("completed", "failed"):
                    signals = execution_signals(demand)
                    run.duration_ms = signals.duration_ms
                    run.cost_usd = signals.cost_usd
                    run.evidence_received = signals.evidence_received
                    run.no_action = signals.no_action
            changed += 1
    if changed:
        await db.commit()
    return changed


async def _routine_metric(
    db: AsyncSession, routine_id: uuid.UUID, metric_name: str,
    start: datetime, end: datetime,
) -> Decimal | None:
    runs = list((await db.execute(
        select(AgentRoutineRun).where(
            AgentRoutineRun.routine_id == routine_id,
            AgentRoutineRun.occurrence_at >= start,
            AgentRoutineRun.occurrence_at < end,
        )
    )).scalars())
    if metric_name == "failed_runs":
        return Decimal(sum(run.status == "failed" for run in runs))
    if metric_name == "evidence_rate":
        completed = [run for run in runs if run.status == "completed"]
        return (Decimal(sum(run.evidence_received is True for run in completed)) / Decimal(len(completed))) if completed else None
    return None


async def run_evolution_pass(
    db: AsyncSession, now: datetime | None = None,
    routine_ids: list[uuid.UUID] | None = None,
    change_ids: list[uuid.UUID] | None = None,
) -> int:
    """Evaluate due changes, then apply deduplicated A0/A1 proposals."""
    from app.core.operations_evolution import suggest_routine_change

    now = now or datetime.now(timezone.utc)
    approval_query = select(OperationsChange).where(
        OperationsChange.status == "awaiting_approval",
        OperationsChange.question_id.is_not(None),
    )
    if change_ids is not None:
        approval_query = approval_query.where(OperationsChange.id.in_(change_ids))
    approvals = list((await db.execute(approval_query.with_for_update())).scalars())
    decided = 0
    for change in approvals:
        question = await db.get(AgentQuestion, change.question_id)
        if question is None or question.status != "answered" or not question.answer:
            continue
        answer = question.answer.strip().casefold()
        approved = answer in ("sim", "aprovado", "aprovada", "yes", "approved") or answer.startswith(("sim,", "sim.", "aprovado,"))
        rejected = answer in ("não", "nao", "no", "rejeitado", "rejeitada") or answer.startswith(("não,", "nao,", "no,"))
        if not approved and not rejected:
            continue
        if rejected:
            change.status = "rejected"
            change.evaluated_at = now
            change.learning = f"Marcelo não aprovou: {question.answer.strip()[:500]}"
            decided += 1
            continue
        if change.target_type == "charter":
            agent_id = uuid.UUID(change.previous_state["agent_id"])
            charter = (await db.execute(
                select(AgentCharter).where(AgentCharter.agent_id == agent_id).with_for_update()
            )).scalar_one_or_none()
            if charter is None or any(
                str(getattr(charter, field)) != str(value)
                for field, value in change.previous_state.items() if field != "agent_id"
            ):
                change.status = "rejected"
                change.learning = "A carta mudou após a proposta; gere uma nova proposta sobre a versão atual."
                change.evaluated_at = now
                decided += 1
                continue
            for field, value in change.new_state.items():
                setattr(charter, field, Decimal(str(value)) if field == "daily_cost_budget" else value)
        elif change.target_type == "policy":
            current = await _current_policy(db)
            if (current.version if current else 0) != change.previous_state.get("version"):
                change.status = "rejected"
                change.learning = "A política mudou após a proposta; gere uma nova proposta sobre a versão atual."
                change.evaluated_at = now
                decided += 1
                continue
            db.add(OperationsPolicy(
                version=(current.version + 1) if current else 1,
                content=change.new_state["content"],
                author="operations-a2",
                change_reason=f"Aprovada na pergunta #{question.number}: {change.summary}",
            ))
        else:
            continue
        change.status = "evaluating"
        change.applied_at = now
        change.evaluation_ends_at = now + timedelta(days=7)
        decided += 1

    due_query = select(OperationsChange).where(
        OperationsChange.status == "evaluating",
        OperationsChange.evaluation_ends_at <= now,
    )
    if routine_ids is not None:
        due_query = due_query.where(OperationsChange.routine_id.in_(routine_ids))
    due = list((await db.execute(due_query.with_for_update())).scalars())
    evaluated = 0
    for change in due:
        if change.target_type != "routine":
            change.evaluated_at = now
            change.status = "kept"
            change.learning = "Janela de avaliação encerrada; mudança A2 mantida para revisão humana."
            evaluated += 1
            continue
        after = await _routine_metric(
            db, change.routine_id, change.metric_name,
            change.applied_at, change.evaluation_ends_at,
        )
        change.after_value = after
        change.evaluated_at = now
        routine = await db.get(AgentRoutine, change.routine_id) if change.routine_id else None
        worse = (
            after is not None and change.before_value is not None and
            ((change.metric_name == "failed_runs" and after > change.before_value) or
             (change.metric_name == "evidence_rate" and after < change.before_value))
        )
        state_matches = routine is not None and all(
            getattr(routine, field) == value for field, value in change.new_state.items()
        )
        if worse and change.autonomy_level in ("A0", "A1") and state_matches:
            for field, value in change.previous_state.items():
                setattr(routine, field, value)
            if change.previous_state.get("enabled") is True:
                routine.last_occurrence_at = now
            change.status = "reverted"
            change.learning = f"Métrica {change.metric_name} piorou de {change.before_value} para {after}; mudança desfeita automaticamente."
        else:
            change.status = "kept"
            if not state_matches:
                change.learning = "Estado alterado por outra intervenção; reversão automática ignorada."
            elif after is None:
                change.learning = "Sem amostra na janela de avaliação; mudança mantida para revisão humana."
            else:
                change.learning = f"Métrica {change.metric_name}: {change.before_value} → {after}; mudança mantida."
        evaluated += 1

    query = select(AgentRoutine.id).where(AgentRoutine.enabled.is_(True))
    if routine_ids is not None:
        query = query.where(AgentRoutine.id.in_(routine_ids))
    ids = list((await db.execute(query)).scalars())
    applied = 0
    for routine_id in ids:
        routine = (await db.execute(
            select(AgentRoutine).where(AgentRoutine.id == routine_id).with_for_update()
        )).scalar_one_or_none()
        if routine is None or not routine.enabled:
            continue
        recent = list((await db.execute(
            select(AgentRoutineRun)
            .where(
                AgentRoutineRun.routine_id == routine_id,
                AgentRoutineRun.occurrence_at >= now - timedelta(days=7),
            )
            .order_by(AgentRoutineRun.occurrence_at.desc()).limit(3)
        )).scalars())
        proposal = suggest_routine_change(routine, recent)
        if proposal is None:
            continue
        active = (await db.execute(
            select(OperationsChange.id).where(
                OperationsChange.routine_id == routine_id,
                OperationsChange.metric_name == proposal.metric_name,
                OperationsChange.status.in_(("proposed", "awaiting_approval", "evaluating")),
            ).limit(1)
        )).scalar_one_or_none()
        if active is not None:
            continue
        before = await _routine_metric(db, routine_id, proposal.metric_name, now - timedelta(days=7), now)
        change = OperationsChange(
            routine_id=routine_id, target_type="routine", summary=proposal.summary,
            rationale=proposal.rationale, autonomy_level=proposal.autonomy_level,
            status="evaluating", metric_name=proposal.metric_name, before_value=before,
            previous_state=proposal.previous_state, new_state=proposal.new_state,
            applied_at=now, evaluation_ends_at=now + timedelta(days=7),
        )
        for field, value in proposal.new_state.items():
            setattr(routine, field, value)
        db.add(change)
        await db.flush()
        db.add(Notification(
            source="system", severity="warning" if proposal.autonomy_level == "A0" else "info",
            title=f"Operations {proposal.autonomy_level}: {routine.title}"[:255],
            message=f"{proposal.summary}. {proposal.rationale} Avaliação até {change.evaluation_ends_at.date()}.",
            event_key=f"operations-change:{change.id}", occurred_at=now,
        ))
        applied += 1
    if applied or evaluated or decided:
        await db.commit()
    return applied + evaluated + decided


def _change_out(change: OperationsChange) -> dict:
    return {
        "id": str(change.id), "target_type": change.target_type,
        "target_id": str(change.routine_id) if change.routine_id else change.previous_state.get("agent_id"),
        "summary": change.summary, "rationale": change.rationale,
        "autonomy_level": change.autonomy_level, "status": change.status,
        "metric_name": change.metric_name,
        "before_value": float(change.before_value) if change.before_value is not None else None,
        "after_value": float(change.after_value) if change.after_value is not None else None,
        "evaluation_ends_at": change.evaluation_ends_at.isoformat() if change.evaluation_ends_at else None,
        "created_at": change.created_at.isoformat(),
    }


@router.get("/evolution")
async def get_evolution(db: AsyncSession = Depends(get_db)) -> dict:
    """Seven days of outcomes and the reversible change ledger."""
    local_tz = ZoneInfo("America/Sao_Paulo")
    today = datetime.now(local_tz).date()
    start = datetime.combine(today - timedelta(days=6), datetime.min.time(), tzinfo=local_tz).astimezone(timezone.utc)
    changes = list((await db.execute(
        select(OperationsChange).order_by(OperationsChange.created_at.desc()).limit(100)
    )).scalars())
    runs = (await db.execute(
        select(AgentRoutineRun.occurrence_at, AgentRoutineRun.status, AgentRoutineRun.cost_usd)
        .where(AgentRoutineRun.occurrence_at >= start)
    )).all()
    audit_runs = (await db.execute(
        select(AuditCheckRun.created_at, AuditCheckRun.status)
        .where(AuditCheckRun.created_at >= start)
    )).all()
    trend = {
        (today - timedelta(days=offset)).isoformat(): {
            "date": (today - timedelta(days=offset)).isoformat(),
            "routines_completed": 0, "routines_failed": 0,
            "audit_ok": 0, "audit_failed": 0,
            "cost_usd": None, "improvements_delivered": 0,
        }
        for offset in range(6, -1, -1)
    }
    for occurred_at, state, cost in runs:
        day = trend.get(occurred_at.astimezone(local_tz).date().isoformat())
        if day is None:
            continue
        if state == "completed":
            day["routines_completed"] += 1
        elif state in ("failed", "missed", "skipped_budget"):
            day["routines_failed"] += 1
        if cost is not None:
            day["cost_usd"] = (day["cost_usd"] or 0) + float(cost)
    for occurred_at, state in audit_runs:
        day = trend.get(occurred_at.astimezone(local_tz).date().isoformat())
        if day is not None:
            day["audit_ok" if state == "ok" else "audit_failed"] += 1
    for change in changes:
        if change.status == "kept" and change.evaluated_at:
            day = trend.get(change.evaluated_at.astimezone(local_tz).date().isoformat())
            if day is not None:
                day["improvements_delivered"] += 1
    return {"changes": [_change_out(change) for change in changes], "trend": list(trend.values())}


@router.post("/agent-changes", status_code=status.HTTP_201_CREATED)
async def propose_agent_change(
    payload: AgentChangeProposalIn,
    x_bridge_token: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """An agent proposes an A2 change; only Marcelo's answer may apply it."""
    _require_bridge(x_bridge_token)
    proposer = await _agent_by_slug_or_404(db, payload.agent)
    if payload.target_type == "charter":
        if payload.target_id is None:
            raise HTTPException(422, "target_id is required for a charter change")
        charter = (await db.execute(
            select(AgentCharter).where(AgentCharter.agent_id == payload.target_id)
        )).scalar_one_or_none()
        if charter is None:
            raise HTTPException(404, "Charter not found")
        allowed = {"mission", "responsibilities", "monitored_domains", "coordinates_with",
                   "never_does", "daily_run_budget", "daily_cost_budget", "escalation"}
        if not payload.new_state or set(payload.new_state) - allowed:
            raise HTTPException(422, "Unsupported charter fields")
        baseline = {field: getattr(charter, field) for field in allowed}
        validated = CharterIn.model_validate({**baseline, **payload.new_state}).model_dump(mode="json")
        new_state = {field: validated[field] for field in payload.new_state}
        previous_state = {"agent_id": str(payload.target_id), **{
            field: str(baseline[field]) if isinstance(baseline[field], Decimal) else baseline[field]
            for field in payload.new_state
        }}
    else:
        if payload.target_id is not None or set(payload.new_state) != {"content"}:
            raise HTTPException(422, "Policy change requires only content and no target_id")
        policy = await _current_policy(db)
        content = payload.new_state.get("content")
        if not isinstance(content, str) or not content.strip():
            raise HTTPException(422, "Policy content is required")
        new_state = {"content": content.strip()}
        previous_state = {"version": policy.version if policy else 0, "content": policy.content if policy else ""}
    if all(previous_state.get(field) == value for field, value in new_state.items()):
        raise HTTPException(409, "Proposal does not change the current state")
    duplicate = (await db.execute(select(OperationsChange).where(
        OperationsChange.target_type == payload.target_type,
        OperationsChange.status == "awaiting_approval",
        OperationsChange.new_state == new_state,
        OperationsChange.previous_state == previous_state,
    ).limit(1))).scalar_one_or_none()
    if duplicate is not None:
        raise HTTPException(409, "Equivalent change already awaits approval")

    relay, chat = await agent_questions.resolve_relay(db, proposer)
    now = datetime.now(timezone.utc)
    question = AgentQuestion(
        agent_id=proposer.id, relay_agent_id=relay.id if relay else None,
        telegram_chat=chat,
        question=f"Aprova a mudança A2? {payload.summary.strip()}",
        context=f"Motivo: {payload.rationale.strip()}\nNovo estado: {new_state}",
        recommendation="Responda SIM para aprovar ou NÃO para rejeitar.",
        blocking=True, urgent=False,
        notify_after=agent_questions.notify_after_for(now, False),
    )
    db.add(question)
    await db.flush()
    change = OperationsChange(
        target_type=payload.target_type, routine_id=None, question_id=question.id,
        summary=payload.summary.strip(), rationale=payload.rationale.strip(),
        autonomy_level="A2", status="awaiting_approval",
        metric_name=payload.metric_name, previous_state=previous_state,
        new_state=new_state,
    )
    db.add(change)
    db.add(Notification(
        source="system", severity="warning", title=f"Pergunta #{question.number} de {proposer.name}",
        message=question.question[:500], event_key=f"agent-question:{question.id}", occurred_at=now,
    ))
    await db.commit()
    await db.refresh(change)
    return _change_out(change)


@router.post("/changes/{change_id}:undo")
async def undo_change(
    change_id: uuid.UUID, db: AsyncSession = Depends(get_db), _admin=Depends(get_current_admin)
) -> dict:
    change = (await db.execute(
        select(OperationsChange).where(OperationsChange.id == change_id).with_for_update()
    )).scalar_one_or_none()
    if change is None:
        raise HTTPException(status_code=404, detail="Operations change not found")
    if change.status not in ("evaluating", "kept"):
        raise HTTPException(status_code=409, detail="Only applied changes can be undone")
    if change.target_type == "routine":
        routine = await db.get(AgentRoutine, change.routine_id) if change.routine_id else None
        if routine is None:
            raise HTTPException(status_code=409, detail="Changed routine no longer exists")
        if any(getattr(routine, field) != value for field, value in change.new_state.items()):
            raise HTTPException(status_code=409, detail="Routine changed since this proposal was applied")
        for field, value in change.previous_state.items():
            setattr(routine, field, value)
        if change.previous_state.get("enabled") is True:
            routine.last_occurrence_at = datetime.now(timezone.utc)
    elif change.target_type == "charter":
        charter = (await db.execute(select(AgentCharter).where(
            AgentCharter.agent_id == uuid.UUID(change.previous_state["agent_id"])
        ).with_for_update())).scalar_one_or_none()
        if charter is None or any(
            str(getattr(charter, field)) != str(value) for field, value in change.new_state.items()
        ):
            raise HTTPException(status_code=409, detail="Charter changed since this proposal was applied")
        for field, value in change.previous_state.items():
            if field != "agent_id":
                setattr(charter, field, Decimal(str(value)) if field == "daily_cost_budget" else value)
    elif change.target_type == "policy":
        current = await _current_policy(db)
        if current is None or current.version != change.previous_state["version"] + 1 or current.content != change.new_state["content"]:
            raise HTTPException(status_code=409, detail="Policy changed since this proposal was applied")
        db.add(OperationsPolicy(
            version=current.version + 1,
            content=change.previous_state["content"],
            author="operations-a2-undo",
            change_reason=f"Reversão da mudança {change.id}",
        ))
    else:
        raise HTTPException(status_code=409, detail="Unsupported change target")
    change.status = "reverted"
    change.evaluated_at = datetime.now(timezone.utc)
    change.learning = "Desfeita manualmente pelo administrador."
    await db.commit()
    await db.refresh(change)
    return _change_out(change)


# ---------------------------------------------------------------- charters


@router.get("/charters", response_model=list[CharterOut])
async def list_charters(db: AsyncSession = Depends(get_db)) -> list[CharterOut]:
    rows = (await db.execute(select(AgentCharter, Agent).join(Agent, Agent.id == AgentCharter.agent_id).order_by(Agent.name))).all()
    return [await _charter_out(db, charter, agent) for charter, agent in rows]


@router.get("/charters/{agent_id}", response_model=CharterOut)
async def get_charter(agent_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> CharterOut:
    agent = await _agent_or_404(db, agent_id)
    charter = (await db.execute(select(AgentCharter).where(AgentCharter.agent_id == agent_id))).scalar_one_or_none()
    if charter is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Charter not found")
    return await _charter_out(db, charter, agent)


@router.put("/charters/{agent_id}", response_model=CharterOut)
async def upsert_charter(
    agent_id: uuid.UUID,
    payload: CharterIn,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(get_current_admin),
) -> CharterOut:
    agent = await _agent_or_404(db, agent_id)
    charter = (await db.execute(select(AgentCharter).where(AgentCharter.agent_id == agent_id))).scalar_one_or_none()
    values = payload.model_dump(mode="json")
    values["daily_cost_budget"] = payload.daily_cost_budget
    if charter is None:
        charter = AgentCharter(agent_id=agent_id, **values)
        db.add(charter)
    else:
        for field, value in values.items():
            setattr(charter, field, value)
    await db.commit()
    await db.refresh(charter)
    return await _charter_out(db, charter, agent)


# ---------------------------------------------------------------- routines


@router.get("/routines", response_model=list[RoutineOut])
async def list_routines(
    agent_id: uuid.UUID | None = None, db: AsyncSession = Depends(get_db)
) -> list[RoutineOut]:
    query = select(AgentRoutine, Agent.name).join(Agent, Agent.id == AgentRoutine.agent_id)
    if agent_id is not None:
        query = query.where(AgentRoutine.agent_id == agent_id)
    rows = (await db.execute(query.order_by(Agent.name, AgentRoutine.title))).all()
    return [_routine_out(routine, name) for routine, name in rows]


@router.post("/routines", response_model=RoutineOut, status_code=status.HTTP_201_CREATED)
async def create_routine(
    payload: RoutineCreate, db: AsyncSession = Depends(get_db), admin=Depends(get_current_admin)
) -> RoutineOut:
    agent = await _agent_or_404(db, payload.agent_id)
    _refuse_audit_kind(payload.kind)
    routine = _new_routine(db, payload, admin.username)
    await db.commit()
    await db.refresh(routine)
    return _routine_out(routine, agent.name)


async def _routine_or_404(db: AsyncSession, routine_id: uuid.UUID) -> AgentRoutine:
    routine = await db.get(AgentRoutine, routine_id)
    if routine is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Routine not found")
    return routine


def _new_routine(
    db: AsyncSession, payload: RoutineCreate, actor: str, creator_agent_id: uuid.UUID | None = None,
) -> AgentRoutine:
    routine = AgentRoutine(**payload.model_dump(exclude={"idempotency_key"}), created_by=actor[:150],
                           updated_by=actor[:150], created_by_agent_id=creator_agent_id)
    if routine.enabled:
        routine.enabled_at = datetime.now(timezone.utc)
    db.add(routine)
    return routine


def _refuse_audit_kind(kind: str | None, current: str | None = None) -> None:
    """Audit routines exist once per tier, created by
    core/audit_routines.ensure_audit_routines: no route creates one, and no
    edit turns a routine into one or back."""
    if kind is not None and kind != current and "audit" in (kind, current):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Audit routines are provisioned per frequency tier (python -m app.core.audit_routines); "
                   "the kind cannot be set or changed here",
        )


def _apply_routine_changes(routine: AgentRoutine, changes: dict, actor: str) -> None:
    """Validate the resulting schedule, apply the changes and re-arm the
    cursor when the routine is (re-)enabled or rescheduled."""
    _refuse_audit_kind(changes.get("kind"), routine.kind)
    schedule = changes.get("schedule", routine.schedule)
    tz = changes.get("timezone", routine.timezone)
    try:
        validate_schedule(schedule, tz)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from None
    was_enabled = routine.enabled
    for field, value in changes.items():
        setattr(routine, field, value)
    routine.updated_by = actor[:150]
    if routine.enabled and (not was_enabled or "schedule" in changes or "timezone" in changes):
        # Re-arm from now: re-enabling or rescheduling must not replay (or
        # record as missed) every occurrence of the old schedule.
        routine.last_occurrence_at = datetime.now(timezone.utc)
    if routine.enabled and not was_enabled:
        routine.enabled_at = datetime.now(timezone.utc)


async def _run_routine_now(db: AsyncSession, routine: AgentRoutine, *, commit: bool = True) -> RoutineRunOut:
    """Extra occurrence now, outside the schedule (does not move the cursor).
    With ``commit=False`` the caller commits (and wakes the dispatcher)."""
    now = datetime.now(timezone.utc)
    coordinator = (await db.execute(select(Agent).where(Agent.profile_slug == COORDINATOR_SLUG))).scalar_one_or_none()
    run = await _materialize_occurrence(db, routine, now, now, coordinator)
    db.add(run)
    if commit:
        await db.commit()
    else:
        await db.flush()
    await db.refresh(run)
    if commit and run.status == "scheduled" and run.audit_batch_id is not None:
        from app.core.audit_routines import start_audit_run

        start_audit_run(run.id)
    elif commit and run.status == "scheduled":
        from app.core.dispatch_signal import wake_scheduled_dispatch

        wake_scheduled_dispatch()
    agent = await db.get(Agent, routine.agent_id)
    return RoutineRunOut.model_validate(run).model_copy(
        update={"routine_title": routine.title, "agent_id": routine.agent_id, "agent_name": agent.name if agent else None}
    )


@router.patch("/routines/{routine_id}", response_model=RoutineOut)
async def update_routine(
    routine_id: uuid.UUID,
    payload: RoutineUpdate,
    db: AsyncSession = Depends(get_db),
    admin=Depends(get_current_admin),
) -> RoutineOut:
    routine = await _routine_or_404(db, routine_id)
    _apply_routine_changes(routine, payload.model_dump(exclude_unset=True), admin.username)
    await db.commit()
    await db.refresh(routine)
    agent = await db.get(Agent, routine.agent_id)
    return _routine_out(routine, agent.name if agent else None)


@router.delete("/routines/{routine_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_routine(
    routine_id: uuid.UUID, db: AsyncSession = Depends(get_db), _admin=Depends(get_current_admin)
) -> None:
    routine = await _routine_or_404(db, routine_id)
    await db.delete(routine)
    await db.commit()


@router.post("/routines/{routine_id}:run-now", response_model=RoutineRunOut, status_code=status.HTTP_201_CREATED)
async def run_routine_now(
    routine_id: uuid.UUID, db: AsyncSession = Depends(get_db), _admin=Depends(get_current_admin)
) -> RoutineRunOut:
    """Extra occurrence now, outside the schedule (does not move the cursor)."""
    return await _run_routine_now(db, await _routine_or_404(db, routine_id))


# ---------------------------------------------------------------- runs


async def _list_runs(
    db: AsyncSession,
    *,
    agent_id: uuid.UUID | None = None,
    routine_id: uuid.UUID | None = None,
    run_status: str | None = None,
    since: datetime | None = None,
    limit: int = 200,
) -> list[RoutineRunOut]:
    query = (
        select(AgentRoutineRun, AgentRoutine, Agent.name, AgentDemand.number)
        .join(AgentRoutine, AgentRoutine.id == AgentRoutineRun.routine_id)
        .join(Agent, Agent.id == AgentRoutine.agent_id)
        .outerjoin(AgentDemand, AgentDemand.id == AgentRoutineRun.demand_id)
    )
    if agent_id is not None:
        query = query.where(AgentRoutine.agent_id == agent_id)
    if routine_id is not None:
        query = query.where(AgentRoutineRun.routine_id == routine_id)
    if run_status is not None:
        query = query.where(AgentRoutineRun.status == run_status)
    if since is not None:
        query = query.where(AgentRoutineRun.occurrence_at >= since)
    rows = (await db.execute(query.order_by(AgentRoutineRun.occurrence_at.desc()).limit(limit))).all()
    now = datetime.now(timezone.utc)
    return [
        RoutineRunOut.model_validate(run).model_copy(update={
            "routine_title": routine.title,
            "agent_id": routine.agent_id,
            "agent_name": agent_name,
            "demand_number": number,
            "overdue": run.status == "scheduled"
            and now - run.occurrence_at > timedelta(minutes=routine.deadline_minutes),
        })
        for run, routine, agent_name, number in rows
    ]


@router.get("/runs", response_model=list[RoutineRunOut])
async def list_runs(
    agent_id: uuid.UUID | None = None,
    routine_id: uuid.UUID | None = None,
    run_status: str | None = Query(default=None, alias="status"),
    since: datetime | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
) -> list[RoutineRunOut]:
    return await _list_runs(db, agent_id=agent_id, routine_id=routine_id, run_status=run_status, since=since,
                            limit=limit)


# ---------------------------------------------------------------- agent routines
#
# 2026-11-13 (Marcelo: the orchestrator "pode utilizar e programar Operação
# 24x7"; routines it creates take effect immediately, no approval). An agent
# writes with its own agt_ and an active AuthorityDelegation for
# ``operations.routines.manage`` (no project scope), an idempotency_key and
# the same switch/rate limit as mission writes (core/command_receipts.py).
# Bounds, so "immediately" never bypasses an approval: the target must be an
# active agent that has a charter and is not a code runtime (claude/codex/agy
# do code work through missions/Messages with review); the schedule may not
# push the target's enabled routines past its charter's daily run budget; an
# agent edits, deletes and runs now only the routines it created
# (created_by_agent_id). Every write is audited under its name.

ROUTINES_ACTION = "operations.routines.manage"
CODE_RUNTIMES = ("claude", "codex", "agy")
# Fields whose change can alter how often the routine runs.
_BUDGET_FIELDS = ("schedule", "timezone", "enabled")


def _routine_error(status_code: int, code: str, message: str, **context) -> HTTPException:
    return HTTPException(status_code, detail={"code": code, "message": message, **context})


async def _routine_agent(db: AsyncSession, principal: ActorPrincipal) -> tuple[Agent, str]:
    if principal.principal_type != "agent":
        raise _routine_error(403, "AGENT_ONLY", "These routes are for agents; people use /operations/routines")
    await authorize_action(db, principal, ROUTINES_ACTION)
    agent = await db.get(Agent, principal.principal_id)
    return agent, f"agent:{agent.profile_slug or agent.name}"


async def _begin_routine_write(
    db: AsyncSession, principal: ActorPrincipal, key: str | None, command: str, body: dict,
):
    """Switch + per-agent rate limit, then the mandatory §0.4 receipt."""
    enforce_command_limits(principal)
    if not key:
        raise _routine_error(422, "IDEMPOTENCY_KEY_REQUIRED", "idempotency_key is required")
    body_hash = request_hash(command, body)
    return body_hash, await begin_command(db, principal, key, command, body_hash)


def _finish_routine_write(db, principal, key, command, body_hash, status_code, out, routine_id) -> None:
    record_command(db, principal, key, command, body_hash, status_code, out,
                   target_type="agent_routine", target_id=routine_id)


async def _allowed_target(db: AsyncSession, agent_id: uuid.UUID) -> tuple[Agent, AgentCharter]:
    target = await db.get(Agent, agent_id)
    if target is None:
        raise _routine_error(404, "AGENT_NOT_FOUND", "Target agent not found")
    if not target.is_active or target.status != "active":
        raise _routine_error(422, "ROUTINE_TARGET_INACTIVE", "The target agent is inactive or retired",
                             agent_id=str(agent_id), status=target.status)
    if target.runtime_type in CODE_RUNTIMES:
        raise _routine_error(422, "ROUTINE_TARGET_NOT_ALLOWED",
                             "An agent may not schedule routines for claude/codex/agy: code work goes through "
                             "missions or Messages with review", runtime_type=target.runtime_type)
    charter = (await db.execute(select(AgentCharter).where(AgentCharter.agent_id == agent_id))).scalar_one_or_none()
    if charter is None:
        raise _routine_error(422, "ROUTINE_TARGET_WITHOUT_CHARTER",
                             "The target agent has no charter (Operação 24x7 → Agentes), so it has no budget to "
                             "bound the routine", agent_id=str(agent_id))
    return target, charter


async def assert_within_charter(
    db: AsyncSession, charter: AgentCharter, schedule: str, tz: str, exclude_routine_id: uuid.UUID | None = None,
) -> None:
    """The busiest local day (in ``tz``) of the next seven, counting this
    schedule plus the agent's other enabled routines, must fit the charter's
    daily run budget."""
    query = select(AgentRoutine.schedule, AgentRoutine.timezone).where(
        AgentRoutine.agent_id == charter.agent_id, AgentRoutine.enabled.is_(True), AgentRoutine.kind != "audit")
    if exclude_routine_id is not None:
        query = query.where(AgentRoutine.id != exclude_routine_id)
    schedules = [(schedule, tz), *(await db.execute(query)).all()]
    now = datetime.now(timezone.utc)
    busiest = 0
    for day in range(7):
        start, end = local_day_bounds(now + timedelta(days=day), tz)
        after, until = start - timedelta(microseconds=1), end - timedelta(microseconds=1)
        busiest = max(busiest, sum(len(occurrences_between(s, z, after, until, limit=500)) for s, z in schedules))
    if busiest > charter.daily_run_budget:
        raise _routine_error(422, "ROUTINE_EXCEEDS_CHARTER",
                             "This schedule would exceed the target agent's daily run budget",
                             daily_run_budget=charter.daily_run_budget, busiest_day_runs=busiest)


def _audit_routine(db: AsyncSession, routine_id: uuid.UUID, event: str, actor: str, **payload) -> None:
    db.add(AuditEvent(entity_type="agent_routine", entity_id=routine_id, event_type=event, actor=actor,
                      payload=jsonable_encoder(payload)))


async def _own_routine(db: AsyncSession, routine_id: uuid.UUID, caller: Agent) -> AgentRoutine:
    routine = (await db.execute(
        select(AgentRoutine).where(AgentRoutine.id == routine_id).with_for_update()
    )).scalar_one_or_none()
    if routine is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Routine not found")
    if routine.created_by_agent_id != caller.id:
        raise _routine_error(403, "ROUTINE_NOT_OWNED", "An agent changes only the routines it created",
                             created_by=routine.created_by)
    return routine


@router.get("/agent/routines", response_model=list[RoutineOut])
async def agent_list_routines(
    agent_id: uuid.UUID | None = None,
    principal: ActorPrincipal = Depends(get_actor_principal),
    db: AsyncSession = Depends(get_db),
) -> list[RoutineOut]:
    await _routine_agent(db, principal)
    return await list_routines(agent_id=agent_id, db=db)


@router.post("/agent/routines", response_model=RoutineOut, status_code=status.HTTP_201_CREATED)
async def agent_create_routine(
    payload: AgentRoutineCreate,
    principal: ActorPrincipal = Depends(get_actor_principal),
    db: AsyncSession = Depends(get_db),
):
    caller, actor = await _routine_agent(db, principal)
    command = "operations.routine.create"
    body = payload.model_dump(mode="json")
    body_hash, replay = await _begin_routine_write(db, principal, payload.idempotency_key, command, body)
    if replay is not None:
        return replay
    _refuse_audit_kind(payload.kind)
    target, charter = await _allowed_target(db, payload.agent_id)
    if payload.enabled:
        await assert_within_charter(db, charter, payload.schedule, payload.timezone)
    routine = _new_routine(db, payload, actor, caller.id)
    await db.flush()
    await db.refresh(routine)
    _audit_routine(db, routine.id, "routine_created", actor,
                   **payload.model_dump(mode="json", exclude={"idempotency_key"}))
    out = _routine_out(routine, target.name).model_dump(mode="json")
    _finish_routine_write(db, principal, payload.idempotency_key, command, body_hash, 201, out, routine.id)
    await db.commit()
    return JSONResponse(status_code=201, content=out)


@router.patch("/agent/routines/{routine_id}", response_model=RoutineOut)
async def agent_update_routine(
    routine_id: uuid.UUID,
    payload: AgentRoutineUpdate,
    principal: ActorPrincipal = Depends(get_actor_principal),
    db: AsyncSession = Depends(get_db),
):
    caller, actor = await _routine_agent(db, principal)
    command = "operations.routine.update"
    body = {"routine_id": str(routine_id), **payload.model_dump(mode="json", exclude_unset=True)}
    body_hash, replay = await _begin_routine_write(db, principal, payload.idempotency_key, command, body)
    if replay is not None:
        return replay
    routine = await _own_routine(db, routine_id, caller)
    changes = payload.model_dump(exclude_unset=True, exclude={"idempotency_key"})
    target, charter = await _allowed_target(db, routine.agent_id)
    schedule = changes.get("schedule", routine.schedule)
    tz = changes.get("timezone", routine.timezone)
    budget_change = any(field in changes and changes[field] != getattr(routine, field) for field in _BUDGET_FIELDS)
    if budget_change and changes.get("enabled", routine.enabled):
        try:
            validate_schedule(schedule, tz)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from None
        await assert_within_charter(db, charter, schedule, tz, exclude_routine_id=routine.id)
    before = {field: getattr(routine, field) for field in changes}
    _apply_routine_changes(routine, changes, actor)
    _audit_routine(db, routine.id, "routine_updated", actor,
                   changes={field: [before[field], value] for field, value in changes.items()
                            if before[field] != value})
    await db.flush()
    await db.refresh(routine)
    out = _routine_out(routine, target.name).model_dump(mode="json")
    _finish_routine_write(db, principal, payload.idempotency_key, command, body_hash, 200, out, routine.id)
    await db.commit()
    return JSONResponse(status_code=200, content=out)


@router.delete("/agent/routines/{routine_id}", status_code=status.HTTP_200_OK)
async def agent_delete_routine(
    routine_id: uuid.UUID,
    idempotency_key: str | None = Query(default=None, min_length=1, max_length=150),
    principal: ActorPrincipal = Depends(get_actor_principal),
    db: AsyncSession = Depends(get_db),
):
    """Delete a routine the caller created (its runs go with it). The key is
    a query parameter (DELETE has no body)."""
    caller, actor = await _routine_agent(db, principal)
    command = "operations.routine.delete"
    body = {"routine_id": str(routine_id)}
    body_hash, replay = await _begin_routine_write(db, principal, idempotency_key, command, body)
    if replay is not None:
        return replay
    routine = await _own_routine(db, routine_id, caller)
    _audit_routine(db, routine.id, "routine_deleted", actor, title=routine.title, agent_id=str(routine.agent_id),
                   schedule=routine.schedule, timezone=routine.timezone)
    out = {"deleted": True, "routine_id": str(routine.id)}
    _finish_routine_write(db, principal, idempotency_key, command, body_hash, 200, out, routine.id)
    await db.delete(routine)
    await db.commit()
    return JSONResponse(status_code=200, content=out)


@router.post("/agent/routines/{routine_id}:run-now", response_model=RoutineRunOut,
             status_code=status.HTTP_201_CREATED)
async def agent_run_routine_now(
    routine_id: uuid.UUID,
    payload: AgentRoutineCommandIn,
    principal: ActorPrincipal = Depends(get_actor_principal),
    db: AsyncSession = Depends(get_db),
):
    """Only a routine the caller created; the run still counts against its
    agent's daily budget."""
    caller, actor = await _routine_agent(db, principal)
    command = "operations.routine.run_now"
    body = {"routine_id": str(routine_id)}
    body_hash, replay = await _begin_routine_write(db, principal, payload.idempotency_key, command, body)
    if replay is not None:
        return replay
    routine = await _own_routine(db, routine_id, caller)
    await _allowed_target(db, routine.agent_id)
    _audit_routine(db, routine.id, "routine_run_now", actor, title=routine.title)
    run = await _run_routine_now(db, routine, commit=False)
    out = run.model_dump(mode="json")
    _finish_routine_write(db, principal, payload.idempotency_key, command, body_hash, 201, out, routine.id)
    await db.commit()
    if run.status == "scheduled":
        from app.core.dispatch_signal import wake_scheduled_dispatch

        wake_scheduled_dispatch()
    return JSONResponse(status_code=201, content=out)


@router.get("/agent/runs", response_model=list[RoutineRunOut])
async def agent_list_runs(
    routine_id: uuid.UUID | None = None,
    agent_id: uuid.UUID | None = None,
    limit: int = Query(default=50, ge=1, le=500),
    principal: ActorPrincipal = Depends(get_actor_principal),
    db: AsyncSession = Depends(get_db),
) -> list[RoutineRunOut]:
    await _routine_agent(db, principal)
    return await _list_runs(db, agent_id=agent_id, routine_id=routine_id, limit=limit)


# ---------------------------------------------------------------- policy


@router.get("/policy", response_model=PolicyOut | None)
async def get_policy(db: AsyncSession = Depends(get_db)) -> PolicyOut | None:
    policy = await _current_policy(db)
    return PolicyOut.model_validate(policy) if policy else None


@router.get("/policy/versions", response_model=list[PolicyOut])
async def list_policy_versions(db: AsyncSession = Depends(get_db)) -> list[PolicyOut]:
    rows = await db.execute(select(OperationsPolicy).order_by(OperationsPolicy.version.desc()))
    return [PolicyOut.model_validate(p) for p in rows.scalars()]


@router.post("/policy", response_model=PolicyOut, status_code=status.HTTP_201_CREATED)
async def publish_policy(
    payload: PolicyIn, db: AsyncSession = Depends(get_db), admin=Depends(get_current_admin)
) -> PolicyOut:
    """Append a new version (never edits in place, so any earlier text can be
    restored by publishing it again)."""
    current = await _current_policy(db)
    policy = OperationsPolicy(
        version=(current.version + 1) if current else 1,
        content=payload.content,
        change_reason=payload.change_reason,
        author=getattr(admin, "username", None) or "admin",
    )
    db.add(policy)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Policy changed concurrently, retry") from None
    await db.refresh(policy)
    return PolicyOut.model_validate(policy)


# ---------------------------------------------------------------- overview


@router.get("/overview", response_model=OperationsOverview)
async def operations_overview(db: AsyncSession = Depends(get_db)) -> OperationsOverview:
    """One row per active agent: charter present, routines, today's runs by
    status and budget consumption -- the screen's "Agentes" tab."""
    now = datetime.now(timezone.utc)
    start, end = local_day_bounds(now, "America/Sao_Paulo")
    agents = list((await db.execute(select(Agent).where(Agent.is_active.is_(True)).order_by(Agent.name))).scalars())
    charters = {c.agent_id: c for c in (await db.execute(select(AgentCharter))).scalars()}
    routine_counts: dict[uuid.UUID, tuple[int, int]] = {}
    for agent_id, enabled, count in (
        await db.execute(select(AgentRoutine.agent_id, AgentRoutine.enabled, func.count()).group_by(AgentRoutine.agent_id, AgentRoutine.enabled))
    ).all():
        total, on = routine_counts.get(agent_id, (0, 0))
        routine_counts[agent_id] = (total + count, on + (count if enabled else 0))
    today: dict[uuid.UUID, dict[str, int]] = {}
    for agent_id, run_status, count in (
        await db.execute(
            select(AgentRoutine.agent_id, AgentRoutineRun.status, func.count())
            .join(AgentRoutine, AgentRoutine.id == AgentRoutineRun.routine_id)
            .where(AgentRoutineRun.occurrence_at >= start, AgentRoutineRun.occurrence_at < end)
            .group_by(AgentRoutine.agent_id, AgentRoutineRun.status)
        )
    ).all():
        today.setdefault(agent_id, {})[run_status] = count
    policy = await _current_policy(db)
    summaries = []
    for agent in agents:
        total, on = routine_counts.get(agent.id, (0, 0))
        counts = today.get(agent.id, {})
        charter = charters.get(agent.id)
        summaries.append(AgentOperationsSummary(
            agent_id=agent.id,
            agent_name=agent.name,
            profile_slug=agent.profile_slug,
            runtime_type=agent.runtime_type,
            has_charter=charter is not None,
            routines_enabled=on,
            routines_total=total,
            today=counts,
            daily_run_budget=charter.daily_run_budget if charter else None,
            runs_counted_today=sum(v for k, v in counts.items() if k not in _NON_BUDGET_STATUSES),
        ))
    return OperationsOverview(agents=summaries, policy_version=policy.version if policy else None)


# ---------------------------------------------------------------- questions
#
# Two surfaces. /agent-questions is the agents' side (bridge token, the
# forgehub Messages MCP's ask_marcelo / list_my_questions /
# record_marcelo_answer) and is carved out of RequireAuthMiddleware in
# main.py. /questions is Marcelo's side (JWT): the Dúvidas tab lists and
# answers. Answering from either side goes through
# agent_questions.record_answer, so the agent gets the same Task either way.


def _require_bridge(token: str | None) -> None:
    if not settings.CHAT_BRIDGE_TOKEN or token != settings.CHAT_BRIDGE_TOKEN:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid bridge token")


async def _agent_by_slug_or_404(db: AsyncSession, slug: str) -> Agent:
    agent = (await db.execute(select(Agent).where(Agent.profile_slug == slug.strip()))).scalar_one_or_none()
    if agent is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"No agent with profile_slug {slug!r}")
    return agent


async def _question_out(db: AsyncSession, question: AgentQuestion) -> QuestionOut:
    out = QuestionOut.model_validate(question)
    asker = await db.get(Agent, question.agent_id)
    relay = await db.get(Agent, question.relay_agent_id) if question.relay_agent_id else None
    out.agent_name = asker.name if asker else None
    out.relay_agent_name = relay.name if relay else None
    return out


def _assert_pending(question: AgentQuestion) -> None:
    if question.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Question #{question.number} is already {question.status}",
        )


@router.post("/agent-questions", response_model=QuestionOut, status_code=status.HTTP_201_CREATED)
async def ask_question(
    payload: QuestionAskIn,
    x_bridge_token: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
) -> QuestionOut:
    """An agent asks Marcelo something (MCP ask_marcelo). Recorded and shown
    in ForgeHub at once; the Telegram message goes out with the next delivery
    pass (every minute), or at 07:00 when asked in the quiet window."""
    _require_bridge(x_bridge_token)
    await assert_acts_as(request, db, payload.agent)
    asker = await _agent_by_slug_or_404(db, payload.agent)
    from app.core.command_receipts import begin_command, record_command, request_hash
    from app.core.deps import ActorPrincipal
    principal = ActorPrincipal(principal_type="agent", principal_id=asker.id, display_name=asker.name)
    body_hash = request_hash("operations.ask_question", {
        "agent_id": str(asker.id), **payload.model_dump(mode="json", exclude={"agent"}),
    })
    if payload.idempotency_key:
        replay = await begin_command(db, principal, payload.idempotency_key, "operations.ask_question", body_hash)
        if replay is not None:
            return replay
    origin_demand_id = None
    if payload.origin_message_number is not None:
        origin_demand_id = (
            await db.execute(select(AgentDemand.id).where(AgentDemand.number == payload.origin_message_number))
        ).scalar_one_or_none()
        if origin_demand_id is None:
            raise HTTPException(status_code=404, detail=f"No message #{payload.origin_message_number}")
    question = await agent_questions.create_question(
        db, asker, question=payload.question, context=payload.context, recommendation=payload.recommendation,
        blocking=payload.blocking, urgent=payload.urgent, origin_demand_id=origin_demand_id,
    )
    out = await _question_out(db, question)
    if payload.idempotency_key:
        record_command(db, principal, payload.idempotency_key, "operations.ask_question", body_hash, 201,
                       out, target_type="agent_question", target_id=question.id)
    await db.commit()
    return out


@router.get("/agent-questions", response_model=list[QuestionOut])
async def list_agent_questions(
    agent: str,
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=200),
    x_bridge_token: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
) -> list[QuestionOut]:
    """What an agent asked (or relays). Covers both: the asker checking for
    an answer, and the relay agent finding the #number Marcelo replied to."""
    _require_bridge(x_bridge_token)
    await assert_acts_as(request, db, agent)
    who = await _agent_by_slug_or_404(db, agent)
    query = select(AgentQuestion).where(
        (AgentQuestion.agent_id == who.id) | (AgentQuestion.relay_agent_id == who.id)
    )
    if status_filter:
        query = query.where(AgentQuestion.status == status_filter)
    rows = await db.execute(query.order_by(AgentQuestion.number.desc()).limit(limit))
    return [await _question_out(db, q) for q in rows.scalars()]


@router.post("/agent-questions/{number}/relay-answer", response_model=QuestionOut)
async def relay_answer(
    number: int,
    payload: QuestionRelayAnswerIn,
    x_bridge_token: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> QuestionOut:
    """Marcelo answered in Telegram: the agent whose bot carried the question
    records it. Only that agent -- the reply exists only in its conversation,
    and any other agent "answering" would be speaking for Marcelo."""
    _require_bridge(x_bridge_token)
    relay = await _agent_by_slug_or_404(db, payload.agent)
    question = (await db.execute(select(AgentQuestion).where(AgentQuestion.number == number))).scalar_one_or_none()
    if question is None:
        raise HTTPException(status_code=404, detail=f"No question #{number}")
    if question.relay_agent_id != relay.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Question #{number} was not sent through {payload.agent!r}'s Telegram",
        )
    await agent_questions.record_answer(
        db, question, payload.answer, via="telegram", by=f"marcelo (via {relay.profile_slug})"
    )
    return await _question_out(db, question)


@router.get("/questions", response_model=list[QuestionOut])
async def list_questions(
    status_filter: str | None = Query(default=None, alias="status"),
    agent_id: uuid.UUID | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
) -> list[QuestionOut]:
    query = select(AgentQuestion)
    if status_filter:
        query = query.where(AgentQuestion.status == status_filter)
    if agent_id:
        query = query.where(AgentQuestion.agent_id == agent_id)
    rows = await db.execute(query.order_by(AgentQuestion.number.desc()).limit(limit))
    return [await _question_out(db, q) for q in rows.scalars()]


@router.get("/questions:analysis", response_model=QuestionAnalysisOut)
async def analyze_questions(
    db: AsyncSession = Depends(get_db),
    admin=Depends(get_current_admin),
) -> QuestionAnalysisOut:
    """Read-only recommendation (archive / answer) for every pending
    question, part of "Analisar e encaminhar". Rule:
    agent_questions.classify_question. Nothing is changed here."""
    return QuestionAnalysisOut(**await agent_questions.analyze_pending_questions(db))


@router.post("/questions:cancel", response_model=QuestionBulkCancelOut)
async def cancel_questions(
    payload: QuestionBulkCancelIn,
    db: AsyncSession = Depends(get_db),
    admin=Depends(get_current_admin),
) -> QuestionBulkCancelOut:
    """Archive several pending questions with one reason. Each goes through
    the single cancel (record_cancellation) in its own transaction, so each
    agent gets its own Messages task; one failure never undoes the others."""
    by = getattr(admin, "full_name", None) or getattr(admin, "username", None) or "marcelo"
    results: list[QuestionBulkCancelResult] = []
    for question_id in dict.fromkeys(payload.ids):
        question = await db.scalar(select(AgentQuestion).where(AgentQuestion.id == question_id)
            .execution_options(populate_existing=True))
        if question is None:
            results.append(QuestionBulkCancelResult(id=question_id, status="not_found", detail="Question not found"))
            continue
        number = question.number
        try:
            demand = await agent_questions.record_cancellation(db, question, payload.reason, by=by)
        except HTTPException as exc:
            await db.rollback()
            results.append(QuestionBulkCancelResult(
                id=question_id, number=number, status="already_closed" if exc.status_code == 409 else "not_found",
                detail=str(exc.detail)))
            continue
        except Exception:
            logger.exception("Bulk cancel failed for question %s", question_id)
            await db.rollback()
            results.append(QuestionBulkCancelResult(id=question_id, number=number, status="error",
                                                    detail="Não foi possível arquivar esta pergunta."))
            continue
        results.append(QuestionBulkCancelResult(id=question_id, number=number, status="cancelled",
                                                reply_demand_id=demand.id if demand else None))
    return QuestionBulkCancelOut(results=results, cancelled=sum(1 for r in results if r.status == "cancelled"))


async def _question_or_404(db: AsyncSession, question_id: uuid.UUID, *, lock: bool = False) -> AgentQuestion:
    query = select(AgentQuestion).where(AgentQuestion.id == question_id).execution_options(populate_existing=True)
    question = await db.scalar(query.with_for_update() if lock else query)
    if question is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Question not found")
    return question


@router.post("/questions/{question_id}:answer", response_model=QuestionOut)
async def answer_question(
    question_id: uuid.UUID,
    payload: QuestionAnswerIn,
    db: AsyncSession = Depends(get_db),
    admin=Depends(get_current_admin),
) -> QuestionOut:
    question = await _question_or_404(db, question_id)
    await agent_questions.record_answer(
        db, question, payload.answer, via="screen", by=getattr(admin, "username", None) or "marcelo"
    )
    return await _question_out(db, question)


@router.post("/questions/{question_id}:cancel", response_model=QuestionOut)
async def cancel_question(
    question_id: uuid.UUID,
    payload: QuestionCancelIn,
    db: AsyncSession = Depends(get_db),
    admin=Depends(get_current_admin),
) -> QuestionOut:
    """Withdraw a question without an answer. Kept, never deleted; audited, and
    the asking agent gets a Messages task saying no answer will come."""
    question = await _question_or_404(db, question_id)
    by = getattr(admin, "full_name", None) or getattr(admin, "username", None) or "marcelo"
    await agent_questions.record_cancellation(db, question, payload.reason, by=by)
    await db.refresh(question)
    return await _question_out(db, question)
