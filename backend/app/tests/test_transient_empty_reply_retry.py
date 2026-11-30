"""Tests for transient empty-reply automatic retry in _finalize_dispatch (MSG-038)."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import delete, select

from app.api.routes.demand import _finalize_dispatch
from app.core.demand_workflow import approval_fingerprint
from app.core.transient_retry import is_transient_empty_reply
from app.db.base import AsyncSessionLocal
from app.db.models.agent import Agent
from app.db.models.agent_activity_event import AgentActivityEvent
from app.db.models.demand import AgentDemand
from app.db.models.governance import AuditEvent
from app.db.models.moodle_approval import MoodleApproval
from app.db.models.notification import Notification
from app.tests.fixtures.demand_cleanup import cleanup_agent_demands

HERMES_NO_REPLY = (
    "⚠️ No reply: auto didn't produce a reply this time, even after retries. "
    "Send `continue` to try again, or switch models with /model."
)


@pytest_asyncio.fixture
async def retry_agent():
    agent_id = uuid.uuid4()
    async with AsyncSessionLocal() as db:
        db.add(Agent(
            id=agent_id,
            name=f"Retry Fixture {agent_id.hex[:8]}",
            agent_type="executor",
            runtime_type="hermes",
            profile_slug=f"retry-{agent_id.hex[:8]}",
        ))
        await db.commit()
    try:
        yield agent_id
    finally:
        async with AsyncSessionLocal() as db:
            demand_ids = (await db.scalars(
                select(AgentDemand.id).where(AgentDemand.target_agent_id == agent_id)
            )).all()
            if demand_ids:
                await db.execute(delete(MoodleApproval).where(MoodleApproval.message_id.in_(demand_ids)))
                await db.execute(delete(AuditEvent).where(AuditEvent.entity_id.in_(demand_ids)))
            await db.execute(delete(AgentActivityEvent).where(AgentActivityEvent.agent_id == agent_id))
            await cleanup_agent_demands(db, [agent_id])
            await db.execute(delete(Notification).where(Notification.title.ilike(f"%{agent_id.hex[:8]}%")))
            await db.execute(delete(Agent).where(Agent.id == agent_id))
            await db.commit()


def test_is_transient_empty_reply_matches_only_bare_runtime_banner():
    assert is_transient_empty_reply(HERMES_NO_REPLY) is True
    assert is_transient_empty_reply("  " + HERMES_NO_REPLY + "\n") is True
    assert is_transient_empty_reply("") is False
    assert is_transient_empty_reply("I ran a command.\n" + HERMES_NO_REPLY) is False
    assert is_transient_empty_reply(HERMES_NO_REPLY + "\nExtra line") is False
    assert is_transient_empty_reply(HERMES_NO_REPLY + " " + "x" * 300) is False
    assert is_transient_empty_reply("STATUS: DONE") is False


async def _create_running_demand(db, agent_id, *, attempts=1, requires_approval=True, with_moodle=False, moodle_overrides=None, **overrides):
    run_id = str(uuid.uuid4())
    demand = AgentDemand(
        from_agent="maia",
        from_agent_id=agent_id,
        target_agent_id=agent_id,
        subject=f"Moodle retry test {agent_id.hex[:8]}",
        body="Chame moodle_execute_approved...",
        origin_type="task",
        status="new",
        working_path="/root/project/moodle",
        requires_approval=requires_approval,
        approval_status="approved" if requires_approval else None,
        dispatch_status="running",
        dispatch_attempts=attempts,
        agent_run_id=run_id,
        dispatch_deadline_at=datetime.now(timezone.utc) + timedelta(minutes=45),
        **overrides,
    )
    db.add(demand)
    await db.flush()
    if requires_approval and "approved_content_hash" not in overrides:
        demand.approved_content_hash = approval_fingerprint(demand)
    if with_moodle:
        m_vals = dict(
            message_id=demand.id,
            request_id=uuid.uuid4(),
            source_agent_id=agent_id,
            executor_id=agent_id,
            params_hash="a" * 64,
            state="approved",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=12),
            message_hash=approval_fingerprint(demand),
        )
        if moodle_overrides:
            m_vals.update(moodle_overrides)
        db.add(MoodleApproval(**m_vals))
    await db.commit()
    return demand.id, run_id


@pytest.mark.asyncio
async def test_unclaimed_moodle_empty_reply_requeues_with_backoff_until_retry_limit(retry_agent):
    async with AsyncSessionLocal() as db:
        demand_id, run1 = await _create_running_demand(db, retry_agent, attempts=1, with_moodle=True)
        before = datetime.now(timezone.utc)
        await _finalize_dispatch(db, demand_id, {"status": "completed", "output": HERMES_NO_REPLY}, expected_run_id=run1)
        await db.commit()

        d = await db.get(AgentDemand, demand_id, populate_existing=True)
        assert d.dispatch_status is None
        assert d.agent_run_id is None
        assert d.dispatch_attempts == 1
        assert d.scheduled_at is not None
        assert 50 <= (d.scheduled_at - before).total_seconds() <= 75
        events = (await db.scalars(
            select(AuditEvent.event_type).where(AuditEvent.entity_id == demand_id)
        )).all()
        assert "demand_transient_empty_reply_requeued" in events

        # Attempt 2 -> 300s backoff
        run2 = str(uuid.uuid4())
        d.dispatch_status = "running"
        d.dispatch_attempts = 2
        d.agent_run_id = run2
        await db.commit()
        before2 = datetime.now(timezone.utc)
        await _finalize_dispatch(db, demand_id, {"status": "completed", "output": HERMES_NO_REPLY}, expected_run_id=run2)
        await db.commit()
        d = await db.get(AgentDemand, demand_id, populate_existing=True)
        assert d.dispatch_status is None
        assert 290 <= (d.scheduled_at - before2).total_seconds() <= 315

        # Attempt 3 (hits retry_limit=3) -> terminal failure
        run3 = str(uuid.uuid4())
        d.dispatch_status = "running"
        d.dispatch_attempts = 3
        d.agent_run_id = run3
        await db.commit()
        await _finalize_dispatch(db, demand_id, {"status": "completed", "output": HERMES_NO_REPLY}, expected_run_id=run3)
        await db.commit()
        d = await db.get(AgentDemand, demand_id, populate_existing=True)
        assert d.dispatch_status == "failed"


@pytest.mark.asyncio
async def test_claimed_moodle_empty_reply_is_never_requeued(retry_agent):
    async with AsyncSessionLocal() as db:
        demand_id, run_id = await _create_running_demand(
            db,
            retry_agent,
            attempts=1,
            with_moodle=True,
            moodle_overrides={"state": "claimed", "claimed_at": datetime.now(timezone.utc)},
        )
        await _finalize_dispatch(db, demand_id, {"status": "completed", "output": HERMES_NO_REPLY}, expected_run_id=run_id)
        await db.commit()
        d = await db.get(AgentDemand, demand_id, populate_existing=True)
        assert d.dispatch_status == "failed"


@pytest.mark.asyncio
async def test_expiring_moodle_empty_reply_is_never_requeued(retry_agent):
    async with AsyncSessionLocal() as db:
        demand_id, run_id = await _create_running_demand(
            db,
            retry_agent,
            attempts=1,
            with_moodle=True,
            moodle_overrides={"expires_at": datetime.now(timezone.utc) + timedelta(seconds=10)},
        )
        await _finalize_dispatch(db, demand_id, {"status": "completed", "output": HERMES_NO_REPLY}, expected_run_id=run_id)
        await db.commit()
        d = await db.get(AgentDemand, demand_id, populate_existing=True)
        assert d.dispatch_status == "failed"


@pytest.mark.asyncio
async def test_reconciling_or_tampered_approval_is_never_requeued(retry_agent):
    async with AsyncSessionLocal() as db:
        d1_id, r1 = await _create_running_demand(db, retry_agent, attempts=1, requires_approval=False)
        await _finalize_dispatch(
            db, d1_id, {"status": "completed", "output": HERMES_NO_REPLY},
            expected_run_id=r1, reconciling=True,
        )
        await db.commit()
        assert (await db.get(AgentDemand, d1_id, populate_existing=True)).dispatch_status == "failed"

        d2_id, r2 = await _create_running_demand(
            db, retry_agent, attempts=1, requires_approval=True, approved_content_hash="tampered",
        )
        await _finalize_dispatch(db, d2_id, {"status": "completed", "output": HERMES_NO_REPLY}, expected_run_id=r2)
        await db.commit()
        assert (await db.get(AgentDemand, d2_id, populate_existing=True)).dispatch_status == "failed"


@pytest.mark.asyncio
async def test_non_moodle_approval_and_tool_using_run_are_never_requeued(retry_agent):
    async with AsyncSessionLocal() as db:
        # Non-Moodle requires_approval=True (e.g. sti_approval:*) has no /claim proof.
        d_sti, r_sti = await _create_running_demand(db, retry_agent, attempts=1, requires_approval=True, with_moodle=False)
        await _finalize_dispatch(db, d_sti, {"status": "completed", "output": HERMES_NO_REPLY}, expected_run_id=r_sti)
        await db.commit()
        assert (await db.get(AgentDemand, d_sti, populate_existing=True)).dispatch_status == "failed"

        # Ordinary task that already executed a tool before printing No reply.
        now = datetime.now(timezone.utc)
        d_tool, r_tool = await _create_running_demand(
            db, retry_agent, attempts=1, requires_approval=False, dispatched_at=now - timedelta(seconds=30),
        )
        db.add(AgentActivityEvent(
            agent_id=retry_agent,
            profile="retry-fixture",
            kind="tool_started",
            occurred_at=now - timedelta(seconds=10),
            delivery_id=str(uuid.uuid4()),
        ))
        await db.commit()
        await _finalize_dispatch(db, d_tool, {"status": "completed", "output": HERMES_NO_REPLY}, expected_run_id=r_tool)
        await db.commit()
        assert (await db.get(AgentDemand, d_tool, populate_existing=True)).dispatch_status == "failed"
