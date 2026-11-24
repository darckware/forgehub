"""Registry of real monitored WhatsApp groups; private to the owner and Maia."""
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes.personal import personal_actor
from app.api.schemas.personal_contacts import GroupCaptureCreate, SuggestionOut, WhatsAppGroupOut, WhatsAppGroupRegister
from app.core import personal_captures as capture
from app.core.config import settings
from app.core.dispatch_signal import wake_scheduled_dispatch
from app.core.instructor_group import (
    AUTHOR_HOURLY_LIMIT, CI_UE, GROUP_CHANNEL, HOURLY_LIMIT, OPEN_MINUTES, STI, add_turn, capture_body,
    ci_ue_capture_body, clean_author, conversation_key, conversation_phone, served_group, sti_capture_body,
)
from app.db.base import get_db
from app.db.models.agent import Agent
from app.db.models.demand import AgentDemand
from app.db.models.personal import InstructorConversation, PersonalCaptureSuggestion, PersonalContact, PersonalWhatsAppGroup
from app.mcp import personal_group_sources as sources

router = APIRouter(prefix='/api/v1/personal', tags=['personal'])


class InstructorRequestIn(BaseModel):
    group_id: str = Field(min_length=1, max_length=100)
    author: str = Field(min_length=1, max_length=120)
    text: str = Field(min_length=1, max_length=4000)
    answering: str | None = Field(default=None, max_length=2000)
    author_phone: str | None = Field(default=None, max_length=20)
    # Explicit call or reply-to-Maia. Legacy groups also allow a short open follow-up window.
    called: bool | None = None
    # WhatsApp's id of this message, so her answer quotes it.
    message_id: str | None = Field(default=None, max_length=100)


@router.get('/groups', response_model=list[WhatsAppGroupOut])
async def list_groups(actor: str = Depends(personal_actor), db: AsyncSession = Depends(get_db)):
    monitored = capture.source_call(sources.monitored_ids)
    groups = list((await db.execute(select(PersonalWhatsAppGroup).where(PersonalWhatsAppGroup.whatsapp_id.in_(monitored)).order_by(PersonalWhatsAppGroup.name))).scalars())
    counts = (await db.execute(select(PersonalCaptureSuggestion.group_id, PersonalCaptureSuggestion.status, func.count()).where(PersonalCaptureSuggestion.group_id.in_([g.id for g in groups])).group_by(PersonalCaptureSuggestion.group_id, PersonalCaptureSuggestion.status))).all() if groups else []
    totals = {(group_id, state): count for group_id, state, count in counts}
    return [WhatsAppGroupOut.model_validate(g).model_copy(update={'pending_suggestions': totals.get((g.id, 'pending'), 0), 'accepted_suggestions': totals.get((g.id, 'accepted'), 0)}) for g in groups]


@router.post('/groups', response_model=WhatsAppGroupOut, status_code=status.HTTP_201_CREATED)
async def register_group(payload: WhatsAppGroupRegister, actor: str = Depends(personal_actor), db: AsyncSession = Depends(get_db)):
    group = await capture.ensure_group(db, payload.whatsapp_id, actor)
    await db.commit()
    await db.refresh(group)
    return WhatsAppGroupOut.model_validate(group)


@router.post('/groups:sync', response_model=list[WhatsAppGroupOut])
async def sync_groups(actor: str = Depends(personal_actor), db: AsyncSession = Depends(get_db)):
    for whatsapp_id in sorted(capture.source_call(sources.monitored_ids)):
        await capture.ensure_group(db, whatsapp_id, actor)
    await db.commit()
    return await list_groups(actor=actor, db=db)


@router.post('/groups/captures', response_model=SuggestionOut, status_code=status.HTTP_201_CREATED)
async def capture_from_group(payload: GroupCaptureCreate, actor: str = Depends(personal_actor), db: AsyncSession = Depends(get_db)):
    return await capture.capture_group(db, payload, actor)


@router.post('/groups/instructor-requests', status_code=status.HTTP_201_CREATED)
async def capture_instructor_request(payload: InstructorRequestIn, actor: str = Depends(personal_actor),
                                     db: AsyncSession = Depends(get_db)):
    """A message of a served group that called the Maia becomes a scoped task, never a free chat."""
    if not settings.MAIA_INSTRUCTOR_GROUP_ID and not settings.MAIA_STI_GROUP_ID and not settings.MAIA_CI_UE_GROUP_ID:
        raise HTTPException(503, 'Instructor group is not configured')
    kind = served_group(payload.group_id)
    if kind is None:
        raise HTTPException(403, 'This group is not served')
    group = payload.group_id
    called = payload.called if payload.called is not None else True
    # CI UE has no unmentioned follow-up window: every run must come from the plugin's explicit
    # call-by-name or reply-to-Maia signal. Existing groups keep their legacy default behavior.
    if kind == CI_UE and payload.called is not True:
        return {'ignored': 'not_called'}
    now = datetime.now(timezone.utc)
    phone = conversation_phone(group, payload.author_phone)
    if phone and called:
        # Two first messages at once must not fail on the unique phone.
        await db.execute(pg_insert(InstructorConversation).values(id=uuid.uuid4(), phone=phone, turns=[])
                         .on_conflict_do_nothing(index_elements=['phone']))
    conversation = None
    if phone:
        conversation = await db.scalar(select(InstructorConversation).where(InstructorConversation.phone == phone).with_for_update())
    if conversation is not None and conversation.closed_until and conversation.closed_until > now:
        await db.commit()
        return {'ignored': 'closed'}
    open_now = bool(conversation and conversation.last_reply_at
                    and conversation.last_reply_at > now - timedelta(minutes=OPEN_MINUTES))
    if not called and not open_now:
        return {'ignored': 'not_called'}
    if conversation is not None and not open_now:
        conversation.turns = []  # An old conversation never mixes into a new request.
    since = now - timedelta(hours=1)
    recent_query = select(func.count()).select_from(AgentDemand).where(
        AgentDemand.channel == GROUP_CHANNEL, AgentDemand.requires_approval.is_(False), AgentDemand.created_at >= since)
    if kind == CI_UE:
        recent_query = recent_query.where(AgentDemand.channel_ref == group)
    recent = await db.scalar(recent_query)
    label = {STI: 'STI ADM', CI_UE: 'CI UE'}.get(kind, 'CI Instrutor')
    subject = f'Grupo {label}: pedido de {clean_author(payload.author)}'[:255]
    sender = AgentDemand.context_area.like(f'instructor:{conversation.id}:%') if conversation is not None else AgentDemand.subject == subject
    own = await db.scalar(select(func.count()).select_from(AgentDemand).where(
        AgentDemand.channel == GROUP_CHANNEL, sender, AgentDemand.created_at >= since))
    if recent >= HOURLY_LIMIT or own >= AUTHOR_HOURLY_LIMIT:
        raise HTTPException(429, 'Too many requests from the group in the last hour')
    maia = await db.scalar(select(Agent).where(Agent.profile_slug == 'maia'))
    if maia is None or not settings.MOODLE_APPROVAL_WORKING_PATH:
        raise HTTPException(503, 'Maia is not available')
    demand = AgentDemand(from_agent='maia', from_agent_id=maia.id, target_agent_id=maia.id,
                         subject=subject, body='Captura do grupo.', context_area=conversation_key(conversation.id if conversation is not None else None, called),
                         origin_type='task', status='new', fixed_agent=True, channel=GROUP_CHANNEL, channel_ref=group, channel_message_id=payload.message_id,
                         requires_response=False, working_path=settings.MOODLE_APPROVAL_WORKING_PATH,
                         scheduled_at=datetime.now(timezone.utc))
    db.add(demand)
    await db.flush()
    await db.refresh(demand)
    history = conversation.turns if conversation is not None else []
    if kind == STI:
        demand.body = sti_capture_body(demand.number, payload.author, payload.text, payload.answering, history)
    elif kind == CI_UE:
        demand.body = ci_ue_capture_body(demand.number, payload.author, payload.text, payload.answering, history)
    else:
        author_phone = payload.author_phone
        contact = await db.scalar(select(PersonalContact).where(PersonalContact.phone == author_phone)) if author_phone else None
        unit = (contact.other_data or {}).get('casa_inovacao') if contact else None
        demand.body = capture_body(demand.number, payload.author, payload.text, payload.answering,
                                   unit if isinstance(unit, str) else None, history)
    if conversation is not None:
        role = {STI: 'Participante', CI_UE: 'Participante'}.get(kind, 'Instrutor')
        conversation.turns = add_turn(conversation.turns, role, payload.text)
        # The person answered: an earlier turn of this conversation that ended
        # "aguardando resposta" is no longer waiting (ECO-054 5b, 2026-11-16).
        await db.execute(update(AgentDemand).where(
            AgentDemand.channel == GROUP_CHANNEL, AgentDemand.id != demand.id,
            AgentDemand.context_area.like(f'instructor:{conversation.id}:%'),
            AgentDemand.dispatch_outcome == 'waiting_reply').values(dispatch_outcome=None))
    await db.commit()
    wake_scheduled_dispatch()
    return {'number': demand.number}

