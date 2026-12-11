"""An undecided Moodle request that expired leaves Entrada by itself; nothing else is touched."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, select

from app.api.routes.moodle_approval import run_moodle_expiry_sweep
from app.db.base import AsyncSessionLocal
from app.db.models.agent import Agent
from app.db.models.demand import AgentDemand
from app.db.models.governance import AuditEvent
from app.db.models.moodle_approval import MoodleApproval


@pytest.mark.asyncio
async def test_sweep_archives_only_expired_undecided_requests():
    agent_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    cases = {  # name: (link state, expires_at, dispatch_status)
        "expired_pending": ("pending", now - timedelta(minutes=1), None),
        "live_pending": ("pending", now + timedelta(hours=1), None),
        "expired_approved": ("approved", now - timedelta(minutes=1), None),
        "expired_pending_ran": ("pending", now - timedelta(minutes=1), "failed"),
        "expired_pending_queued": ("pending", now - timedelta(minutes=1), None),
    }
    ids = {name: uuid.uuid4() for name in cases}
    async with AsyncSessionLocal() as db:
        db.add(Agent(id=agent_id, name=f"Fonte {agent_id.hex[:8]}", profile_slug=f"fonte-{agent_id.hex[:8]}"))
        await db.flush()
        for name, (state, expires_at, dispatch_status) in cases.items():
            db.add(AgentDemand(id=ids[name], from_agent="fonte", from_agent_id=agent_id, target_agent_id=agent_id,
                               subject="Moodle: solicitação de aprovação", body="Proposta.", origin_type="task",
                               status="new", requires_approval=True, approval_status="pending",
                               dispatch_status=dispatch_status,
                               scheduled_at=now if name == "expired_pending_queued" else None))
            await db.flush()
            db.add(MoodleApproval(message_id=ids[name], request_id=uuid.uuid4(), source_agent_id=agent_id,
                                  params_hash="a" * 64, state=state, expires_at=expires_at))
        await db.commit()
    try:
        async with AsyncSessionLocal() as db:
            assert await run_moodle_expiry_sweep(db) >= 1
        async with AsyncSessionLocal() as db:
            status = {name: (await db.get(AgentDemand, ids[name])).status for name in cases}
            link = await db.scalar(select(MoodleApproval).where(MoodleApproval.message_id == ids["expired_pending"]))
            audit = (await db.scalars(select(AuditEvent).where(AuditEvent.entity_id == ids["expired_pending"]))).all()
        assert status == {"expired_pending": "archived", "live_pending": "new",
                          "expired_approved": "new", "expired_pending_ran": "new",
                          "expired_pending_queued": "new"}
        assert link.state == "pending"  # history still shows nobody decided it
        archive = [e for e in audit if (e.payload or {}).get("source") == "moodle_expiry"]
        assert archive and archive[0].actor == "system:moodle-expiry"
        async with AsyncSessionLocal() as db:  # idempotent
            await run_moodle_expiry_sweep(db)
            assert (await db.get(AgentDemand, ids["live_pending"])).status == "new"
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(delete(AuditEvent).where(AuditEvent.entity_id.in_(ids.values())))
            await db.execute(delete(MoodleApproval).where(MoodleApproval.message_id.in_(ids.values())))
            await db.execute(delete(AgentDemand).where(AgentDemand.id.in_(ids.values())))
            await db.execute(delete(Agent).where(Agent.id == agent_id))
            await db.commit()
