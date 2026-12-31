"""An unfinished task goes on by itself, once (MSG-075, 30/12/2026).

`STATUS: PARTIAL` is unfinished work, not a failed run. The sender's single
continuation, with only what is missing, is opened in the sender's name when
the run ends. While it is open the original waits for it (`dispatch_outcome =
'partial'` and `done_by_id` = the continuation): it is nobody's decision, it
isn't analysed, checked or retried. The original closes when the continuation
*ends* -- never when it is created: 11 continuations nobody had run were once
erased with their originals already closed in their favour.

A continuation that doesn't finish either opens nothing: it is the case, and
goes to the batch resolver (MSG-080). Its original closes with it.

`dispatch_status` stays "failed" on purpose: everything that asks "did this
work finish?" (deliveries, evidence, routines, dependencies) must keep hearing no.
"""
import logging
import re
import uuid
from datetime import datetime, timezone

from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.orm import aliased

from app.core.config import settings
from app.core.demand_workflow import WorkflowBlocked, archive_with_reason, record_transition
from app.db.models.demand import AgentDemand
from app.db.models.governance import AuditEvent

logger = logging.getLogger(__name__)
# Wider than MSG-073's lists on purpose, nouns and passives included ("a exclusão dos registros",
# "precisam ser excluídos"): a match only sends the item to the batch, which reads it, instead of
# running it with nobody looking.
_DESTRUCTIVE_REST = re.compile(
    r"(?i)\b(apag|exclu[ií]|exclus|delet|delec|remov|remo[cç]|elimin|esvazi|derrub|descart|destru|limp(ar|e|a|eza)\b|expurg|"
    r"desmatric|desinstal|baixa\b|purg|zerar|substitu|sobrescrev|restaur|revert|revers|cancel|desativ|deslig|bloque|suspend|suspens|revog|rotacion|"
    r"troc(ar|a)\b|matar\b|encerr|reinici|drop|truncat|wipe|reset|rollback|senha|credencia|token|produ[cç][aã]o\b|deploy)")
_PENDING = re.compile(r"(?i)\b(falt|penden|rest(a|am|ou|ante)|precis|pr[oó]xim|por fazer|n[aã]o (foi|foram|fiz|conclu))")
PARTIAL = "partial"
SETTLED = "partial_continuation"


def waiting_continuation_sql(demand=AgentDemand):
    """The original waits for its open continuation: not a person's turn."""
    child = aliased(AgentDemand)
    return and_(demand.dispatch_status == "failed", func.coalesce(demand.dispatch_outcome, "") == PARTIAL,
                exists(select(child.id).where(child.id == demand.done_by_id, child.status != "archived")))


async def open_continuation_of(db, demand) -> AgentDemand | None:
    """The continuation this original waits for, while it is open."""
    if demand.dispatch_status != "failed" or demand.dispatch_outcome != PARTIAL or demand.done_by_id is None:
        return None
    return await db.scalar(select(AgentDemand).where(AgentDemand.id == demand.done_by_id,
                                                     AgentDemand.status != "archived"))


async def assert_no_open_continuation(db, demand) -> None:
    """Running the original again, or a second continuation, would do the same work twice."""
    child = await open_continuation_of(db, demand)
    if child is not None:
        raise WorkflowBlocked(f"Continuation #{child.number} is already open for what is missing; decide on it")


def wait_for(db, source, child, *, actor, event="partial_continuation") -> None:
    """The original waits for `child`, which answers for both from here on."""
    if child.dispatch_status is None and child.agent_run_id is None and child.approval_status != "approved":
        # Whoever asked gets one answer, from the run that finishes the work.
        child.requires_response = bool(child.requires_response or source.requires_response)
        if source.channel and source.channel != "agent" and child.channel in (None, "agent"):
            child.channel, child.channel_ref = source.channel, source.channel_ref
    # No "falhou" alert for work that goes on; `_settle` makes sure whoever asked is still answered.
    source.feedback_sent_at = datetime.now(timezone.utc)
    source.dispatch_outcome = PARTIAL
    source.done_by_id = child.id
    source.scheduled_at = None
    source.decision_reason = f"Incompleta; a continuação #{child.number} faz só o que falta."
    record_transition(db, source, event, actor=actor,
                      extra={"continuation_id": str(child.id), "continuation_number": child.number})


async def _blocker(db, source, note: str = "") -> str | None:
    """Why this partial result isn't continued by itself (it follows the flow it always had)."""
    from app.core.agent_security import release_blocker
    from app.core.batch_resolution import EXCLUDED_AREAS
    from app.core.demand_continuity import continuity_blocker
    from app.core.demand_failure_check import _critical
    from app.db.models.agent import Agent
    from app.db.models.moodle_approval import MoodleApproval
    from app.db.models.operations import AgentRoutineRun

    if source.continues_id is not None:
        return "is_continuation"
    if source.failure_check_source_id is not None or source.reply_to_id is not None:
        return "check_or_reply"
    if source.origin_id is not None or source.task_execution_id is not None:
        return "project_task"  # its execution, review and dispatch are the project's
    if (source.context_area or "").startswith(EXCLUDED_AREAS):
        return "own_flow"
    if await db.scalar(select(AgentRoutineRun.id).where(AgentRoutineRun.demand_id == source.id).limit(1)):
        return "routine"  # its next occurrence does the work again
    direct_moodle = await db.scalar(select(MoodleApproval.id).where(MoodleApproval.message_id == source.id)) is not None
    blocker = await continuity_blocker(db, source, direct_moodle=direct_moodle)
    if blocker:
        return blocker
    if source.from_agent_id is None or source.target_agent_id is None or not (source.working_path or "").startswith("/"):
        return "incomplete_context"
    if source.requires_approval and source.approval_status != "approved":
        return "not_authorized"
    if await db.scalar(select(Agent.is_active).where(Agent.id == source.target_agent_id)) is not True:
        return "executor_inactive"
    if await release_blocker(db, source):
        return "agent_security"
    # Destructive or malicious: nothing of it runs again without Marcelo (MSG-073).
    return "critical" if _critical(source) or _critical_rest(source, note) else None


def _critical_rest(source, note: str) -> bool:
    """What is missing is a new ask, so it is read as one: "falta apagar os registros" never
    queues itself, wherever the agent wrote it (review 30/12)."""
    from app.core.authorization_review import (
        _BODY_DESTRUCTIVE, _DATA_OBJECT, _body_text, _first_unnegated, _plain, owner_reason,
    )
    from app.core.batch_resolution import critical_reason
    ask = AgentDemand(subject=source.subject, body=source.body, outcome_note=note, context_area=source.context_area)
    return bool(owner_reason(ask, routine=True, hard_body=True) or critical_reason(source)
                or _first_unnegated(_BODY_DESTRUCTIVE, _body_text(source.dispatch_result))
                or _DESTRUCTIVE_REST.search(_plain(note))
                # What is pending may be told only in the result: a reserved word and what it hits, same line.
                or any(_DESTRUCTIVE_REST.search(line) and (not note or _PENDING.search(line))
                       and re.search(_DATA_OBJECT, line, re.IGNORECASE)
                       for line in _body_text(source.dispatch_result).splitlines()))


async def _agent_continuation(db, source) -> tuple[bool, AgentDemand | None]:
    """(any continuation exists, the open one its own sender or executor opened during the run).

    The bridge token is shared, so a `continues` link alone proves nothing: only one whose author
    was authenticated may stand for the original (`link_continuation`)."""
    children = (await db.scalars(select(AgentDemand).where(AgentDemand.continues_id == source.id)
                                 .order_by(AgentDemand.created_at))).all()
    for child in children:
        if child.status == "archived" or child.origin_type != "task" or child.target_agent_id is None:
            continue
        proven = await db.scalar(select(AuditEvent.id).where(
            AuditEvent.entity_type == "agent_demand", AuditEvent.entity_id == child.id,
            AuditEvent.event_type == "demand_continuation_opened",
            AuditEvent.payload["proven_author"].as_boolean().is_(True)).limit(1))
        if proven and child.from_agent_id in (source.from_agent_id, source.target_agent_id):
            return True, child
    return bool(children), None


async def continue_partial(db, source, note: str | None) -> AgentDemand | None:
    """Called by the run's terminal transition, which holds the row lock and commits."""
    if not settings.MESSAGE_PARTIAL_CONTINUATION_ENABLED:
        return None
    source.dispatch_outcome = PARTIAL
    # Never kept in outcome_note: the batch reads that field as "what was asked" and would then
    # skip the body when looking for a destructive action (critical_reason).
    await db.flush()
    note = (note or "").strip()[:2000]
    if note.startswith("<") and note.endswith(">"):
        note = ""  # the contract's own model line, echoed
    blocker = await _blocker(db, source, note)
    if blocker:
        logger.info("Partial result of #%s not continued by itself: %s", source.number, blocker)
        return None
    existing, own = await _agent_continuation(db, source)
    if existing:
        if own is not None:
            wait_for(db, source, own, actor="system")
        return own
    from app.core.demand_continuity import _new_continuation
    missing = note or "O que o último resultado registrado, abaixo, aponta como pendente."
    child = await _new_continuation(db, source, missing, actor="system")
    child.requested_by = "system:partial_continuation"
    wait_for(db, source, child, actor="system")
    return child


async def _outcome_of(db, child) -> tuple[bool, AgentDemand | None]:
    """(was the work done, the open continuation that took this one's place) for an ended child."""
    from app.core.message_triage import verified_delivery
    if child.dispatch_status == "completed" and child.dispatch_outcome != "waiting_reply":
        return True, None
    if child.done_by_id is not None or await verified_delivery(db, child) is not None:
        return True, None
    # "Continuar" on the continuation itself: the original follows the new one.
    payload = await db.scalar(select(AuditEvent.payload).where(
        AuditEvent.entity_type == "agent_demand", AuditEvent.entity_id == child.id,
        AuditEvent.event_type == "demand_archive").order_by(AuditEvent.created_at.desc()).limit(1))
    next_id = (payload or {}).get("continuation_id") if child.status == "archived" else None
    return False, await db.get(AgentDemand, uuid.UUID(next_id)) if next_id else None


async def _answer_requester(db, source, done) -> None:
    """The work is done: whoever asked for the original hears it when the continuation can't tell them
    (one the agent opened by itself, already running when the original began to wait)."""
    if done.dispatch_status != "completed":
        return
    if (source.channel and source.channel != "agent" and done.channel in (None, "agent")
            and done.status != "archived"):
        # The ordinary feedback pass delivers it, with its own retries.
        done.channel, done.channel_ref, done.feedback_sent_at = source.channel, source.channel_ref, None
    told = (done.requires_response and done.from_agent_id == source.from_agent_id
            and done.target_agent_id != done.from_agent_id)
    if (source.requires_response and not told and source.from_agent_id is not None
            and source.from_agent_id != source.target_agent_id):
        from app.api.routes.demand import add_return_message
        from app.db.models.agent import Agent
        agent = await db.get(Agent, source.target_agent_id) if source.target_agent_id else None
        await add_return_message(db, source, agent, done.dispatch_result or "")


async def _settle(db, source, done) -> None:
    extra = {"continuation_id": str(done.id), "continuation_number": done.number}
    finished, successor = await _outcome_of(db, done)
    if successor is not None and successor.id != source.id:
        wait_for(db, source, successor, actor="system")
        return
    source.scheduled_at = None
    if finished:
        await _answer_requester(db, source, done)
        archive_with_reason(db, source, actor="system", source=SETTLED, extra=extra,
                            reason=f"Concluída pela continuação #{done.number}")
        return
    # Nobody did the rest: the link must not read as "done by".
    source.done_by_id = None
    # Refused first: a refusal also archives (MSG-087).
    how = "recusada" if done.approval_status == "rejected" else {
        "archived": "encerrada sem concluir", "converted": "convertida em outro item"}.get(done.status, "recusada")
    reason = f"Continuação #{done.number} {how}" + (f": {done.decision_reason}" if done.decision_reason else "")
    if (source.channel and source.channel != "agent"
            and not (done.channel == source.channel and done.feedback_sent_at is not None)):
        # Someone outside still waits for an answer: back to an ordinary unfinished item, which the
        # feedback pass answers (retrying) and a person or the batch closes.
        source.feedback_sent_at = None
        source.decision_reason = reason[:4000]
        record_transition(db, source, "partial_continuation_ended", extra={**extra, "reason": reason[:4000]})
        return
    archive_with_reason(db, source, actor="system", source=SETTLED, reason=reason, extra=extra)


async def settle_partial_originals(db) -> int:
    """Close each original whose continuation ended: finished, archived, converted or refused.
    One transaction per original, no network call; commits."""
    child = aliased(AgentDemand)
    ended = select(AgentDemand, child).join(child, child.id == AgentDemand.done_by_id).where(
        AgentDemand.dispatch_status == "failed", AgentDemand.dispatch_outcome == PARTIAL,
        AgentDemand.status != "archived",
        or_(and_(child.dispatch_status == "completed", func.coalesce(child.dispatch_outcome, "") != "waiting_reply"),
            child.status.in_(("archived", "converted")),
            and_(child.dispatch_status.is_(None), child.agent_run_id.is_(None), child.approval_status == "rejected")))
    ids = (await db.scalars(ended.with_only_columns(AgentDemand.id).order_by(AgentDemand.number).limit(100))).all()
    settled = 0
    for source_id in ids:
        try:
            row = (await db.execute(ended.where(AgentDemand.id == source_id)
                                    .with_for_update(skip_locked=True).execution_options(populate_existing=True))).first()
            if row is not None:
                await _settle(db, *row)
                settled += 1
            await db.commit()
        except Exception:
            await db.rollback()
            logger.exception("Original %s not settled after its continuation ended", source_id)
    return settled
