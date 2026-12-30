"""MSG-076: a run the host proves ended frees its agent; nothing runs again by itself."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.api.routes import demand as routes
from app.core.batch_resolution import collect
from app.core.config import settings
from app.core.demand_thread import build_thread_prompt
from app.core.demand_workflow import approval_fingerprint, requires_reconciliation
from app.core.proven_end import INTERRUPTED_ERROR, INTERRUPTED_NOTE
from app.db.models.demand import AgentDemand
from app.db.models.governance import AuditEvent
from app.main import app

pytest_plugins = ["app.tests.test_demand_consolidation"]


@pytest.fixture(autouse=True)
def enabled(monkeypatch):
    for name in ("MESSAGE_PROVEN_END_ENABLED", "MESSAGE_PARTIAL_CONTINUATION_ENABLED",
                 "MESSAGE_BATCH_RESOLUTION_ENABLED", "MESSAGE_BATCH_RESOLUTION_DAILY_ENABLED"):
        monkeypatch.setattr(settings, name, True)


def _stale(run_id, **proof):
    return {"run_id": run_id, "status": "stale", "output": "", "error": "", "ended_proof": {
        "run_id": run_id, "method": "session+marker scan", "pid": 123, "run_started_at": "2026-12-30T10:00:00",
        "bridge_started_at": "2026-12-30T10:05:00", "observed_at": "2026-12-30T10:06:00", **proof}}


async def _ready(db, demand, **values):
    demand.subject, demand.body = f"Revisar guias {uuid.uuid4().hex[:8]}", "Revise os guias do projeto."
    demand.context_area = demand.project_id = demand.dispatch_result = None
    demand.working_path = "/srv/forgehub-test/project"
    for key, value in values.items():
        setattr(demand, key, value)
    await db.commit()


async def _pass(db, demand, monkeypatch, run):
    async def poll(_):
        return run
    monkeypatch.setattr(routes, "poll_agent_run", poll)
    await routes.run_dispatch_completion_pass(db)
    await db.commit()  # the loop closes its session here; the test's must let go of the row lock
    await db.refresh(demand)


async def _events(db, demand, kind):
    return list((await db.scalars(select(AuditEvent).where(
        AuditEvent.entity_id == demand.id, AuditEvent.event_type == kind))).all())


@pytest.mark.parametrize("already_uncertain", [True, False])
async def test_the_proof_frees_the_agent_and_repeats_nothing(recovery_db, test_suite_agent, monkeypatch, already_uncertain):
    db, demand, _ = recovery_db
    values = {} if already_uncertain else {"dispatch_status": "running", "dispatch_error": None}
    await _ready(db, demand, **values)
    attempts = demand.dispatch_attempts
    assert test_suite_agent in await routes._agents_already_running(db)
    await _pass(db, demand, monkeypatch, _stale(demand.agent_run_id))
    assert (demand.dispatch_status, demand.dispatch_error, demand.dispatch_outcome) == (
        "failed", INTERRUPTED_ERROR, "partial")
    assert not requires_reconciliation(demand) and demand.scheduled_at is None and demand.done_by_id is None
    assert test_suite_agent not in await routes._agents_already_running(db)
    assert INTERRUPTED_NOTE in demand.dispatch_result and demand.dispatch_attempts == attempts
    [event] = await _events(db, demand, "demand_run_end_proven")
    assert event.payload["proof"]["run_id"] == demand.agent_run_id
    assert await db.scalar(select(AgentDemand.id).where(AgentDemand.continues_id == demand.id)) is None
    # It is the batch's to decide, once: the next pass finds nothing to do.
    assert demand.id in {d.id for _, d in (await collect(db))[0]}
    await _pass(db, demand, monkeypatch, _stale(demand.agent_run_id))
    assert len(await _events(db, demand, "demand_run_end_proven")) == 1


@pytest.mark.parametrize("case", ["no_proof", "other_run", "not_restarted", "malformed", "switch_off"])
async def test_without_the_proof_the_run_stays_uncertain(recovery_db, test_suite_agent, monkeypatch, case):
    db, demand, _ = recovery_db
    await _ready(db, demand)
    run = _stale(demand.agent_run_id)
    if case == "no_proof":
        run.pop("ended_proof")
    elif case == "other_run":
        run["ended_proof"]["run_id"] = str(uuid.uuid4())
    elif case == "not_restarted":
        run["ended_proof"]["bridge_started_at"] = "2026-12-30T09:00:00"
    elif case == "malformed":
        run["ended_proof"] = "yes"
    else:
        monkeypatch.setattr(settings, "MESSAGE_PROVEN_END_ENABLED", False)
    await _pass(db, demand, monkeypatch, run)
    assert requires_reconciliation(demand)
    assert test_suite_agent in await routes._agents_already_running(db)


async def test_a_used_authorization_is_asked_again(recovery_db, monkeypatch):
    db, demand, _ = recovery_db
    await _ready(db, demand, requires_approval=True, approval_status="approved")
    demand.approved_content_hash = approval_fingerprint(demand)
    await db.commit()
    await _pass(db, demand, monkeypatch, _stale(demand.agent_run_id))
    assert (demand.approval_status, demand.approved_content_hash) == ("pending", None)


async def test_an_archived_run_frees_the_agent_without_coming_back(recovery_db, test_suite_agent, monkeypatch):
    db, demand, _ = recovery_db
    await _ready(db, demand, status="archived")
    await _pass(db, demand, monkeypatch, _stale(demand.agent_run_id))
    assert demand.status == "archived" and demand.dispatch_outcome is None
    assert test_suite_agent not in await routes._agents_already_running(db)


async def test_a_retry_is_told_to_check_what_was_done(recovery_db, monkeypatch, admin_headers):
    db, demand, _ = recovery_db
    await _ready(db, demand, dispatch_attempts=1)
    assert "interrompida" not in build_thread_prompt(demand, None)
    await _pass(db, demand, monkeypatch, _stale(demand.agent_run_id))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test", headers=admin_headers) as client:
        response = await client.post(f"/api/v1/demands/{demand.id}:reprocess")
    assert response.status_code == 200, response.text
    await db.refresh(demand)
    assert demand.dispatch_outcome is None
    assert "não repita nada já feito" in build_thread_prompt(demand, None)


async def test_reconcile_on_the_screen_uses_the_same_proof(recovery_db, monkeypatch, admin_headers):
    db, demand, _ = recovery_db
    await _ready(db, demand)
    run = _stale(demand.agent_run_id)

    async def poll(_):
        return run
    monkeypatch.setattr(routes, "poll_agent_run", poll)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test", headers=admin_headers) as client:
        response = await client.post(f"/api/v1/demands/{demand.id}/reconcile")
    assert response.status_code == 200, response.text
    assert response.json()["dispatch_error"] == INTERRUPTED_ERROR


async def test_the_freed_agent_takes_its_next_task(recovery_db, test_suite_agent, monkeypatch):
    db, demand, queued = recovery_db
    await _ready(db, demand)
    queued.origin_type, queued.working_path, queued.notice_sent = "task", "/tmp", True
    queued.scheduled_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    await db.commit()
    queued_id = queued.id
    started = []

    async def start(run_id, agent, prompt, project_path):
        started.append(prompt)
        return {"run_id": run_id, "status": "running"}
    monkeypatch.setattr(routes, "dispatch_agent_run", start)
    await _pass(db, demand, monkeypatch, _stale(demand.agent_run_id))
    await routes.run_scheduled_dispatch_pass(db)
    assert len(started) == 1
    assert (await db.get(AgentDemand, queued_id)).dispatch_status == "dispatched"
