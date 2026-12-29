"""60-day retention sweep for terminal mail (2026-08-15, Marcelo: "as
messages precisam ter um plano de limpeza podendo ficar até 60 dias").

What it protects:
  - only completed mail past DEMAND_RETENTION_DAYS is
    touched -- an open thread never ages out just because nobody looked;
  - it archives, never deletes -- the record survives;
  - a row still inside the window is left alone, whatever its state.
"""
import uuid
from datetime import datetime, timedelta, timezone

import pytest_asyncio
from sqlalchemy import delete, select, update

from app.api.routes.demand import run_demand_retention_sweep, run_failed_idle_sweep
from app.db.base import AsyncSessionLocal
from app.db.models.agent import Agent
from app.db.models.demand import DEMAND_RETENTION_DAYS, FAILED_IDLE_REMIND_DAYS, AgentDemand
from app.db.models.governance import AuditEvent
from app.db.models.notification import Notification


@pytest_asyncio.fixture
async def agent():
    suffix = uuid.uuid4().hex[:8]
    async with AsyncSessionLocal() as session:
        a = Agent(
            name=f"Retention {suffix}", agent_type="executor",
            runtime_type="claude", profile_slug=f"retention-{suffix}",
        )
        session.add(a)
        await session.commit()
        agent_id = a.id

    yield agent_id

    async with AsyncSessionLocal() as session:
        ids = (await session.execute(select(AgentDemand.id).where(AgentDemand.target_agent_id == agent_id))).scalars().all()
        await session.execute(delete(AuditEvent).where(AuditEvent.entity_id.in_(ids)))
        await session.execute(delete(AgentDemand).where(AgentDemand.failure_check_source_id.in_(ids)))
        await session.execute(delete(AgentDemand).where(AgentDemand.target_agent_id == agent_id))
        await session.execute(delete(Agent).where(Agent.id == agent_id))
        await session.commit()


async def _demand(agent_id, *, dispatch_status: str, age_days: int) -> uuid.UUID:
    async with AsyncSessionLocal() as session:
        d = AgentDemand(
            from_agent="tester",
            from_agent_id=agent_id,
            target_agent_id=agent_id,
            subject=f"retenção {uuid.uuid4().hex[:6]}",
            body="conteúdo",
            origin_type="task",
            dispatch_status=dispatch_status,
        )
        session.add(d)
        await session.commit()
        demand_id = d.id
        # Backdate updated_at (Core-level UPDATE, bypasses the ORM's
        # own onupdate=func.now() default) to simulate mail that became
        # terminal `age_days` ago.
        await session.execute(
            update(AgentDemand)
            .where(AgentDemand.id == demand_id)
            .values(updated_at=datetime.now(timezone.utc) - timedelta(days=age_days))
        )
        await session.commit()
        return demand_id


async def test_archives_completed_mail_but_keeps_failed_work_open(agent):
    old_completed = await _demand(agent, dispatch_status="completed", age_days=DEMAND_RETENTION_DAYS + 1)
    old_failed = await _demand(agent, dispatch_status="failed", age_days=DEMAND_RETENTION_DAYS + 5)

    async with AsyncSessionLocal() as db:
        archived = await run_demand_retention_sweep(db)

    assert archived >= 1
    async with AsyncSessionLocal() as session:
        statuses = (
            await session.execute(
                select(AgentDemand.id, AgentDemand.status).where(AgentDemand.id.in_([old_completed, old_failed]))
            )
        ).all()
    by_id = dict(statuses)
    assert by_id[old_completed] == "archived"
    assert by_id[old_failed] != "archived"


async def test_leaves_recent_terminal_mail_alone(agent):
    recent = await _demand(agent, dispatch_status="completed", age_days=DEMAND_RETENTION_DAYS - 1)

    async with AsyncSessionLocal() as db:
        await run_demand_retention_sweep(db)

    async with AsyncSessionLocal() as session:
        status = (
            await session.execute(select(AgentDemand.status).where(AgentDemand.id == recent))
        ).scalar_one()
    assert status != "archived"


async def test_never_touches_active_mail_no_matter_how_old(agent):
    stale_running = await _demand(agent, dispatch_status="running", age_days=DEMAND_RETENTION_DAYS + 30)

    async with AsyncSessionLocal() as db:
        await run_demand_retention_sweep(db)

    async with AsyncSessionLocal() as session:
        status = (
            await session.execute(select(AgentDemand.status).where(AgentDemand.id == stale_running))
        ).scalar_one()
    assert status != "archived"


async def test_idle_failure_is_reminded_and_never_archived_for_age(agent):
    """Digest at 3 d; never archived for age since 2026-12-29 (Marcelo: "Isso não pode acontecer"):
    the daily batch routine sends it to the agents instead."""
    old = await _demand(agent, dispatch_status="failed", age_days=40)
    idle = await _demand(agent, dispatch_status="failed", age_days=FAILED_IDLE_REMIND_DAYS + 1)
    fresh = await _demand(agent, dispatch_status="failed", age_days=1)
    today = f"failed-idle-digest:{datetime.now(timezone.utc).date().isoformat()}"
    async with AsyncSessionLocal() as session:
        await session.execute(delete(Notification).where(Notification.event_key == today))
        await session.commit()

    async with AsyncSessionLocal() as db:
        archived, reminded = await run_failed_idle_sweep(db)
    assert archived == 0 and reminded >= 1

    async with AsyncSessionLocal() as session:
        status = dict((await session.execute(select(AgentDemand.id, AgentDemand.status)
            .where(AgentDemand.id.in_([old, idle, fresh])))).all())
        notice = await session.scalar(select(Notification).where(Notification.event_key == today))
        audit = (await session.scalars(select(AuditEvent).where(AuditEvent.entity_id == old))).all()
    assert "archived" not in (status[old], status[idle], status[fresh])
    assert notice is not None and "nenhuma é arquivada por tempo" in notice.message
    assert not any((e.payload or {}).get("source") == "failure_retention" for e in audit)

    # Once a day only.
    async with AsyncSessionLocal() as db:
        assert (await run_failed_idle_sweep(db))[1] == 0
    async with AsyncSessionLocal() as session:
        await session.execute(delete(Notification).where(Notification.event_key == today))
        await session.commit()


async def test_failure_with_an_open_check_is_left_alone(agent):
    source = await _demand(agent, dispatch_status="failed", age_days=40)
    async with AsyncSessionLocal() as session:
        session.add(AgentDemand(from_agent="tester", from_agent_id=agent, target_agent_id=agent,
            subject="checagem", body="b", origin_type="task", failure_check_source_id=source))
        await session.commit()
    async with AsyncSessionLocal() as db:
        await run_failed_idle_sweep(db)
    async with AsyncSessionLocal() as session:
        assert (await session.get(AgentDemand, source)).status != "archived"


async def test_with_the_batch_on_what_agents_handle_leaves_marcelos_digest(agent, monkeypatch):
    """29/12/2026: a failure a batch analysed and kept with the agents leaves his digest; one it
    left with him, or one never analysed, stays (MSG-080)."""
    from app.core.config import settings
    monkeypatch.setattr(settings, "MESSAGE_BATCH_RESOLUTION_ENABLED", True)
    left = await _demand(agent, dispatch_status="failed", age_days=FAILED_IDLE_REMIND_DAYS + 1)
    agents_work = await _demand(agent, dispatch_status="failed", age_days=FAILED_IDLE_REMIND_DAYS + 1)
    never = await _demand(agent, dispatch_status="failed", age_days=FAILED_IDLE_REMIND_DAYS + 1)
    unanswered = await _demand(agent, dispatch_status="failed", age_days=FAILED_IDLE_REMIND_DAYS + 1)
    today = f"failed-idle-digest:{datetime.now(timezone.utc).date().isoformat()}"
    async with AsyncSessionLocal() as session:
        await session.execute(delete(Notification).where(Notification.event_key == today))
        session.add(AuditEvent(entity_type="agent_demand", entity_id=left, actor="system:test",
                               event_type="demand_batch_resolution", payload={"step": "owner"}))
        session.add(AuditEvent(entity_type="agent_demand", entity_id=agents_work, actor="system:test",
                               event_type="demand_batch_resolution", payload={"step": "applied"}))
        session.add(AuditEvent(entity_type="agent_demand", entity_id=unanswered, actor="system:test",
                               event_type="demand_batch_resolution", payload={"step": "unanswered"}))
        await session.commit()
        numbers = dict((await session.execute(select(AgentDemand.id, AgentDemand.number)
                                              .where(AgentDemand.id.in_([left, agents_work, never, unanswered])))).all())
    async with AsyncSessionLocal() as db:
        await run_failed_idle_sweep(db)
    async with AsyncSessionLocal() as session:
        notice = await session.scalar(select(Notification).where(Notification.event_key == today))
        await session.execute(delete(Notification).where(Notification.event_key == today))
        await session.commit()
    assert notice is not None and f"#{numbers[left]} " in notice.message
    assert f"#{numbers[agents_work]} " not in notice.message
    assert f"#{numbers[never]} " in notice.message
    assert f"#{numbers[unanswered]} " in notice.message
