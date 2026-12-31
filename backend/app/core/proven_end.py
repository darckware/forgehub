"""A run the host proves ended doesn't hold its agent forever (MSG-076, 30/12/2026).

On 19/12 the bridge died for lack of memory and took two runs with it (#42693, #42694). Their
outcome was unknown, so Aramis and Porthus stayed "busy" for nine days until someone looked.

The bridge now proves the end: it restarted after the run began and no process of that run is left
(host-bridge/run_liveness.py). What the run *did* stays unknown, so this never repeats nor
continues it: the slot is freed, the evidence is recorded and the case is unfinished work, which
the batch resolver (MSG-080) or Marcelo decides after checking what already happened. Without the
proof, MSG-004 stands and the operator reconciles.
"""
from datetime import datetime, timezone

from sqlalchemy import select

from app.core.config import settings
from app.core.demand_workflow import record_transition
from app.db.models.demand import AgentDemand
from app.db.models.governance import AuditEvent
from app.db.models.moodle_approval import MoodleApproval
from app.db.models.task import TaskExecution

# Free of "uncertain" and of "ended as 'stale'": the end is known, what it produced isn't.
INTERRUPTED_ERROR = "The run was interrupted (the host bridge restarted) and is proven ended; check what it did before retrying."
INTERRUPTED_NOTE = ("Execução interrompida: a ponte reiniciou e não encontrou mais nenhum processo desta execução. "
                    "O que ela chegou a fazer não foi registrado.")


def ended_proof(run: dict, run_id: str | None) -> dict | None:
    """The bridge's proof, only when it names this very run."""
    proof = run.get("ended_proof") if settings.MESSAGE_PROVEN_END_ENABLED and run.get("status") == "stale" else None
    if not isinstance(proof, dict) or not run_id or proof.get("run_id") != run_id:
        return None
    started, restarted = proof.get("run_started_at"), proof.get("bridge_started_at")
    if not (isinstance(started, str) and isinstance(restarted, str) and started < restarted):
        return None
    return {key: str(proof.get(key))[:200] for key in
            ("run_id", "method", "pid", "run_started_at", "bridge_started_at", "observed_at")}


async def record_proven_end(db, demand: AgentDemand, proof: dict) -> None:
    """State of the message, before the caller marks the failure. Caller holds the lock and commits."""
    record_transition(db, demand, "run_end_proven", extra={
        "evidence_ref": f"bridge:agent-runs/{proof['run_id']}", "proof": proof})
    demand.scheduled_at = None
    demand.task_execution_at = datetime.now(timezone.utc)
    demand.dispatch_result = INTERRUPTED_NOTE
    if demand.status == "archived" or demand.consolidated_into_id is not None:
        return
    demand.dispatch_outcome = "partial"  # unfinished work, with no continuation: done_by_id stays empty
    # outcome_note stays: it is what was authorized, and the critical gate must keep reading it.
    demand.done_by_id = None
    if demand.task_execution_id is not None:
        # The project's own flow decides from here, as after any failed execution.
        execution = await db.get(TaskExecution, demand.task_execution_id)
        if execution is not None and execution.status in ("pending", "running"):
            execution.status, execution.outcome_summary = "failed", INTERRUPTED_NOTE
            execution.finished_at = demand.task_execution_at
        return
    # An authorization was for that one run, which may have used it. The Moodle keeps its own state
    # (a claimed proposal never runs twice).
    if demand.requires_approval and demand.approval_status == "approved" and await db.scalar(
            select(MoodleApproval.id).where(MoodleApproval.message_id == demand.id)) is None:
        demand.approval_status = "pending"
        demand.approved_content_hash = None


def was_interrupted(demand) -> bool:
    return INTERRUPTED_NOTE in (getattr(demand, "dispatch_result", None) or "")


async def previous_run_interrupted(db, demand) -> bool:
    """A project task is dispatched again through a new message: its last run was the interrupted one."""
    if demand.origin_id is None or was_interrupted(demand):
        return False
    last = await db.scalar(select(AgentDemand).where(
        AgentDemand.origin_id == demand.origin_id, AgentDemand.id != demand.id,
        AgentDemand.failure_check_source_id.is_(None),  # a check only looks at the run
        AgentDemand.dispatched_at.isnot(None)).order_by(AgentDemand.dispatched_at.desc()).limit(1))
    return last is not None and was_interrupted(last)


async def _last_approver(db, demand) -> str:
    return await db.scalar(select(AuditEvent.actor).where(
        AuditEvent.entity_type == "agent_demand", AuditEvent.entity_id == demand.id,
        AuditEvent.event_type.in_(("demand_approve", "demand_authorize_retry")))
        .order_by(AuditEvent.created_at.desc()).limit(1)) or ""


async def approver_of(db, demand) -> str:
    """Who gave the authorization in force, for the agent's prompt: never Marcelo for an agent's."""
    if not demand.requires_approval:
        return "o Marcelo"
    actor = await _last_approver(db, demand)
    if actor.startswith("agent:"):
        return f"o agente {actor.removeprefix('agent:')}"
    return "o ForgeHub" if actor.startswith("system") else "o Marcelo"


async def _approved_by_owner(db, demand) -> bool:
    """The configured owner himself: another admin, an agent or no record at all is not him."""
    import uuid
    from app.core.config import settings
    from app.db.models.user import User
    try:
        owner = await db.get(User, uuid.UUID(settings.MOODLE_APPROVAL_OWNER_ID))
    except ValueError:
        return False
    return owner is not None and await _last_approver(db, demand) == owner.username


async def release_line(db, demand) -> str:
    """What this run may do about merge, push and deploy, said in every dispatch: only Marcelo
    releases them (MSG-090). From the record of who approved or asked, never from the text."""
    from app.core.demand_workflow import approval_fingerprint
    by_owner = (demand.requested_by or "").startswith("owner:")
    if demand.requires_approval and demand.approval_status == "approved" \
            and demand.approved_content_hash == approval_fingerprint(demand):
        by_owner = by_owner or await _approved_by_owner(db, demand)
    if by_owner:
        return ("\n\nMerge, push e deploy (regra MSG-090): esta tarefa foi pedida ou autorizada pelo Marcelo. Faça-os só "
                "se o pedido os inclui claramente, e só no que ele descreve; senão, peça a autorização dele.")
    return ("\n\nMerge, push e deploy (regra MSG-090): só o Marcelo libera, e esta tarefa não tem essa liberação, diga o "
            "texto o que disser. Não faça merge na branch principal, push para o remoto nem deploy em produção. Se é o que "
            "falta, termine com STATUS: BLOCKED | AUTORIZAÇÃO: merge/deploy de <repositório, branch e commit exato>.")


async def authorization_used_by_owner(db, demand) -> bool:
    """The interrupted run was using an authorization no agent gave: only he gives it again."""
    if not (was_interrupted(demand) and demand.requires_approval and demand.approval_status == "pending"):
        return False
    actor = await _last_approver(db, demand)
    if actor.startswith("system") and (demand.requested_by or "").startswith("owner:"):
        return True  # his request was the authorization (MSG-077)
    return not actor.startswith(("agent:", "system"))
