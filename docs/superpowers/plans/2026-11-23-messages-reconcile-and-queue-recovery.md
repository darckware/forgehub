# Messages Dispatch & Reconciliation Recovery Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Eliminate the three dispatch/reconciliation deadlocks in Messages (`reconcile` re-introducing uncertainty on stale/confirmed-inactive runs, `run_dispatch_completion_pass` looping every 30s on already-uncertain stale runs, and `ensure_workflow_allowed` blocking operator-approved diagnostic/continuation tasks whose failed source is pending re-approval) and resolve the 7 stuck items in production.

**Architecture:** Harden the state transitions in `backend/app/api/routes/demand.py`, `backend/app/core/demand_workflow.py`, and `backend/app/core/demand_management.py` so that: (1) `POST /api/v1/demands/{id}/reconcile` is strictly restricted to uncertain runs (`requires_reconciliation(demand)`) and does not re-trigger `_finalize_dispatch` when the runner still returns `stale`; (2) `run_dispatch_completion_pass` skips `_finalize_dispatch` and audit-event writes when a run is already `requires_reconciliation(demand)` and the runner still reports `stale`; and (3) `ensure_workflow_allowed` does not block a child task that already has its own valid operator approval (`demand.requires_approval and demand.approval_status == "approved"`) merely because its failed ancestor had its approval reset to `"pending"` by `confirm_inactive` (while still enforcing ancestor Moodle and blocking-question gates via `_ensure_context_authorizations`).

**Tech Stack:** Python 3.13, FastAPI, SQLAlchemy 2.0 (async), PostgreSQL (`company` schema), pytest (`httpx.AsyncClient`).

**Spec:**
- `docs/architecture/MESSAGES_GUIA.md` (§4, §5, §8, §11, §13)
- `docs/business_rules/08-messages.md` (MSG-004, MSG-014, MSG-031, MSG-037, MSG-043, MSG-044, MSG-060, MSG-061, MSG-062)
- `docs/architecture/MESSAGES.md`

## Global Constraints

- Work in an isolated git worktree under `/root/project/forgehub/.claude/worktrees/`; never edit the `/root/project/forgehub` root checkout directly.
- Never touch the production database (`forgehub_postgres` :5433, db `forgehub`) from tests; all tests run with `ENVIRONMENT=test` against `forgehub_test@127.0.0.1:5439/forgehub_test` using `/root/project/forgehub/test-env/.env.test`.
- Every archive operation in production or code must record actor, source, and reason via `archive_with_reason` (MSG-060).
- Preserve exact `agent_run_id` and `dispatch_attempts` on all historical and failed attempts (MSG-004, MSG-009, MSG-037).
- No merge, push, or deploy without Marcelo's explicit approval of the exact content.

---

## File Map

- **Modify:** `backend/app/api/routes/demand.py`
  - `list_for_agent` docstring (L644–649): remove retired `pending` from `dispatch_status` description (closes MSG-014 GAP).
  - `reconcile_message` (L1376–1404): require `requires_reconciliation(demand)` (refuse known failures such as `INACTIVE_CONFIRMED_ERROR` with 409) and do not mutate `dispatch_status` to `"running"` or re-run `_finalize_dispatch` when `run.get("status") == "stale"`.
  - `run_dispatch_completion_pass` (L2750–2784): when `reconciling` is True and `run.get("status") == "stale"`, do not write duplicate `demand_reconciled` + `demand_attempt_failed` audit events every 30s.
- **Modify:** `backend/app/core/demand_management.py`
  - `work_item` (L274–276): allow `"reconcile"` action only when `uncertain(demand)` is True (`if not uncertain(demand): reason = "no_uncertain_outcome"`), matching `record_investigation` and `confirm_inactive`.
- **Modify:** `backend/app/core/demand_workflow.py`
  - `ensure_workflow_allowed` (L114–141): when a task itself has valid operator approval (`demand.requires_approval and demand.approval_status == "approved" and demand.approved_content_hash == approval_fingerprint(demand)`), do not fail with `"The original task authorization is no longer valid"` when a failed ancestor has `approval_status != "approved"` (e.g. after `confirm_inactive`), while continuing to enforce `_ensure_context_authorizations(db, source)` (Moodle approval and blocking questions) on every ancestor.
- **Modify:** `backend/app/tests/test_demand_consolidation.py`
  - Add regression tests for `run_dispatch_completion_pass` idempotency on `stale` uncertain runs and `reconcile_message` refusal after `confirm_inactive`.
- **Modify:** `backend/app/tests/test_demand_failure_check.py`
  - Add regression test verifying that an operator-approved failure check (`#42432` scenario) is dispatch-admissible after its failed source (`#42407` scenario) has been marked `confirm_inactive` (`requires_approval=True, approval_status="pending"`).
- **Modify:** `docs/business_rules/08-messages.md` & `docs/architecture/MESSAGES_GUIA.md`
  - Update MSG-014 from `GAP` to `IMPLEMENTADA` and document the `stale` reconciliation guard in MSG-037 / §5.

---

### Task 1: Stop 30s Audit Flooding on `stale` Uncertain Runs & Guard `reconcile_message` After `confirm_inactive`

**Files:**
- Modify: `backend/app/api/routes/demand.py:644-649, 1376-1404, 2750-2785`
- Modify: `backend/app/core/demand_management.py:274-276`
- Test: `backend/app/tests/test_demand_consolidation.py`

**Interfaces:**
- Consumes: `requires_reconciliation(demand: AgentDemand) -> bool` from `app.core.demand_workflow`
- Produces:
  - `reconcile_message` returns HTTP 409 `"Only an execution with an uncertain outcome can be reconciled"` if `not requires_reconciliation(demand)`, and leaves `demand` untouched (no re-fail, no state flip to `"running"`) when `run.get("status") == "stale"`.
  - `run_dispatch_completion_pass` skips `_finalize_dispatch` and audit writes when `reconciling and run.get("status") == "stale"`.
  - `work_item` blocks `"reconcile"` with `"no_uncertain_outcome"` when `not uncertain(demand)`.

- [ ] **Step 1: Write the failing regression tests in `backend/app/tests/test_demand_consolidation.py`**

```python
async def test_completion_pass_does_not_flood_audit_events_when_uncertain_run_ stays_stale(recovery_db, monkeypatch):
    from app.api.routes import demand as routes

    db, failed, _ = recovery_db
    run_id = failed.agent_run_id

    async def poll(requested):
        assert requested == run_id
        return {"run_id": run_id, "status": "stale", "output": "", "error": "Process no longer alive"}

    monkeypatch.setattr(routes, "poll_agent_run", poll)
    before = len((await db.scalars(select(AuditEvent).where(AuditEvent.entity_id == failed.id))).all())
    await routes.run_dispatch_completion_pass(db)
    await routes.run_dispatch_completion_pass(db)
    after = len((await db.scalars(select(AuditEvent).where(AuditEvent.entity_id == failed.id))).all())
    await db.refresh(failed)
    assert failed.dispatch_status == "failed"
    assert "uncertain" in (failed.dispatch_error or "").lower()
    assert after == before


async def test_reconcile_endpoint_refuses_known_failure_after_confirm_inactive(recovery_db, monkeypatch):
    from types import SimpleNamespace
    from app.api.routes import demand as routes
    from app.api.schemas.demand import DemandDecisionIn
    from app.core.demand_workflow import INACTIVE_CONFIRMED_ERROR, decide_demand, requires_reconciliation

    db, failed, _ = recovery_db
    run_id = failed.agent_run_id
    await decide_demand(
        db,
        failed,
        DemandDecisionIn(
            action="confirm_inactive",
            confirmation=run_id,
            reason="Process verified dead on host",
            evidence_ref="file:/tmp/run.json",
        ),
        actor="operator",
    )
    assert not requires_reconciliation(failed)
    assert failed.dispatch_error == INACTIVE_CONFIRMED_ERROR

    async def poll(_):
        return {"run_id": run_id, "status": "stale", "output": "", "error": "Runner restarted"}

    monkeypatch.setattr(routes, "poll_agent_run", poll)
    with pytest.raises(HTTPException) as exc:
        await routes.reconcile_message(failed.id, db=db, admin=SimpleNamespace(username="operator"))
    assert exc.value.status_code == 409
    await db.refresh(failed)
    assert not requires_reconciliation(failed)
    assert failed.dispatch_error == INACTIVE_CONFIRMED_ERROR
    assert failed.target_agent_id not in await routes._agents_already_running(db)
```

- [ ] **Step 2: Run the new tests to verify they fail**

Run:
```bash
cd /root/project/forgehub/.claude/worktrees/messages-fix/backend && set -a && source /root/project/forgehub/test-env/.env.test && set +a && /root/project/forgehub/backend/.venv/bin/pytest app/tests/test_demand_consolidation.py -k "stays_stale or refuses_known_failure" -v
```
Expected: FAIL (`after == before` fails because 4 audit events are written; `reconcile_message` overwrites `INACTIVE_CONFIRMED_ERROR` back to `RECONCILIATION_REQUIRED_ERROR`).

- [ ] **Step 3: Implement the fixes in `backend/app/api/routes/demand.py` and `backend/app/core/demand_management.py`**

In `backend/app/api/routes/demand.py`:
1. Update `list_for_agent` docstring (L646–648):
```python
    `dispatch_status` is the execution one (dispatched/running/
    completed/failed/waiting_quota, plus the literal "none" for messages that were never
    dispatched -- NULL is a meaningful state here, not a missing filter).
```
2. Update `reconcile_message` (L1376–1404):
```python
@router.post("/{demand_id}/reconcile", response_model=DemandOut)
async def reconcile_message(demand_id: uuid.UUID, db: AsyncSession = Depends(get_db), admin=Depends(get_current_admin)):
    from app.db.models.governance import AuditEvent
    demand = await _get_demand_or_404(db, demand_id)
    if not demand.agent_run_id:
        raise HTTPException(409, "No recorded run to reconcile")
    if not requires_reconciliation(demand):
        raise HTTPException(409, "Only an execution with an uncertain outcome can be reconciled")
    run_id = demand.agent_run_id
    try:
        run = await poll_agent_run(run_id)
    except httpx.HTTPError as exc:
        raise HTTPException(409, "The previous run cannot be verified; preserve its reconciliation pending") from exc
    if run.get("status") not in ("starting", "running", "completed", "failed", "timed_out", "cancelled", "stale"):
        raise HTTPException(409, "Runner returned an unknown state")
    demand = (await db.execute(select(AgentDemand).where(AgentDemand.id == demand_id)
        .with_for_update().execution_options(populate_existing=True))).scalar_one_or_none()
    if demand is None or demand.agent_run_id != run_id:
        raise HTTPException(409, "The execution changed while reconciling; refresh before trying again")
    if not requires_reconciliation(demand):
        raise HTTPException(409, "Only an execution with an uncertain outcome can be reconciled")
    if run.get("status") == "stale":
        db.add(AuditEvent(entity_type="agent_demand", entity_id=demand.id, event_type="demand_reconciled",
                          actor=admin.username, payload={"run_id": demand.agent_run_id, "state": "stale"}))
        await db.commit()
        await db.refresh(demand)
        return demand
    demand.dispatch_status = "running"
    demand.dispatch_error = None
    demand.dispatch_deadline_at = datetime.now(timezone.utc) + timedelta(minutes=DISPATCH_TIMEOUT_MINUTES)
    await db.flush()
    if run.get("status") not in ("starting", "running"):
        await _finalize_dispatch(db, demand.id, run, reconciling=True)
    db.add(AuditEvent(entity_type="agent_demand", entity_id=demand.id, event_type="demand_reconciled", actor=admin.username, payload={"run_id": demand.agent_run_id, "state": run.get("status")}))
    await db.commit()
    await db.refresh(demand)
    return demand
```
3. Update `run_dispatch_completion_pass` (L2758–2776):
```python
            reconciling = requires_reconciliation(demand)
            if reconciling and run.get("status") == "stale":
                # Still stale on the runner: keep uncertainty preserved without
                # flooding AuditEvent every 30s. Only confirm_inactive resolves stale.
                await db.rollback()
                continue
            if reconciling:
                record_transition(db, demand, "reconciled", extra={"runner_state": run.get("status")})
```

In `backend/app/core/demand_management.py` (L274–276):
```python
        elif action == "reconcile":
            if not uncertain(demand):
                reason = "no_uncertain_outcome"
```

- [ ] **Step 4: Run tests to verify they pass**

Run:
```bash
cd /root/project/forgehub/.claude/worktrees/messages-fix/backend && set -a && source /root/project/forgehub/test-env/.env.test && set +a && /root/project/forgehub/backend/.venv/bin/pytest app/tests/test_demand_consolidation.py app/tests/test_demand_management.py -q
```
Expected: All tests in `test_demand_consolidation.py` and `test_demand_management.py` PASS.

---

### Task 2: Unblock Operator-Approved Diagnostic Checks When the Failed Source Had Its Approval Reset

**Files:**
- Modify: `backend/app/core/demand_workflow.py:114-141`
- Test: `backend/app/tests/test_demand_failure_check.py`

**Interfaces:**
- Consumes: `assert_execution_allowed(demand: AgentDemand)` and `_ensure_context_authorizations(db, demand)` in `app.core.demand_workflow`.
- Produces: `ensure_workflow_allowed(db, demand)` allows a task whose own approval is valid (`demand.requires_approval and demand.approval_status == "approved" and demand.approved_content_hash == approval_fingerprint(demand)`) to run even if its failed source (`failure_check_source_id`) currently has `approval_status == "pending"` (e.g. after `confirm_inactive` or before source retry), while still requiring `source` approval when `not demand.requires_approval` and still enforcing `_ensure_context_authorizations(db, source)` (blocking questions and Moodle approvals) in all cases.

- [ ] **Step 1: Write the failing test in `backend/app/tests/test_demand_failure_check.py`**

```python
async def test_approved_check_can_run_after_source_confirmed_inactive(world):
    from app.api.schemas.demand import DemandDecisionIn
    from app.core.demand_failure_check import ensure_failure_check
    from app.core.demand_workflow import decide_demand, ensure_workflow_allowed

    async with AsyncSessionLocal() as db:
        source = await db.get(AgentDemand, world)
        source.dispatch_error = "Dispatch outcome is uncertain; reconcile the known run before retrying."
        await db.flush()
        await decide_demand(
            db,
            source,
            DemandDecisionIn(
                action="confirm_inactive",
                confirmation=source.agent_run_id,
                reason="Verified dead process on host",
                evidence_ref="file:/tmp/run.json",
            ),
            actor="operator",
        )
        assert source.requires_approval is True and source.approval_status == "pending"
        check = await ensure_failure_check(db, world)
        assert check is not None
        assert check.requires_approval is True and check.approval_status == "pending"
        # Before operator approves the check itself, it is blocked:
        with pytest.raises( Exception ):
            await ensure_workflow_allowed(db, check)
        # Once operator explicitly approves the check, it is allowed to run and diagnose the failed source:
        await decide_demand(db, check, DemandDecisionIn(action="approve", reason="Run check"), actor="operator")
        await ensure_workflow_allowed(db, check)
        await db.rollback()
```

- [ ] **Step 2: Run the test to verify it fails**

Run:
```bash
cd /root/project/forgehub/.claude/worktrees/messages-fix/backend && set -a && source /root/project/forgehub/test-env/.env.test && set +a && /root/project/forgehub/backend/.venv/bin/pytest app/tests/test_demand_failure_check.py -k "test_approved_check_can_run_after_source_confirmed_inactive" -v
```
Expected: FAIL with `WorkflowBlocked: 409: The original task authorization is no longer valid`.

- [ ] **Step 3: Update `ensure_workflow_allowed` in `backend/app/core/demand_workflow.py`**

In `backend/app/core/demand_workflow.py` (L114–141):
```python
async def ensure_workflow_allowed(db, demand):
    assert_execution_allowed(demand)
    await _ensure_context_authorizations(db, demand)
    self_approved = bool(
        demand.requires_approval
        and demand.approval_status == "approved"
        and demand.approved_content_hash == approval_fingerprint(demand)
    )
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
```

- [ ] **Step 4: Run `test_demand_failure_check.py` to verify all tests pass**

Run:
```bash
cd /root/project/forgehub/.claude/worktrees/messages-fix/backend && set -a && source /root/project/forgehub/test-env/.env.test && set +a && /root/project/forgehub/backend/.venv/bin/pytest app/tests/test_demand_failure_check.py -q
```
Expected: All tests in `test_demand_failure_check.py` PASS.

---

### Task 3: Update Documentation & Business Rules Catalog

**Files:**
- Modify: `docs/business_rules/08-messages.md:63, 106`
- Modify: `docs/architecture/MESSAGES_GUIA.md:115-118`

- [ ] **Step 1: Update `docs/business_rules/08-messages.md` and `docs/architecture/MESSAGES_GUIA.md`**

1. In `docs/business_rules/08-messages.md`:
   - Update `MSG-037`: note that `POST /demands/{id}/reconcile` only applies while `requires_reconciliation(demand)` is true, and a runner state of `stale` keeps uncertainty unchanged without looping or overwriting an operator's `confirm_inactive`.
   - Update `MSG-014` from `GAP` to `IMPLEMENTADA`.
2. In `docs/architecture/MESSAGES_GUIA.md` (§5, "Resultado incerto"):
   - Clarify that **Reconciliar** only applies to uncertain runs and that once a run is `stale` (runner restarted and process no longer exists), only **Confirmar inativa** releases the agent's slot, and a subsequent reconcile is refused so it can never re-lock the agent.

- [ ] **Step 2: Run full Messages test suite, Ruff, and `git diff --check`**

Run:
```bash
cd /root/project/forgehub/.claude/worktrees/messages-fix/backend && set -a && source /root/project/forgehub/test-env/.env.test && set +a && /root/project/forgehub/backend/.venv/bin/ruff check app/api/routes/demand.py app/core/demand_workflow.py app/core/demand_management.py app/tests/test_demand_consolidation.py app/tests/test_demand_failure_check.py && /root/project/forgehub/backend/.venv/bin/pytest app/tests/test_demand_consolidation.py app/tests/test_demand_management.py app/tests/test_demand_failure_check.py app/tests/test_dispatch_contingency.py -q && git diff --check
```
Expected: Ruff passes, all tests pass, `git diff --check` clean.

- [ ] **Step 3: Commit in worktree**

```bash
cd /root/project/forgehub/.claude/worktrees/messages-fix
git add backend/app/api/routes/demand.py backend/app/core/demand_workflow.py backend/app/core/demand_management.py backend/app/tests/test_demand_consolidation.py backend/app/tests/test_demand_failure_check.py docs/business_rules/08-messages.md docs/architecture/MESSAGES_GUIA.md
git commit -m "Messages: prevent stale reconcile loop and unblock approved failure checks"
```

---

### Task 4: Governed Cleanup of the 7 Stuck Items in Production (After Code Fix & Operator Approval)

Once Tasks 1–3 are reviewed, approved, and deployed, apply the governed decisions to the 7 pending items in `company.agent_demands` so every thread closes with full audit trail (`demand_archive` / `demand_confirm_inactive` / `message_work_resolved` per MSG-060 & MSG-062):

1. **`#42407`** (`[Moodle MCP] Solicitação: função attendance_lists para Casa da Inovação` — `uncertain`):
   - Call `decide_demand(..., action="confirm_inactive", confirmation="ebe84f5e-8c7f-4306-999c-76f5c4b92635", reason="Run stale desde 17/11 sem processo ativo; funcionalidade local_moodle_directory_attendance_lists já implementada e em produção.", evidence_ref="file:/root/.forgehub/agent-runs/ebe84f5e-8c7f-4306-999c-76f5c4b92635.json")` → frees Porthus's slot.
   - Call `apply_continuity(..., action="close_delivered", reason="Função local_moodle_directory_attendance_lists instalada e em operação no Moodle MCP.", evidence_ref="file:/root/project/moodle/mcp-server/src/tools/read.ts")` → records `message_work_resolved` and archives `#42407`.
2. **`#42432`** (`Checagem de #42407` — queued behind `#42407`):
   - Archive via `decide_demand(..., action="archive", reason="Origem #42407 reconciliada e encerrada como entregue em produção.")`.
3. **`#42441`** (`Configurar atendimento da Maia no grupo SEMED CI UE` — failed `timed_out`):
   - Close as delivered via `apply_continuity(..., action="close_delivered", reason="Fluxo de supervisão read-only SEMED CI UE configurado, testado, revisado e publicado em produção.", evidence_ref="git:445551c1")`.
4. **`#42443`** (`Review: Maia SEMED CI UE supervision flow` — queued review for Porthus):
   - Archive via `decide_demand(..., action="archive", reason="Revisão independente realizada e mudança publicada no commit 445551c1.")`.
5. **`#42442`** (`Aprovação: Dartan quer consultar o banco forgehub_postgres/forgehub` — pending self-action in `Entrada`):
   - Reject & archive via `decide_demand(..., action="archive", reason="Consulta de diagnóstico já atendida durante a verificação da tarefa #42441.")`.
6. **`#42339`** (`Update ForgeHub Messages in Auditor - CRITICAL` — overdue incubation from 13/11):
   - Drop with reason via `decide_demand(..., action="drop", reason="Incubação de 13/11 superada: integração do MCP Messages e regras do Auditor já atualizadas.")`.
7. **`#42164`** (`Correção autorizada — checagem #42151: investigar reset/provedor e entrega Telegram` — overdue incubation from 06/11):
   - Drop with reason via `decide_demand(..., action="drop", reason="Incubação de 06/11 superada pelos fluxos governados de quota_wait e demand_failure_check.")`.
