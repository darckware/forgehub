"""Fila de execução (2026-12-28): GET /demands/dispatch-queue shows what runs
now and every queued task in the scheduled pass's own order, with why each
waits. It reads the same `_plan_dispatch` the pass uses and writes nothing."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select

from app.core.authorization_review import EVAL_AREA_PREFIX
from app.core.config import settings
from app.db.base import AsyncSessionLocal
from app.db.models.agent import Agent
from app.db.models.demand import AgentDemand


@pytest_asyncio.fixture
async def client(admin_headers):
    from app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test", headers=admin_headers) as ac:
        yield ac


@pytest_asyncio.fixture
async def world(monkeypatch):
    monkeypatch.setattr(settings, "MAX_CONCURRENT_DISPATCHES", settings.MAX_CONCURRENT_DISPATCHES_CEILING)
    suffix = uuid.uuid4().hex[:8]
    now = datetime.now(timezone.utc)
    async with AsyncSessionLocal() as db:
        busy = Agent(name=f"Busy {suffix}", agent_type="executor", runtime_type="claude", profile_slug=f"busy-{suffix}")
        free = Agent(name=f"Free {suffix}", agent_type="executor", runtime_type="codex", profile_slug=f"free-{suffix}")
        db.add_all([busy, free])
        await db.flush()

        def task(agent, subject, **kw):
            return AgentDemand(from_agent="t", from_agent_id=agent.id, target_agent_id=agent.id, subject=f"{subject} {suffix}",
                               body="x", origin_type="task", working_path="/srv/forgehub-test/q", **kw)
        rows = {
            "running": task(busy, "rodando", dispatch_status="running", agent_run_id=str(uuid.uuid4()), dispatched_at=now),
            "behind_running": task(busy, "atras do rodando", scheduled_at=now - timedelta(hours=2)),
            "old": task(free, "comum antiga", scheduled_at=now - timedelta(hours=3)),
            "review": task(free, "verificacao", scheduled_at=now - timedelta(minutes=1),
                           context_area=f"{EVAL_AREA_PREFIX}{uuid.uuid4()}"),
            "later": task(free, "futura", scheduled_at=now + timedelta(hours=1)),
        }
        db.add_all(rows.values())
        await db.commit()
        ids = {key: str(row.id) for key, row in rows.items()}
        agents = (busy.id, free.id)
    yield ids
    async with AsyncSessionLocal() as db:
        await db.execute(delete(AgentDemand).where(AgentDemand.target_agent_id.in_(agents)))
        await db.execute(delete(Agent).where(Agent.id.in_(agents)))
        await db.commit()


async def test_queue_shows_the_dispatch_order_and_why_each_waits(client, world):
    response = await client.get("/api/v1/demands/dispatch-queue")
    assert response.status_code == 200
    body = response.json()
    assert world["running"] in [row["id"] for row in body["running"]]
    mine = [row for row in body["queue"] if row["id"] in world.values()]
    order = [next(key for key, value in world.items() if value == row["id"]) for row in mine]
    # The review jumps the older ordinary task of its own agent; the future one comes last.
    assert order.index("review") < order.index("old")
    assert order[-1] == "later"
    state = {key: row["state"] for key, row in zip(order, mine)}
    assert state["review"] == "next"
    assert state["old"] == "agent_queued"
    assert state["behind_running"] == "agent_running"
    assert state["later"] == "scheduled"
    assert mine[order.index("review")]["is_review"] is True
    # Basic data on every row (29/12/2026): created, requester, description.
    assert all(row["created_at"] and "from_agent_name" in row and "description" in row and "requested_by" in row
               for row in mine + body["running"])
    positions = [row["position"] for row in body["queue"]]
    assert positions == sorted(positions) and positions[0] == 1


async def test_reading_the_queue_changes_nothing(client, world):
    async with AsyncSessionLocal() as db:
        before = {row.id: (row.updated_at, row.executor_wait_checked_at, row.dispatch_status)
                  for row in (await db.scalars(select(AgentDemand).where(AgentDemand.id.in_([uuid.UUID(v) for v in world.values()])))).all()}
    assert (await client.get("/api/v1/demands/dispatch-queue")).status_code == 200
    async with AsyncSessionLocal() as db:
        after = {row.id: (row.updated_at, row.executor_wait_checked_at, row.dispatch_status)
                 for row in (await db.scalars(select(AgentDemand).where(AgentDemand.id.in_(list(before))))).all()}
    assert after == before


async def test_a_short_view_still_shows_what_runs_first(client, world):
    """The pass reorders by priority, so the view plans everything and only
    then cuts: with room for one row, it is the task that starts first."""
    body = (await client.get("/api/v1/demands/dispatch-queue", params={"limit": 1})).json()
    assert body["truncated"] is True and len(body["queue"]) == 1
    first = body["queue"][0]
    assert first["position"] == 1 and first["state"] == "next"


async def test_work_waiting_for_an_authorization_is_not_in_the_queue(client, world):
    """MSG-089: #43104 counted as queued while it waited in Aprovações."""
    async with AsyncSessionLocal() as db:
        row = await db.get(AgentDemand, uuid.UUID(world["old"]))
        row.requires_approval, row.approval_status = True, "pending"
        await db.commit()
    ids = {r["id"] for r in (await client.get("/api/v1/demands/dispatch-queue")).json()["queue"]}
    assert world["old"] not in ids and world["review"] in ids
    async with AsyncSessionLocal() as db:
        (await db.get(AgentDemand, uuid.UUID(world["old"]))).approval_status = "approved"
        await db.commit()
    assert world["old"] in {r["id"] for r in (await client.get("/api/v1/demands/dispatch-queue")).json()["queue"]}
