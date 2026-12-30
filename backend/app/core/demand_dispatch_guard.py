"""Serialize reservations across API instances; the external start uses a durable run ID."""
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import func, select

from app.core.agent_runs import AgentRunDispatchError
from app.core.config import settings
from app.core.demand_workflow import WorkflowBlocked, effective_dispatch_attempts, ensure_workflow_allowed, requires_reconciliation
from app.db.models.demand import AgentDemand, DISPATCH_MAX_ATTEMPTS, DISPATCH_TIMEOUT_MINUTES
from app.db.models.task import ProjectTask


async def ensure_task_dispatch_admissible(db, demand):
    """M0.6b: the task's current baseline (§4.2) and its exclusive targets
    (§4.3). Both refuse with WorkflowBlocked, so a scheduled item stays queued."""
    from app.core.dispatch_targets import assert_targets_free
    from app.core.task_baseline_guard import assert_task_baseline_current
    from app.core.message_triage import check_admission

    await check_admission(db, demand)

    if demand.origin_type == "task" and demand.origin_id is not None:
        task = await db.get(ProjectTask, demand.origin_id)
        if task is not None:
            await assert_task_baseline_current(db, task)
    await assert_targets_free(db, demand)


async def _ensure_runtime_contract_satisfiable(db, current, target_agent_id):
    """RUNTIME_CONTRACT_ENABLED only. A task's mandatory runtime skills that
    the executor cannot satisfy are a permanent refusal, like a missing
    working directory: AgentRunDispatchError, which every caller turns into a
    notified failure (the scheduled pass through _fail_dispatch, the manual
    routes into a 409). WorkflowBlocked would keep it queued forever, silently."""
    from app.core.runtime_intent import resolve_runtime_intent
    from app.db.models.agent import Agent
    from app.db.models.task import TaskExecution

    attempt = await db.get(TaskExecution, current.task_execution_id)
    if attempt is None:
        return
    agent = await db.get(Agent, target_agent_id)
    if agent is None:
        raise AgentRunDispatchError("Target agent not found")
    if agent.runtime_type not in ('claude', 'codex', 'agy'):
        return
    try:
        await resolve_runtime_intent(db, attempt.task_id, target_agent_id)
    except ValueError as exc:
        raise AgentRunDispatchError(f"Runtime contract cannot be satisfied: {exc}") from exc


async def reserve_dispatch(db, demand, target_agent_id, command_text):
    from app.api.routes.demand import _agents_already_running, _dispatch_slots, _ensure_demand_dependencies_satisfied
    from app.core.dispatch_targets import DISPATCH_ADMISSION_LOCK

    # One short transaction serializes only the admission decision. The
    # bridge call happens after commit and does not hold this lock.
    await db.execute(select(func.pg_advisory_xact_lock(DISPATCH_ADMISSION_LOCK)))
    await db.flush()
    current = (await db.execute(select(AgentDemand).where(AgentDemand.id == demand.id)
        .with_for_update().execution_options(populate_existing=True))).scalar_one()
    if current.origin_type == "incubation":
        raise WorkflowBlocked("Promote incubation to a task before execution")
    if current.dispatch_status in ("dispatched", "running") or (current.dispatch_status is None and current.agent_run_id):
        raise WorkflowBlocked("This message already has an active or reserved execution")
    if current.dispatch_status == "waiting_quota":
        raise WorkflowBlocked("Awaiting quota reset and safe continuation review")
    if requires_reconciliation(current):
        raise WorkflowBlocked("Reconcile the previous run before retrying")
    from app.core.partial_continuation import PARTIAL, assert_no_open_continuation
    await assert_no_open_continuation(db, current)  # MSG-075: the continuation does this work
    if current.dispatch_outcome == PARTIAL:
        current.dispatch_outcome = current.done_by_id = None
    if current.dispatch_status == "failed" and effective_dispatch_attempts(current) >= (current.retry_limit or DISPATCH_MAX_ATTEMPTS):
        raise WorkflowBlocked("Attempt limit reached; investigate the failure before another execution")
    # An inactive agent never runs, from any path -- the scheduled pass, a click, a reprocess
    # (MSG-082: a blocked agent is inactive; review 29/12).
    from app.db.models.agent import Agent
    if await db.scalar(select(Agent.is_active).where(Agent.id == target_agent_id)) is False:
        raise WorkflowBlocked("Target agent is inactive (blocked or retired); keep this task queued")
    if await _dispatch_slots(db) <= 0 or target_agent_id in await _agents_already_running(db):
        raise WorkflowBlocked("Execution capacity is occupied; keep this task queued")
    # M0.8 (cycle spec §3.3): an executor out of quota is busy until its reset.
    from app.core.agent_availability import unavailable_until
    until = await unavailable_until(db, target_agent_id)
    if until is not None:
        raise WorkflowBlocked(f"AGENT_UNAVAILABLE: until {until.isoformat()}")
    if current.quota_dispatch_attempts and current.target_agent_id != target_agent_id:
        raise WorkflowBlocked("Quota continuation must keep its original executor")
    unknown_quota = await db.scalar(select(AgentDemand.id).where(
        AgentDemand.target_agent_id == target_agent_id,
        AgentDemand.dispatch_status == "waiting_quota", AgentDemand.quota_reset_at.is_(None),
        AgentDemand.status != "archived").limit(1))
    if unknown_quota:
        raise WorkflowBlocked("AGENT_UNAVAILABLE: quota reset time is unknown")
    current.target_agent_id = target_agent_id
    current.command_text = command_text
    from app.core.agent_failover import executor_eligibility
    eligibility = await executor_eligibility(db, current, target_agent_id)
    if eligibility:
        raise WorkflowBlocked({"code": "EXECUTOR_NOT_ELIGIBLE", "reasons": eligibility})
    await ensure_workflow_allowed(db, current)
    await ensure_task_dispatch_admissible(db, current)
    await _ensure_demand_dependencies_satisfied(db, current)
    if not Path((current.working_path or "").strip()).is_absolute():
        raise AgentRunDispatchError("An explicit absolute working directory is required")
    if settings.RUNTIME_CONTRACT_ENABLED and current.origin_type == 'task' and current.origin_id and current.task_execution_id:
        await _ensure_runtime_contract_satisfiable(db, current, target_agent_id)
    from app.core.question_continuations import prepare_answer_context
    await prepare_answer_context(db, current)
    # A separately required approval remains bound to the actual final body.
    await ensure_workflow_allowed(db, current)
    if current.origin_type == "task" and current.origin_id is not None:
        # MISSION_PHASES_PLAN.md: the first admitted dispatch of a phase task
        # starts its phase (planned/returned -> in_progress), in this same
        # reservation transaction.
        from app.core.mission_phases import mark_phase_started
        task = await db.get(ProjectTask, current.origin_id)
        if task is not None:
            await mark_phase_started(db, task)
    current.agent_run_id = str(uuid.uuid4())
    current.dispatched_at = datetime.now(timezone.utc)
    current.dispatch_deadline_at = current.dispatched_at + timedelta(minutes=DISPATCH_TIMEOUT_MINUTES)
    from app.core.demand_workflow import record_transition
    record_transition(db, current, "attempt_reserved", extra={"attempt_number": (current.dispatch_attempts or 0) + 1})
    await db.commit()
    return current.agent_run_id
