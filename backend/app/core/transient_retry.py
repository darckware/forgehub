"""Safe automatic requeue for transient empty-reply runtime glitches (MSG-038).

When a Hermes/LLM provider returns its empty-reply banner (e.g.
``⚠️ No reply: auto didn't produce a reply this time, even after retries.``)
with exit code 0 and zero work performed, failing terminally on attempt 1 drops
valid approved work (such as Moodle approvals from WhatsApp groups, #42473).

Requeue is strictly bounded to cases where zero external side effects could
have occurred (for Moodle: strictly ``state == 'approved'`` with
``claimed_at IS NULL`` and ``expires_at`` still valid past the retry delay).
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.demand_workflow import (
    approval_fingerprint,
    effective_dispatch_attempts,
    record_transition,
)
from app.db.models.agent_activity_event import AgentActivityEvent
from app.db.models.demand import (
    DISPATCH_MAX_ATTEMPTS,
    DISPATCH_TRANSIENT_RETRY_DELAYS_SECONDS,
    AgentDemand,
)
from app.db.models.moodle_approval import MoodleApproval

_TRANSIENT_NO_REPLY_RE = re.compile(
    r"^\s*⚠️\s*No reply:[^\n]*didn't produce a reply\b[^\n]*\Z",
    re.IGNORECASE,
)
_MAX_EMPTY_REPLY_LEN = 300


def is_transient_empty_reply(reply_body: str | None) -> bool:
    """Return True only when the entire output is the runtime's empty-reply banner."""
    text = (reply_body or "").strip()
    if not text or len(text) > _MAX_EMPTY_REPLY_LEN:
        return False
    return bool(_TRANSIENT_NO_REPLY_RE.match(text))


async def requeue_transient_empty_reply(
    db: AsyncSession,
    demand: AgentDemand,
    reply_body: str | None,
    *,
    run_status: str | None,
    reconciling: bool = False,
    now: datetime | None = None,
) -> bool:
    """Requeue a demand that ended with a transient empty reply and zero side effects.

    Returns True if requeued (caller must stop terminal failure processing),
    False otherwise (caller proceeds with normal terminal failure).
    """
    if reconciling or run_status != "completed":
        return False
    if not is_transient_empty_reply(reply_body):
        return False
    if demand.status == "archived" or demand.consolidated_into_id is not None:
        return False
    if demand.origin_type != "task" or getattr(demand, "task_execution_id", None) is not None:
        return False
    if (demand.context_area or "").startswith("agent_action:"):
        return False
    if (
        demand.target_agent_id is None
        or demand.from_agent_id is None
        or not (demand.working_path or "").startswith("/")
    ):
        return False
    if demand.requires_approval and (
        demand.approval_status != "approved"
        or demand.approved_content_hash != approval_fingerprint(demand)
    ):
        return False

    retry_limit = demand.retry_limit or DISPATCH_MAX_ATTEMPTS
    if effective_dispatch_attempts(demand) >= retry_limit:
        return False

    now = now or datetime.now(timezone.utc)
    attempts = max(1, demand.dispatch_attempts or 1)
    delay_index = min(attempts - 1, len(DISPATCH_TRANSIENT_RETRY_DELAYS_SECONDS) - 1)
    delay_seconds = DISPATCH_TRANSIENT_RETRY_DELAYS_SECONDS[delay_index]
    retry_at = now + timedelta(seconds=delay_seconds)

    moodle = await db.scalar(
        select(MoodleApproval)
        .where(MoodleApproval.message_id == demand.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if demand.requires_approval and moodle is None:
        # Non-Moodle single-effect approvals (e.g. sti_approval:*) have no
        # transactional /claim table proving zero writes occurred in turn 1.
        return False
    if moodle is not None:
        if (
            moodle.state != "approved"
            or moodle.claimed_at is not None
            or moodle.executor_id != demand.target_agent_id
            or moodle.message_hash != approval_fingerprint(demand)
            or moodle.expires_at <= retry_at
        ):
            return False
    if demand.dispatched_at is not None:
        ran_tool = await db.scalar(
            select(AgentActivityEvent.id)
            .where(
                AgentActivityEvent.agent_id == demand.target_agent_id,
                AgentActivityEvent.kind.in_(("tool_started", "tool_ended")),
                AgentActivityEvent.occurred_at >= demand.dispatched_at,
            )
            .limit(1)
        )
        if ran_tool is not None:
            return False

    previous_run_id = demand.agent_run_id
    record_transition(
        db,
        demand,
        "transient_empty_reply_requeued",
        extra={
            "previous_run_id": previous_run_id,
            "delay_seconds": delay_seconds,
            "scheduled_at": retry_at.isoformat(),
            "reply": (reply_body or "").strip()[:300],
        },
    )
    demand.dispatch_status = None
    demand.agent_run_id = None
    demand.dispatch_deadline_at = None
    demand.dispatch_outcome = None
    demand.outcome_note = None
    demand.dispatch_error = (
        f"Transient empty reply from runtime; automatic retry scheduled in {delay_seconds}s."
    )
    demand.scheduled_at = retry_at
    return True
