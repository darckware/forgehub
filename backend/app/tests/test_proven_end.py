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


@pytest.mark.parametrize("note,approver,held", [
    ("apagar a tabela clientes e os backups em produção", "agent:porthus", True),  # destructive, only in the note
    ("publicar o guia revisado", "marcelo", True),  # harmless, but it was his authorization
    ("publicar o guia revisado", "agent:porthus", False)])
async def test_the_batch_never_renews_what_marcelo_authorized(recovery_db, monkeypatch, note, approver, held):
    from app.core.batch_resolution import _apply
    from app.core.demand_workflow import record_transition
    db, demand, _ = recovery_db
    await _ready(db, demand, requires_approval=True, approval_status="approved",
                 dispatch_outcome="authorized", outcome_note=note)
    demand.approved_content_hash = approval_fingerprint(demand)
    record_transition(db, demand, "approve", actor=approver)
    await db.commit()
    await _pass(db, demand, monkeypatch, _stale(demand.agent_run_id))
    assert demand.outcome_note == note
    status, detail = await _apply(db, demand, "APROVAR", "falta algo", actor="agent:porthus",
                                  task_number=1, allow_critical=False)
    await db.commit()
    await db.refresh(demand)
    assert (status, demand.approval_status) == (("owner", "pending") if held else ("applied", "approved")), detail
    if not held:
        prompt = build_thread_prompt(demand, None)
        assert note in prompt and "não repita nada já feito" in prompt


async def test_the_operator_hears_that_an_uncertain_run_was_freed(recovery_db, monkeypatch):
    from app.db.models.notification import Notification
    db, demand, _ = recovery_db
    await _ready(db, demand, dispatch_status="running", dispatch_error=None)
    uncertain = _stale(demand.agent_run_id)
    uncertain.pop("ended_proof")
    await _pass(db, demand, monkeypatch, uncertain)
    assert requires_reconciliation(demand)
    await _pass(db, demand, monkeypatch, _stale(demand.agent_run_id))
    titles = (await db.scalars(select(Notification.title).where(Notification.event_key.contains(str(demand.id))))).all()
    kinds = [t.split(":")[0] for t in titles]
    assert kinds.count("Dispatch outcome uncertain") == kinds.count("Run interrupted") == 1


async def test_a_project_task_sent_again_is_warned_too(recovery_db):
    from app.core.proven_end import previous_run_interrupted
    db, demand, other = recovery_db
    task_id = uuid.uuid4()
    await _ready(db, demand, origin_type="task", origin_id=task_id, dispatched_at=datetime.now(timezone.utc),
                 dispatch_result=INTERRUPTED_NOTE)
    other.origin_type, other.origin_id = "task", task_id
    await db.commit()
    assert await previous_run_interrupted(db, other) is True
    assert "não repita nada já feito" in build_thread_prompt(other, None, interrupted=True)
