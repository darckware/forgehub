"""Read-only, bounded-query Messages labels; no execution or approval authority."""
from datetime import datetime, timedelta, timezone
from pathlib import PurePosixPath

from sqlalchemy import and_, or_, select

from app.core.config import settings
from app.core.demand_workflow import approval_fingerprint, requires_reconciliation
from app.core.message_triage_context import source_stamp
from app.core.message_triage_revision import context_revision_sql
from app.db.models.agent import Agent
from app.db.models.demand import AgentDemand
from app.db.models.governance import AuditEvent
from app.db.models.message_triage import MessageTriageResult
from app.db.models.mission_cycle import AgentAvailability
from app.db.models.moodle_approval import MoodleApproval
from app.db.models.operations import AgentQuestion
from app.db.models.task import ProjectTask, TaskDependency, TaskExecution

MESSAGE_LABELS = (
    'analysis_pending', 'authorization_pending', 'agent_review', 'decision_pending', 'awaiting_executor',
    'quota_unavailable', 'executor_busy', 'executor_unavailable', 'executor_unassigned',
    'awaiting_information', 'awaiting_dependency', 'awaiting_service', 'scheduled', 'ready',
    'running', 'awaiting_verification', 'uncertain_execution', 'needs_correction',
    'delivery_verified', 'completed', 'possible_duplicate', 'possible_obsolete', 'obsolete',
    'informational_feedback', 'missing_context', 'archived', 'authorization_refused',
)


def _active(row):
    return row.dispatch_status in {'dispatched', 'running'} or (
        row.dispatch_status is None and row.agent_run_id is not None)


def _metadata(labels, summary, *, wait=None, until=None, decision=None, destination=None, question_id=None):
    return dict(message_labels=list(dict.fromkeys(labels))[:3], execution_wait_reason=wait,
        execution_wait_until=until, classification_summary=summary,
        operator_destination=destination, operator_decision=decision, operator_question_id=question_id)


async def classify_messages(db, demands):
    """Return ID→metadata using bounded batch queries, independently of list size.

    Cached model advice is accepted only for the current source and linked SQL
    revisions. It cannot assert delivery, authorization or completion.
    """
    if not demands:
        return {}
    now = datetime.now(timezone.utc)
    ids = [row.id for row in demands]
    # MSG-078: an authorization another agent is still verifying is not yet Marcelo's.
    from app.core.authorization_review import in_review_sql
    in_review = set((await db.scalars(select(AgentDemand.id).where(AgentDemand.id.in_(ids), in_review_sql())))
                    .all()) if ids and settings.MESSAGE_AUTH_REVIEW_ENABLED else set()
    target_ids = {row.target_agent_id for row in demands if row.target_agent_id}
    questions = {}
    for question in (await db.scalars(select(AgentQuestion).where(
        AgentQuestion.origin_demand_id.in_(ids), AgentQuestion.status == 'pending',
        AgentQuestion.blocking.is_(True)).order_by(AgentQuestion.created_at, AgentQuestion.id))).all():
        questions.setdefault(question.origin_demand_id, question.id)
    moodle = {row.message_id: row for row in (await db.scalars(select(MoodleApproval)
        .where(MoodleApproval.message_id.in_(ids)).execution_options(populate_existing=True))).all()}
    unknown_quota_exists = select(AgentDemand.id).where(
        AgentDemand.target_agent_id == Agent.id, AgentDemand.dispatch_status == 'waiting_quota',
        AgentDemand.quota_reset_at.is_(None), AgentDemand.status != 'archived').exists()
    agent_rows = (await db.execute(select(Agent, unknown_quota_exists).where(Agent.id.in_(target_ids))
        .execution_options(populate_existing=True))).all()
    agents = {agent.id: agent for agent, _ in agent_rows}
    unknown_quota = {agent.id for agent, waiting in agent_rows if waiting}
    availability = {row.agent_id: row for row in (await db.scalars(select(AgentAvailability).where(
        AgentAvailability.agent_id.in_(target_ids), AgentAvailability.unavailable_until > now)
        .execution_options(populate_existing=True))).all()}
    # Same occupancy as the dispatcher (demand._in_flight_dispatch_filter): an
    # uncertain run keeps its agent's slot. Leaving it out made a task queued
    # behind one read "Aguarda análise" for a day (#42418 behind #42407,
    # 2026-11-19) while the queue skipped it on every pass.
    uncertain_run = and_(AgentDemand.dispatch_status == 'failed', AgentDemand.agent_run_id.isnot(None), or_(
        AgentDemand.dispatch_error.is_(None), AgentDemand.dispatch_error == '',
        AgentDemand.dispatch_error.ilike('%uncertain%')))
    busy, held_by_uncertain = set(), {}
    for agent_id, number, uncertain in (await db.execute(select(
            AgentDemand.target_agent_id, AgentDemand.number, uncertain_run).where(
        AgentDemand.target_agent_id.in_(target_ids), or_(AgentDemand.dispatch_status.in_(('dispatched', 'running')),
            and_(AgentDemand.dispatch_status.is_(None), AgentDemand.agent_run_id.isnot(None)), uncertain_run))
        .order_by(AgentDemand.number))).all():
        busy.add(agent_id)
        if uncertain:
            held_by_uncertain.setdefault(agent_id, number)
    deliveries = {}
    for event in (await db.scalars(select(AuditEvent).where(AuditEvent.entity_id.in_(ids),
        AuditEvent.entity_type == 'agent_demand',
        AuditEvent.event_type.in_(('message_delivery_verified', 'message_work_resolved')))
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc()))).all():
        deliveries.setdefault(event.entity_id, []).append(event.payload or {})
    analyses = {row.message_id: row for row in (await db.scalars(select(MessageTriageResult)
        .join(AgentDemand, AgentDemand.id == MessageTriageResult.message_id)
        .where(MessageTriageResult.message_id.in_(ids),
            MessageTriageResult.source_updated_at == AgentDemand.updated_at,
            MessageTriageResult.context_versions['revision'] == context_revision_sql())
        .execution_options(populate_existing=True))).all()}
    checking = set((await db.scalars(select(AgentDemand.failure_check_source_id).where(
        AgentDemand.failure_check_source_id.in_(ids), AgentDemand.status != 'archived',
        or_(AgentDemand.dispatch_status.is_(None),
            AgentDemand.dispatch_status.notin_(('completed', 'failed')))))).all())
    if any(row.dispatch_outcome == 'partial' and row.done_by_id for row in demands):
        from app.core.partial_continuation import waiting_continuation_sql
        checking |= set((await db.scalars(select(AgentDemand.id)
            .where(AgentDemand.id.in_(ids), waiting_continuation_sql()))).all())
    execution_ids = {row.task_execution_id for row in demands if row.task_execution_id}
    executions = {row.id: row for row in (await db.scalars(select(TaskExecution)
        .where(TaskExecution.id.in_(execution_ids)).execution_options(populate_existing=True))).all()}
    task_ids = {row.origin_id for row in demands if row.origin_type == 'task' and row.origin_id}
    task_ids.update(row.task_id for row in executions.values())
    blocked_tasks = set((await db.scalars(select(TaskDependency.task_id)
        .outerjoin(ProjectTask, ProjectTask.id == TaskDependency.depends_on_task_id)
        .where(TaskDependency.task_id.in_(task_ids), or_(ProjectTask.status.is_(None),
            ProjectTask.status.notin_(('done', 'deployed')))))).all())

    result = {}
    for row in demands:
        fingerprint = approval_fingerprint(row)
        proof = next((event for event in deliveries.get(row.id, [])
                      if event.get('content_hash') == fingerprint), None)
        analysis = analyses.get(row.id)
        if analysis and analysis.source_fingerprint != source_stamp(row):
            analysis = None
        approval = moodle.get(row.id)
        destination = 'moodle_approvals' if approval else (
            'incubations' if row.origin_type == 'incubation' else 'agent_tasks')
        moodle_expired_unclaimed = bool(
            approval and approval.state in {'pending', 'approved'}
            and approval.claimed_at is None and approval.expires_at <= now
        )
        moodle_claimed_unfinished = bool(approval and approval.state == 'claimed')
        if approval:
            # Only a live pending Moodle proposal appears in Pessoal -> Tarefas
            # dos agentes -> Aprovações (MSG-064 / MSG-066). Expired or already
            # authorized proposals must never point to an empty Approvals queue.
            pending_authorization = (approval.state == 'pending' and approval.expires_at > now)
        else:
            pending_authorization = row.requires_approval and row.approval_status != 'rejected' and (
                row.approval_status != 'approved' or row.approved_content_hash != fingerprint)
        own_tasks = {row.origin_id}
        execution = executions.get(row.task_execution_id)
        if execution:
            own_tasks.add(execution.task_id)

        if _active(row):
            info = _metadata(['running'], 'Execução ativa ou reservada no executor registrado.')
        elif requires_reconciliation(row) or moodle_claimed_unfinished:
            info = _metadata(['uncertain_execution'], 'Confirme o resultado da tentativa antes de qualquer repetição.')
        elif proof:
            info = _metadata(['delivery_verified'], 'Entrega verificada para o conteúdo atual; não executar novamente.')
        elif (row.status == 'archived' and not row.consolidated_into_id and not row.is_notice
              and row.requires_approval and row.approval_status == 'rejected'):
            info = _metadata(['authorization_refused', 'archived'], 'Autorização recusada; o pedido foi encerrado e nada foi executado.'
                             if row.dispatch_status is None else 'Autorização recusada; registro preservado no histórico.')
        elif row.status == 'archived' or row.consolidated_into_id:
            info = _metadata(['obsolete'] if row.consolidated_into_id else ['archived'],
                'Registro preservado no histórico.' if not row.consolidated_into_id else 'Acompanhe a mensagem consolidada.')
        elif row.dispatch_status == 'waiting_quota':
            from app.core.agent_failover import can_wait_for_reset
            protected = not can_wait_for_reset(row)
            summary = ('Cota esgotada; verifique os efeitos da tentativa no fluxo da tarefa/aprovação antes de continuar.'
                       if protected else 'Aguardando reset da cota do mesmo executor; a tarefa permanece autorizada.')
            if row.quota_reset_at is None:
                summary += ' O provedor não informou o horário de reset; não haverá tentativa automática.'
            info = _metadata(['awaiting_executor', 'quota_unavailable'], summary,
                             wait='quota', until=row.quota_reset_at)
        # A terminated run (completed or failed) asks for no authorization: e.g.
        # a Moodle approval that expired after the approved run ended must never
        # be labeled 'authorization_pending' (MSG-056 / MSG-064).
        elif pending_authorization and row.id in in_review:
            info = _metadata(['agent_review'], 'Outro agente está verificando esta autorização; só chega a você se precisar.')
        elif pending_authorization and row.dispatch_status not in ('completed', 'failed'):
            info = _metadata(['authorization_pending'], 'O conteúdo atual precisa de autorização.',
                             decision='authorization', destination=destination)
        elif moodle_expired_unclaimed and row.dispatch_status not in ('completed', 'failed'):
            info = _metadata(['needs_correction'],
                             'A aprovação Moodle expirou antes da execução; arquive ou solicite nova proposta.')
        elif row.id in questions:
            info = _metadata(['decision_pending', 'awaiting_information'], 'Há uma pergunta bloqueante para você.',
                             decision='question', destination=destination, question_id=questions[row.id])
        elif (row.reply_to_id and row.from_agent_id == row.target_agent_id
              and row.dispatch_status == 'completed'
              and (row.command_text or '').startswith('failure-feedback:')):
            info = _metadata(['informational_feedback'], 'Retorno informativo vinculado à mensagem original.')
        elif row.requires_approval and row.approval_status == 'rejected':
            info = _metadata(['authorization_refused'], 'Autorização recusada; preserve a decisão até nova revisão.')
        elif execution and execution.status == 'reported':
            info = _metadata(['awaiting_verification'], 'O relato da execução aguarda verificação e revisão.')
        elif row.dispatch_status == 'completed':
            info = _metadata(['completed'], 'A tentativa terminou; consulte o resultado e suas evidências.')
        elif row.origin_type == 'incubation':
            info = _metadata(['awaiting_information'] if row.incubation_state == 'decision_pending' else ['scheduled'],
                'A ideia aguarda a decisão do agente responsável.' if row.incubation_state == 'decision_pending'
                else 'A ideia está na janela de maturação.')
        elif own_tasks & blocked_tasks:
            info = _metadata(['awaiting_dependency'], 'Uma tarefa precedente ainda não foi concluída.')
        elif not row.from_agent_id or not PurePosixPath(row.working_path or '').is_absolute():
            info = _metadata(['missing_context'], 'Defina o responsável e o diretório de execução.')
        elif row.dispatch_status == 'failed' and row.id in checking and row.dispatch_outcome != 'partial':
            # Its check is open: nothing for a person to correct yet (MSG-089).
            info = _metadata(['awaiting_verification'], 'A tentativa falhou e a checagem dela ainda está aberta.')
        elif row.dispatch_status == 'failed':
            info = _metadata(['needs_correction'], 'A tentativa terminou com falha; analise a causa antes de repetir.')
        else:
            executor = agents.get(row.target_agent_id)
            hold = availability.get(row.target_agent_id)
            quota = hold if hold and hold.recorded_by == "forgehub:usage-limit" else None
            # A future operator schedule is not an executor shortage. Existing
            # automatic quota schedules carry prior attempts and reset+margin.
            quota_schedule = quota and row.dispatch_attempts and row.scheduled_at and (
                row.scheduled_at <= quota.unavailable_until + timedelta(minutes=5))
            if row.scheduled_at and row.scheduled_at > now and not quota_schedule:
                info = _metadata(['scheduled'], 'Execução programada para uma data futura.')
            elif analysis and analysis.category in {'service', 'dependency', 'information'}:
                label = {'service': 'awaiting_service', 'dependency': 'awaiting_dependency',
                         'information': 'awaiting_information'}[analysis.category]
                info = _metadata([label], analysis.summary)
            elif row.target_agent_id is None:
                info = _metadata(['awaiting_executor', 'executor_unassigned'], 'A tarefa autorizada aguarda um executor.',
                                 wait='unassigned')
            elif executor is None or not executor.is_active or executor.status != "active" or not executor.runtime_type or (
                    executor.runtime_type == 'hermes' and not executor.profile_slug):
                info = _metadata(['awaiting_executor', 'executor_unavailable'], 'O executor registrado está indisponível.',
                                 wait='unavailable')
            elif row.target_agent_id in unknown_quota:
                info = _metadata(['awaiting_executor', 'quota_unavailable'],
                    'Cota indisponível; o provedor não informou o horário de reset. Aguardar o mesmo executor.',
                    wait='quota')
            elif quota:
                info = _metadata(['awaiting_executor', 'quota_unavailable'], 'A tarefa autorizada aguarda a cota do executor.',
                                 wait='quota', until=quota.unavailable_until)
            elif hold:
                info = _metadata(['awaiting_executor', 'executor_unavailable'],
                    'O executor tem uma indisponibilidade registrada.', wait='unavailable', until=hold.unavailable_until)
            elif row.target_agent_id in busy and row.target_agent_id in held_by_uncertain:
                info = _metadata(['awaiting_executor', 'executor_busy'],
                    f'O executor está preso à execução incerta #{held_by_uncertain[row.target_agent_id]}; '
                    'reconcilie-a em Decisões das tarefas para liberar a fila.', wait='busy')
            elif row.target_agent_id in busy:
                info = _metadata(['awaiting_executor', 'executor_busy'], 'O executor já acompanha outra execução.', wait='busy')
            elif analysis and analysis.category in {'duplicate', 'obsolete'}:
                info = _metadata(['possible_duplicate' if analysis.category == 'duplicate' else 'possible_obsolete'],
                                 analysis.summary)
            elif analysis and analysis.operator_state == 'processing' and analysis.proposed_action == 'queue':
                info = _metadata(['ready'], 'A tarefa passou pela análise; os controles de despacho continuam obrigatórios.')
            elif analysis and analysis.proposed_action == 'queue':
                # Adviser mode (MSG-057): the analysis recommends running it but schedules nothing,
                # so the result is stored as "waiting" + "queue" -- already analysed, not pending.
                info = _metadata(['ready'], 'A análise recomenda executar; quem coloca na fila é você ou o agendamento.')
            else:
                info = _metadata(['analysis_pending'], 'Aguarda análise do conteúdo e das condições atuais.')
        # Same rule as demand_management.human_failure_sql, applied after the
        # label so every failed row the queue lists as "decision" links to it,
        # whichever label won above (authorization, rejected approval,
        # dependency, missing context, ...). That includes delivery_verified:
        # SQL can't compare the content hash, so the queue lists it until
        # triage archives it; the link keeps both screens in agreement.
        if (row.dispatch_status == 'failed' and not info['operator_decision'] and not approval
                and row.id not in checking and row.origin_type != 'incubation'
                and row.status != 'archived' and not row.consolidated_into_id):
            info.update(operator_decision='reconciliation' if requires_reconciliation(row) else 'correction',
                        operator_destination='agent_tasks')
        result[row.id] = info
    return result


async def annotated_demands(db, demands):
    """Serialize additive API metadata without changing ORM or business state."""
    from app.api.schemas.demand import DemandOut
    metadata = await classify_messages(db, demands)
    return [DemandOut.model_validate(row).model_copy(update=metadata[row.id]) for row in demands]
