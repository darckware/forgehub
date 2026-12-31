"""Execution authorization is enforced at the runner boundary, not by UI buttons."""
import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select

from app.db.models.demand import AgentDemand, INCUBATION_DEFAULT_MATURATION_DAYS
from app.db.models.governance import AuditEvent
from app.db.models.operations import AgentQuestion

logger = logging.getLogger(__name__)


# Written by confirm_inactive. Deliberately free of "uncertain": the outcome is
# now a known terminal failure, so the normal retry rules apply again.
INACTIVE_CONFIRMED_ERROR = "Operator confirmed the previous run is inactive; correct the cause and authorize a retry."


class WorkflowBlocked(HTTPException):
    def __init__(self, detail):
        super().__init__(409, detail)


def effective_dispatch_attempts(demand):
    """Lifetime dispatches stay auditable; quota exits are not work failures."""
    return max(0, (demand.dispatch_attempts or 0) - (getattr(demand, "quota_dispatch_attempts", 0) or 0))


def requires_reconciliation(demand):
    return demand.dispatch_status == "failed" and bool(
        (demand.agent_run_id and not demand.dispatch_error)
        or "uncertain" in (demand.dispatch_error or "").lower())


def approval_fingerprint(demand: AgentDemand) -> str:
    content = {key: str(getattr(demand, key, None)) for key in (
        "subject", "body", "origin_type", "origin_id", "target_agent_id", "from_agent_id",
        "working_path", "project_id", "command_text", "requires_response", "channel", "channel_ref",
    )}
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def dispatch_intent_fingerprint(demand: AgentDemand) -> str:
    """Hash the authorized work independently of its currently assigned executor."""
    content = {key: str(getattr(demand, key, None)) for key in (
        "subject", "body", "origin_type", "origin_id", "from_agent_id", "working_path",
        "project_id", "command_text", "requires_response", "channel", "channel_ref",
    )}
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def assert_execution_allowed(demand: AgentDemand) -> None:
    if getattr(demand, "is_notice", False):
        raise WorkflowBlocked("A notice or return only informs; it is never executed (MSG-071)")
    if (demand.context_area or "").startswith("agent_action:"):
        # MCP-023: an agent's restart/query request is run by the backend on approval, never by an
        # agent run (review F3: reprocess used to queue one).
        raise WorkflowBlocked("An agent action request is run by ForgeHub on approval, never dispatched")
    if demand.status == "archived" or demand.consolidated_into_id is not None:
        raise WorkflowBlocked("Archived or consolidated work cannot be executed; open its current summary")
    if demand.requires_approval and (
        demand.approval_status != "approved" or demand.approved_content_hash != approval_fingerprint(demand)
    ):
        raise WorkflowBlocked("Awaiting operator approval of the current task content")


def invalidate_changed_approval(demand: AgentDemand) -> None:
    if demand.requires_approval and demand.approval_status == "approved" and demand.approved_content_hash != approval_fingerprint(demand):
        demand.approval_status = "pending"
        demand.approved_content_hash = None


def restore_demand(demand, *, status="new"):
    if demand.consolidated_into_id:
        raise WorkflowBlocked("Restore the current summary instead of its consolidated sources")
    demand.status = status
    demand.scheduled_at = None
    if demand.dispatch_outcome == "partial":
        # Restored to be decided again: it no longer follows the continuation that closed it.
        demand.done_by_id = None
    demand.requires_approval = True
    demand.approval_status = "pending"
    demand.approved_content_hash = None
    if demand.origin_type == "incubation" and demand.incubation_state == "dropped":
        demand.incubation_state = "incubating"
        demand.drop_reason = None
        demand.matures_at = datetime.now(timezone.utc) + timedelta(days=INCUBATION_DEFAULT_MATURATION_DAYS)
        demand.decision_reminded_at = None


def record_transition(db, demand, action, *, actor="system", extra=None):
    """Preserve attempt identity and evidence before another cycle can overwrite them."""
    db.add(AuditEvent(entity_type="agent_demand", entity_id=demand.id,
        event_type=f"demand_{action}", actor=actor, payload={
            "run_id": demand.agent_run_id, "dispatch_status": demand.dispatch_status,
            "error": demand.dispatch_error, "lifetime_attempts": demand.dispatch_attempts,
            "retry_limit": demand.retry_limit, **(extra or {}),
        }))


def archive_with_reason(db, demand, *, actor, reason, source, extra=None):
    """The one way a message is archived (2026-11-19, Marcelo: the agents' task
    control must be cohesive). Every path -- operator, agent, Auditor, analyser,
    retention, consolidation, missions -- leaves who archived it, from where and
    why. Before this, 199 of 271 failed tasks archived in 30 days had no trace of
    either, so nobody could tell a delivered task from a forgotten one."""
    reason = (reason or "").strip()
    if not reason:
        raise ValueError("An archive needs a reason")
    if demand.dispatch_outcome == "partial" and source not in ("partial_continuation", "done_by"):
        demand.done_by_id = None  # put away while its continuation was open: nobody did it yet
    demand.status = "archived"
    demand.decision_reason = reason[:4000]
    record_transition(db, demand, "archive", actor=actor,
        extra={"reason": demand.decision_reason, "source": source, **(extra or {})})


def cleanup_allowed(demand) -> bool:
    """Whether a cleanup may put this message away (MSG-072, 2026-12-21).

    Only work with an outcome: a completed run that isn't waiting for an answer,
    or a note already converted. Queued, waiting, parked or failed work leaves
    only through an explicit decision -- continuations nobody had run were
    erased from the queue, with the originals already closed in their favour."""
    if demand.agent_run_id and demand.dispatch_status is None:
        return False
    if demand.dispatch_status is None:
        return demand.status == "converted"
    return demand.dispatch_status == "completed" and demand.dispatch_outcome != "waiting_reply"


async def ensure_workflow_allowed(db, demand):
    assert_execution_allowed(demand)
    await _ensure_context_authorizations(db, demand)
    self_approved = bool(
        demand.requires_approval
        and demand.approval_status == "approved"
        and demand.approved_content_hash == approval_fingerprint(demand)
    )
    await _ensure_sources_authorized(db, demand, self_approved=self_approved)


async def source_authorization_missing(db, demand) -> str | None:
    """Why an agent (verifier or batch resolver) may not approve this reply or diagnosis: its source
    still waits for, or was refused, an authorization. An approval of the child skips that check, so
    only Marcelo's own may do it (MSG-080, 29/12/2026)."""
    try:
        await _ensure_sources_authorized(db, demand, self_approved=False)
    except WorkflowBlocked as exc:
        return str(exc.detail)
    return None


async def _ensure_sources_authorized(db, demand, *, self_approved: bool) -> None:
    # A continuation/diagnosis does not inherit missing source authorization
    # unless the operator explicitly approved the child task itself.
    # Refresh persisted source facts even if selection already loaded them.
    sources = {i for i in (demand.failure_check_source_id, demand.reply_to_id) if i is not None}
    pending = [(i, frozenset({demand.id})) for i in sorted(sources, key=str)]
    checked = set()
    while pending:
        source_id, ancestors = pending.pop()
        if source_id in ancestors:
            raise WorkflowBlocked("Cyclic original task context must be reconciled before execution")
        if source_id in checked:
            continue
        if len(checked) >= 32:
            raise WorkflowBlocked("Original task context exceeds the bounded review limit; consolidate its verified context")
        source = await db.get(AgentDemand, source_id, populate_existing=True)
        if source is None:
            raise WorkflowBlocked("The original task context is unavailable")
        if not self_approved and source.requires_approval and (
            source.approval_status != "approved" or source.approved_content_hash != approval_fingerprint(source)
        ):
            raise WorkflowBlocked("The original task authorization is no longer valid")
        await _ensure_context_authorizations(db, source)
        checked.add(source_id)
        next_sources = {i for i in (source.failure_check_source_id, source.reply_to_id) if i is not None}
        pending.extend((i, ancestors | {source_id}) for i in sorted(next_sources, key=str))


async def _ensure_context_authorizations(db, demand):
    """Archive is only presentation; source-specific authorizations still apply."""
    from app.db.models.moodle_approval import MoodleApproval
    from app.core.config import settings
    linked = await db.scalar(select(MoodleApproval).where(MoodleApproval.message_id == demand.id))
    if linked and (not settings.MOODLE_APPROVAL_ENABLED or linked.state != "approved" or linked.executor_id != demand.target_agent_id
                   or linked.expires_at <= datetime.now(timezone.utc)
                   or linked.message_hash != approval_fingerprint(demand)):
        raise WorkflowBlocked("Moodle authorization is missing or no longer valid")
    question = await db.scalar(select(AgentQuestion.id).where(
        AgentQuestion.origin_demand_id == demand.id, AgentQuestion.blocking.is_(True),
        AgentQuestion.status == "pending",
    ).limit(1))
    if question:
        raise WorkflowBlocked("Awaiting the operator's answer to a blocking question")


def moodle_archive_allowed(moodle, demand: AgentDemand | None = None, *, now: datetime | None = None) -> bool:
    """When a direct Moodle approval message may be archived (MSG-045 / MSG-065).

    Allowed once the Moodle flow ended (finished/rejected), or once an unclaimed
    pending/approved proposal has expired (expires_at <= now) because /authorize
    and /claim permanently refuse expired proposals and zero Moodle write could
    have occurred. A live (unexpired) pending/approved proposal or any claimed
    proposal is never archivable here.
    """
    if moodle is None:
        return True
    if moodle.state in ("finished", "rejected"):
        return True
    if moodle.state == "claimed" or moodle.claimed_at is not None:
        return False
    now = now or datetime.now(timezone.utc)
    return moodle.state in ("pending", "approved") and moodle.expires_at <= now


async def decide_demand(db, demand, payload, *, actor):
    from app.core.dispatch_signal import wake_scheduled_dispatch
    from app.core.notices import refuse_change
    from app.db.models.moodle_approval import MoodleApproval

    refuse_change(demand)
    moodle = await db.scalar(select(MoodleApproval).where(MoodleApproval.message_id == demand.id))
    # A Moodle message is decided only through its own flow. The one exception
    # (2026-11-13 / 2026-11-30, MSG-045 & MSG-065): archiving once that flow is
    # over (finished, rejected, or expired without /claim) so a spent approval
    # doesn't sit as an unarchivable zombie. A claimed run is never archived:
    # its outcome is unknown.
    if moodle is not None and not (payload.action == "archive" and moodle_archive_allowed(moodle, demand)):
        raise WorkflowBlocked("Moodle messages require the dedicated approval flow")

    investigation = payload.action in ("record_investigation", "confirm_inactive")
    if demand.consolidated_into_id and not investigation:
        raise WorkflowBlocked("This record was consolidated; deliberate on its summary")
    if demand.dispatch_status in ("dispatched", "running") or (demand.agent_run_id and demand.dispatch_status is None):
        raise WorkflowBlocked("An active or reserved execution must finish before deliberation")
    if payload.expected_updated_at is not None and demand.updated_at != payload.expected_updated_at:
        raise WorkflowBlocked("This message changed; refresh it before deciding")
    if demand.status == "archived" and payload.action != "restore" and not investigation:
        raise WorkflowBlocked("Archived work cannot be released implicitly")
    if payload.action == "archive" and requires_reconciliation(demand):
        raise WorkflowBlocked("Reconcile the uncertain execution before archiving")
    previous = {"previous_run_id": demand.agent_run_id, "previous_dispatch_status": demand.dispatch_status,
        "previous_error": demand.dispatch_error}
    now = datetime.now(timezone.utc)
    if payload.action in ("record_investigation", "confirm_inactive"):
        # A timeout or a 404 from the runner never proves the work stopped.
        # Investigating only adds evidence; the block lifts solely when the
        # operator confirms, naming the exact run, that nothing is running.
        if not requires_reconciliation(demand):
            raise WorkflowBlocked("Only an execution with an uncertain outcome can be investigated")
        if payload.action == "confirm_inactive":
            expected = demand.agent_run_id or f"#{demand.number}"
            if (payload.confirmation or "").strip() != expected:
                raise WorkflowBlocked("Type the run identifier exactly to confirm it is inactive")
            from app.core.notices import release_unread
            await release_unread(db, demand.agent_run_id)
            demand.dispatch_error = INACTIVE_CONFIRMED_ERROR
            demand.dispatch_deadline_at = None
            demand.scheduled_at = None
            demand.requires_approval = True
            demand.approval_status = "pending"
            demand.approved_content_hash = None
    elif payload.action == "authorize_retry":
        from app.core.partial_continuation import assert_no_open_continuation
        await assert_no_open_continuation(db, demand)
        if demand.dispatch_status == "waiting_quota":
            from app.core.quota_wait import quota_resume_blocker
            blocker = quota_resume_blocker(demand, now)
            if blocker:
                raise WorkflowBlocked(blocker)
            if (payload.confirmation or "").strip() != demand.agent_run_id:
                raise WorkflowBlocked("Confirm the exact run identifier after reviewing the prior effects")
            await _ensure_context_authorizations(db, demand)
            record_transition(db, demand, "quota_continuation_authorized", actor=actor,
                              extra={"result": demand.dispatch_result, "effects_reviewed": True})
            demand.quota_reset_at = None
        elif demand.dispatch_status != "failed" or requires_reconciliation(demand):
            raise WorkflowBlocked("A known terminal failure must be verified before authorizing a retry")
        if demand.origin_type != "task":
            raise WorkflowBlocked("Only an executable task can be retried")
        demand.retry_limit = max(demand.retry_limit or 3, effective_dispatch_attempts(demand) + 3)
        demand.requires_approval = True
        demand.approval_status = "approved"
        demand.approved_content_hash = approval_fingerprint(demand)
        demand.dispatch_status = None
        demand.agent_run_id = None
        demand.dispatch_deadline_at = None
        demand.dispatch_error = None
        demand.notice_sent = False
        demand.feedback_sent_at = None
        if demand.dispatch_outcome == "partial":
            demand.dispatch_outcome = demand.done_by_id = None
        # Authorizing a new budget does not execute. Explicit approval queues it.
        demand.scheduled_at = None
    elif payload.action == "approve":
        if (demand.context_area or "").startswith("agent_action:") and demand.approval_status == "approved":
            raise WorkflowBlocked("This request was already approved and run; see its result")
        if demand.dispatch_status is not None:
            raise WorkflowBlocked("Reconcile or reprocess the failed execution separately before release")
        from app.core.quota_wait import is_factory_quota_continuation
        factory_continuation = await is_factory_quota_continuation(db, demand)
        if demand.target_agent_id is None or (demand.from_agent_id is None and not factory_continuation) or not (demand.working_path or "").startswith("/"):
            raise HTTPException(400, "Define sender, executor and absolute working directory before approving")
        demand.origin_type = "task"
        demand.incubation_owner_id = None
        demand.incubation_state = None
        demand.matures_at = None
        demand.requires_approval = True
        demand.approval_status = "approved"
        demand.approved_content_hash = approval_fingerprint(demand)
        if demand.dispatch_outcome == "awaiting_authorization":
            # The re-run is told what was authorized (core/demand_thread.py).
            demand.dispatch_outcome = "authorized"
        from app.core.agent_action_requests import is_agent_action
        if is_agent_action(demand):
            demand.scheduled_at = None  # the backend runs it below, never an agent run
        elif not (demand.failure_check_source_id is not None and demand.scheduled_at and demand.scheduled_at > now):
            demand.scheduled_at = now
    elif payload.action == "reject":
        if demand.dispatch_status == "completed":
            raise WorkflowBlocked("Use the governed completion review for completed executions")
        demand.requires_approval = True
        demand.approval_status = "rejected"
        demand.approved_content_hash = None
        demand.scheduled_at = None
        if demand.dispatch_outcome == "awaiting_authorization":
            demand.dispatch_outcome = "authorization_refused"
        # The owner receives the revision request through its normal inbox.
        demand.agent_processed_at = None
    elif payload.action == "postpone":
        if demand.origin_type != "incubation" or payload.matures_at <= now:
            raise HTTPException(400, "Only incubation can be postponed, to a future date")
        demand.matures_at = payload.matures_at
        demand.incubation_state = "incubating"
        demand.decision_reminded_at = None
    elif payload.action == "restore":
        if demand.status != "archived":
            raise WorkflowBlocked("Only archived messages can be restored")
        restore_demand(demand)
    elif payload.action == "drop":
        if demand.origin_type != "incubation":
            raise WorkflowBlocked("Only incubation can be discarded")
        demand.incubation_state = "dropped"
        demand.drop_reason = payload.reason
        demand.status = "archived"
        demand.scheduled_at = None
    elif payload.action == "archive":
        from app.core.partial_continuation import assert_no_open_continuation
        await assert_no_open_continuation(db, demand)
        demand.status = "archived"
        demand.scheduled_at = None
    else:
        demand.requires_approval = True
        demand.approval_status = "pending"
        demand.approved_content_hash = None
    demand.decision_reason = payload.reason
    record_transition(db, demand, payload.action, actor=actor, extra={
        **previous, "reason": payload.reason,
        **({"source": "operator_decision"} if payload.action in ("archive", "drop") else {}), "evidence_ref": payload.evidence_ref,
        "content_hash": demand.approved_content_hash,
        "matures_at": str(payload.matures_at) if payload.matures_at else None})
    if (payload.action == "reject" and demand.origin_type == "task" and demand.dispatch_status is None
            and demand.agent_run_id is None and demand.origin_id is None and demand.task_execution_id is None):
        # The run of a project or mission task stays open: it is what stops the orchestrator from
        # dispatching the same task again (mission_dispatch.task_run_in_flight).
        # A refusal is the end of the request (MSG-087). It used to stay open until its agent pulled
        # its inbox, which the external runtimes never do. The agent is still told once, by /pending.
        archive_with_reason(db, demand, actor=actor, reason=payload.reason or "Autorização recusada.",
                            source="authorization_refused")
    await db.commit()
    await db.refresh(demand)
    if payload.action == "approve":
        from app.core.agent_action_requests import execute_approved, is_agent_action
        if is_agent_action(demand):
            await execute_approved(db, demand)
            await db.refresh(demand)
        else:
            wake_scheduled_dispatch()
    elif payload.action == "reject":
        await _tell_group_rejected(demand)
    return demand


async def _tell_group_rejected(demand) -> None:
    """A refused STI ADM approval: the person who asked hears it, as with a refused Moodle one."""
    from app.core.instructor_group import GROUP_CHANNEL, REJECTED_REPLY, is_sti_approval, send_to_group

    if demand.channel != GROUP_CHANNEL or not is_sti_approval(demand):
        return
    try:
        await send_to_group(demand.channel_ref, REJECTED_REPLY, reply_to=demand.channel_message_id)
    except Exception:
        logger.warning("Could not tell the group about rejected #%s", demand.number)
