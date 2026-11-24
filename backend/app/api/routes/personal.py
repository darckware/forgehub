"""Personal domain routes: Marcelo's tasks, agenda, notes (2026-10-07) and demands (2026-10-14).

Access: the admin user (the ForgeHub UI) and the agents in ``settings.PERSONAL_AGENT_SLUGS``
(default ``maia``, his personal assistant, with her own ``agt_`` credential). Every other user or
agent gets 403 -- this is one person's private data, not software-factory work. Deleting is
admin-only: Maia cancels or archives, she never deletes (same rule as her contacts and history).

``POST /reminders:due`` is what Maia's cron calls every minute: it returns the reminder lines that
came due and marks them sent, so each one fires exactly once. ``GET /summary`` feeds her morning
summary.
"""
import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas.personal import (
    AgendaItemOut,
    PersonalDemandCreate,
    PersonalDemandOut,
    PersonalDemandsDelete,
    PersonalDemandTypeCreate,
    PersonalDemandTypeOut,
    PersonalDemandUpdate,
    DaySummaryOut,
    WeatherOut,
    PersonalEventCreate,
    PersonalEventOut,
    PersonalEventUpdate,
    PersonalNoteCreate,
    PersonalNoteOut,
    PersonalNoteUpdate,
    PersonalTaskCreate,
    PersonalTaskGenerateIn,
    PersonalTaskGenerateOut,
    PersonalTaskOut,
    PersonalTaskUpdate,
    PersonalCleanupResultOut,
    PersonalDailySummariesCleanup,
    PersonalDailySummariesDelete,
    PersonalDailySummaryOut,
    PersonalDailySummarySave,
    PersonalLocationOut,
    PersonalLocationSet,
    RemindersDueOut,
)
from app.core.config import settings
from app.core.deps import ActorPrincipal, get_actor_principal
from app.core.weather import WeatherError, format_summary, get_weather, reverse_geocode
from app.core.personal_schedule import (
    DEFAULT_REMINDERS,
    collect_due,
    day_summary,
    next_occurrence,
    now_local,
    task_moment,
)
from app.db.base import get_db
from app.db.models.personal import (
    PersonalDailySummary,
    PersonalDemand,
    PersonalCaptureSuggestion,
    PersonalContact,
    PersonalContactMessage,
    PersonalWhatsAppGroup,
    PersonalDemandType,
    PersonalEvent,
    PersonalLocation,
    PersonalNote,
    PersonalTask,
)

router = APIRouter(prefix="/api/v1/personal", tags=["personal"])

OWNER = "marcelo"


async def personal_actor(
    principal: ActorPrincipal = Depends(get_actor_principal), db: AsyncSession = Depends(get_db)
) -> str:
    """"marcelo" for the admin user, the agent's profile_slug for an allowed agent; else 403."""
    if principal.principal_type == "user":
        if principal.is_admin:
            return OWNER
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Personal data is restricted to its owner")
    from app.db.models.agent import Agent

    agent = await db.get(Agent, principal.principal_id)
    allowed = {s.strip().lower() for s in settings.PERSONAL_AGENT_SLUGS.split(",") if s.strip()}
    slug = (agent.profile_slug or "").strip().lower() if agent else ""
    if slug and slug in allowed:
        return slug
    raise HTTPException(status.HTTP_403_FORBIDDEN, "Personal data is restricted to its owner")


def _owner_only(actor: str) -> None:
    if actor != OWNER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only Marcelo can delete; cancel or archive instead")


async def _get(db: AsyncSession, model, item_id: uuid.UUID):
    row = await db.get(model, item_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{model.__name__} not found")
    return row


# --- tasks -------------------------------------------------------------------------------------

@router.get("/tasks", response_model=list[PersonalTaskOut])
async def list_tasks(
    task_status: str | None = Query(default="pending", alias="status"),
    list_name: str | None = None,
    q: str | None = None,
    actor: str = Depends(personal_actor),
    db: AsyncSession = Depends(get_db),
) -> list[PersonalTask]:
    stmt = select(PersonalTask)
    if task_status:
        stmt = stmt.where(PersonalTask.status == task_status)
    if list_name:
        stmt = stmt.where(PersonalTask.list_name == list_name)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(PersonalTask.title.ilike(like), PersonalTask.notes.ilike(like)))
    stmt = stmt.order_by(PersonalTask.due_at.is_(None), PersonalTask.due_at, PersonalTask.created_at)
    return list((await db.execute(stmt)).scalars())


@router.post("/tasks", response_model=PersonalTaskOut, status_code=status.HTTP_201_CREATED)
async def create_task(payload: PersonalTaskCreate, actor: str = Depends(personal_actor),
                      db: AsyncSession = Depends(get_db)) -> PersonalTask:
    data = payload.model_dump(exclude_none=True)
    if data.get("reminders") is None:
        data["reminders"] = DEFAULT_REMINDERS["task"] if payload.due_at else []
    if payload.due_at is not None and payload.due_has_time is None:
        data["due_has_time"] = bool(payload.due_at.hour or payload.due_at.minute)
    task = PersonalTask(**data, created_by=actor)
    db.add(task)
    await db.commit()
    await db.refresh(task)
    return task


@router.patch("/tasks/{task_id}", response_model=PersonalTaskOut)
async def update_task(task_id: uuid.UUID, payload: PersonalTaskUpdate, actor: str = Depends(personal_actor),
                      db: AsyncSession = Depends(get_db)) -> PersonalTask:
    task = await _get(db, PersonalTask, task_id)
    data = payload.model_dump(exclude_unset=True)
    new_status = data.pop("status", None)
    for key, value in data.items():
        setattr(task, key, value)
    if {"due_at", "due_has_time", "reminders"} & data.keys():
        task.reminders_sent = []
    if new_status == "done":
        _complete(task)
    elif new_status:
        task.status = new_status
        task.completed_at = None
    await db.commit()
    await db.refresh(task)
    return task


def _complete(task: PersonalTask) -> None:
    """Done. A recurring task with a due date rolls to its next occurrence and stays pending."""
    moment = task_moment(task)
    if task.recurrence and moment is not None:
        nxt = next_occurrence(moment, task.recurrence)
        task.due_at = nxt if task.due_has_time else nxt.replace(hour=0, minute=0)
        task.reminders_sent = []
        task.status = "pending"
        task.completed_at = None
    else:
        task.status = "done"
        task.completed_at = datetime.now().astimezone()


@router.post("/tasks/{task_id}:complete", response_model=PersonalTaskOut)
async def complete_task(task_id: uuid.UUID, actor: str = Depends(personal_actor),
                        db: AsyncSession = Depends(get_db)) -> PersonalTask:
    task = await _get(db, PersonalTask, task_id)
    _complete(task)
    await db.commit()
    await db.refresh(task)
    return task


@router.post("/tasks/{task_id}:generate-task", response_model=PersonalTaskGenerateOut, status_code=status.HTTP_201_CREATED)
async def generate_task_from_personal_task(
    task_id: uuid.UUID,
    payload: PersonalTaskGenerateIn,
    actor: str = Depends(personal_actor),
    db: AsyncSession = Depends(get_db),
) -> PersonalTaskGenerateOut:
    """Turn a personal to-do item into an executable agent Task in Messages, with an explicit instruction prompt."""
    _owner_only(actor)
    task = await _get(db, PersonalTask, task_id)
    from app.api.routes.demand import create_demand_and_notify
    from app.api.schemas.demand import DemandSubmitIn
    from app.core.personal_captures import audit
    from app.db.models.agent import Agent

    if payload.agent_id is not None:
        agent = await db.get(Agent, payload.agent_id)
        if agent is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Agent not found")
    else:
        agent = (
            await db.execute(select(Agent).where(func.lower(Agent.profile_slug) == "athos", Agent.is_active.is_(True)))
        ).scalar_one_or_none()
        if agent is None and task.created_by and task.created_by != OWNER:
            agent = (
                await db.execute(
                    select(Agent).where(
                        func.lower(Agent.profile_slug) == task.created_by.lower(),
                        Agent.is_active.is_(True),
                    )
                )
            ).scalar_one_or_none()
        if agent is None:
            agent = (
                await db.execute(select(Agent).where(Agent.is_active.is_(True)).order_by(Agent.created_at).limit(1))
            ).scalar_one_or_none()
        if agent is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "No active agent available to execute this task")

    body_parts = [
        f"Tarefa gerada a partir de Rotina & Atendimento ({task.list_name}):",
        f"Título: {task.title}",
    ]
    if task.notes and task.notes.strip():
        body_parts.extend(["", "Contexto original:", task.notes.strip()])
    body_parts.extend(["", "Instrução:", payload.instruction])

    demand = await create_demand_and_notify(
        db,
        DemandSubmitIn(
            from_agent=OWNER,
            from_agent_id=agent.id,
            target_agent_id=agent.id,
            subject=task.title[:255],
            body="\n".join(body_parts),
            origin_type="task",
        ),
        commit=False,
    )
    await db.flush()
    await db.refresh(demand, ["number"])
    _complete(task)
    audit(
        db,
        "personal_task",
        task.id,
        "generated_agent_task",
        actor,
        {
            "demand_id": str(demand.id),
            "demand_number": demand.number,
            "agent_id": str(agent.id),
            "instruction": payload.instruction[:500],
        },
    )
    await db.commit()
    await db.refresh(task)
    from app.core.dispatch_signal import wake_scheduled_dispatch

    wake_scheduled_dispatch()
    return PersonalTaskGenerateOut(
        task=PersonalTaskOut.model_validate(task),
        demand_id=demand.id,
        demand_number=demand.number,
        agent_id=agent.id,
        agent_name=agent.name,
    )


@router.delete("/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_task(task_id: uuid.UUID, actor: str = Depends(personal_actor),
                      db: AsyncSession = Depends(get_db)) -> None:
    _owner_only(actor)
    await db.delete(await _get(db, PersonalTask, task_id))
    await db.commit()


# --- events (agenda) ---------------------------------------------------------------------------

@router.get("/events", response_model=list[PersonalEventOut])
async def list_events(
    start: datetime | None = None,
    end: datetime | None = None,
    include_cancelled: bool = False,
    actor: str = Depends(personal_actor),
    db: AsyncSession = Depends(get_db),
) -> list[PersonalEvent]:
    stmt = select(PersonalEvent)
    if not include_cancelled:
        stmt = stmt.where(PersonalEvent.status == "scheduled")
    if start:
        stmt = stmt.where(PersonalEvent.starts_at >= start.replace(tzinfo=None))
    if end:
        stmt = stmt.where(PersonalEvent.starts_at < end.replace(tzinfo=None))
    return list((await db.execute(stmt.order_by(PersonalEvent.starts_at))).scalars())


@router.post("/events", response_model=PersonalEventOut, status_code=status.HTTP_201_CREATED)
async def create_event(payload: PersonalEventCreate, actor: str = Depends(personal_actor),
                       db: AsyncSession = Depends(get_db)) -> PersonalEvent:
    data = payload.model_dump(exclude_none=True)
    if data.get("reminders") is None:
        data["reminders"] = DEFAULT_REMINDERS["event"]
    if data.get("ends_at") and data["ends_at"] < data["starts_at"]:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "ends_at must not be before starts_at")
    event = PersonalEvent(**data, created_by=actor)
    db.add(event)
    await db.commit()
    await db.refresh(event)
    return event


@router.patch("/events/{event_id}", response_model=PersonalEventOut)
async def update_event(event_id: uuid.UUID, payload: PersonalEventUpdate, actor: str = Depends(personal_actor),
                       db: AsyncSession = Depends(get_db)) -> PersonalEvent:
    event = await _get(db, PersonalEvent, event_id)
    data = payload.model_dump(exclude_unset=True)
    new_status = data.pop("status", None) if data.get("status") == "done" else None
    for key, value in data.items():
        setattr(event, key, value)
    if event.ends_at and event.ends_at < event.starts_at:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "ends_at must not be before starts_at")
    if {"starts_at", "reminders"} & data.keys():
        event.reminders_sent = []
    if new_status == "done":
        _complete_event(event)
    await db.commit()
    await db.refresh(event)
    return event


def _complete_event(event: PersonalEvent) -> None:
    """Realizado (2026-10-16, Marcelo: "uma forma de finalizar a agenda"). A recurring event
    moves to its next occurrence and stays scheduled, like a recurring task."""
    if event.recurrence:
        nxt = next_occurrence(event.starts_at, event.recurrence)
        if event.ends_at:
            event.ends_at = nxt + (event.ends_at - event.starts_at)
        event.starts_at = nxt
        event.reminders_sent = []
        event.status = "scheduled"
    else:
        event.status = "done"


@router.post("/events/{event_id}:complete", response_model=PersonalEventOut)
async def complete_event(event_id: uuid.UUID, actor: str = Depends(personal_actor),
                         db: AsyncSession = Depends(get_db)) -> PersonalEvent:
    event = await _get(db, PersonalEvent, event_id)
    _complete_event(event)
    await db.commit()
    await db.refresh(event)
    return event


@router.delete("/events/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_event(event_id: uuid.UUID, actor: str = Depends(personal_actor),
                       db: AsyncSession = Depends(get_db)) -> None:
    _owner_only(actor)
    await db.delete(await _get(db, PersonalEvent, event_id))
    await db.commit()


# --- notes -------------------------------------------------------------------------------------

@router.get("/notes", response_model=list[PersonalNoteOut])
async def list_notes(
    q: str | None = None,
    tag: str | None = None,
    archived: bool = False,
    actor: str = Depends(personal_actor),
    db: AsyncSession = Depends(get_db),
) -> list[PersonalNote]:
    stmt = select(PersonalNote).where(PersonalNote.archived.is_(archived))
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(PersonalNote.title.ilike(like), PersonalNote.content.ilike(like)))
    if tag:
        stmt = stmt.where(PersonalNote.tags.contains([tag]))
    stmt = stmt.order_by(PersonalNote.pinned.desc(), PersonalNote.updated_at.desc())
    return list((await db.execute(stmt)).scalars())


@router.post("/notes", response_model=PersonalNoteOut, status_code=status.HTTP_201_CREATED)
async def create_note(payload: PersonalNoteCreate, actor: str = Depends(personal_actor),
                      db: AsyncSession = Depends(get_db)) -> PersonalNote:
    note = PersonalNote(**payload.model_dump(), created_by=actor)
    note.tags = sorted({t.strip() for t in note.tags if t.strip()})
    db.add(note)
    await db.commit()
    await db.refresh(note)
    return note


@router.get("/notes/{note_id}", response_model=PersonalNoteOut)
async def get_note(note_id: uuid.UUID, actor: str = Depends(personal_actor),
                   db: AsyncSession = Depends(get_db)) -> PersonalNote:
    return await _get(db, PersonalNote, note_id)


@router.patch("/notes/{note_id}", response_model=PersonalNoteOut)
async def update_note(note_id: uuid.UUID, payload: PersonalNoteUpdate, actor: str = Depends(personal_actor),
                      db: AsyncSession = Depends(get_db)) -> PersonalNote:
    note = await _get(db, PersonalNote, note_id)
    for key, value in payload.model_dump(exclude_unset=True).items():
        if key == "tags" and value is not None:
            value = sorted({t.strip() for t in value if t.strip()})
        setattr(note, key, value)
    await db.commit()
    await db.refresh(note)
    return note


@router.delete("/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_note(note_id: uuid.UUID, actor: str = Depends(personal_actor),
                      db: AsyncSession = Depends(get_db)) -> None:
    _owner_only(actor)
    await db.delete(await _get(db, PersonalNote, note_id))
    await db.commit()


# --- demands and their types --------------------------------------------------------------------

@router.get("/demand-types", response_model=list[PersonalDemandTypeOut])
async def list_demand_types(actor: str = Depends(personal_actor),
                            db: AsyncSession = Depends(get_db)) -> list[PersonalDemandType]:
    stmt = select(PersonalDemandType).order_by(func.lower(PersonalDemandType.name))
    return list((await db.execute(stmt)).scalars())


@router.post("/demand-types", response_model=PersonalDemandTypeOut, status_code=status.HTTP_201_CREATED)
async def create_demand_type(payload: PersonalDemandTypeCreate, actor: str = Depends(personal_actor),
                             db: AsyncSession = Depends(get_db)) -> PersonalDemandType:
    """Case-insensitive unique: "Casa" and "casa" are the same tag (409)."""
    clash = (
        await db.execute(select(PersonalDemandType).where(func.lower(PersonalDemandType.name) == payload.name.lower()))
    ).scalars().first()
    if clash is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "A demand type with this name already exists")
    demand_type = PersonalDemandType(name=payload.name, created_by=actor)
    db.add(demand_type)
    await db.commit()
    await db.refresh(demand_type)
    return demand_type


@router.delete("/demand-types/{type_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_demand_type(type_id: uuid.UUID, actor: str = Depends(personal_actor),
                             db: AsyncSession = Depends(get_db)) -> None:
    """Removes the tag only: its demands stay, with no type (FK ON DELETE SET NULL)."""
    _owner_only(actor)
    await db.delete(await _get(db, PersonalDemandType, type_id))
    await db.commit()


@router.get("/demands", response_model=list[PersonalDemandOut])
async def list_demands(
    demand_status: str | None = Query(default="open", alias="status"),
    type_id: uuid.UUID | None = None,
    actor: str = Depends(personal_actor),
    db: AsyncSession = Depends(get_db),
) -> list[PersonalDemand]:
    stmt = select(PersonalDemand, PersonalCaptureSuggestion, PersonalContact, PersonalWhatsAppGroup, PersonalContactMessage).outerjoin(
        PersonalCaptureSuggestion, and_(PersonalCaptureSuggestion.created_item_id == PersonalDemand.id, PersonalCaptureSuggestion.kind == 'demand')
    ).outerjoin(PersonalContact, PersonalContact.id == PersonalCaptureSuggestion.contact_id).outerjoin(
        PersonalWhatsAppGroup, PersonalWhatsAppGroup.id == PersonalCaptureSuggestion.group_id).outerjoin(PersonalContactMessage, PersonalContactMessage.id == PersonalCaptureSuggestion.message_id)
    if demand_status:
        stmt = stmt.where(PersonalDemand.status == demand_status)
    if type_id:
        stmt = stmt.where(PersonalDemand.type_id == type_id)
    stmt = stmt.order_by(PersonalDemand.created_at.desc())
    result = []
    from app.api.schemas.personal import PersonalDemandOrigin
    for demand, suggestion, contact, group, message in (await db.execute(stmt)).all():
        out = PersonalDemandOut.model_validate(demand)
        if suggestion:
            out.origin = PersonalDemandOrigin(kind='group' if group else 'contact',
                contact_id=contact.id if contact else None, contact_name=contact.name if contact else '',
                group_id=group.id if group else None, group_name=group.name if group else '',
                author=(suggestion.source_author or suggestion.source_author_id or '') if group else (suggestion.source_author or (message.author if message else '') or (contact.name if contact else '')),
                author_id=suggestion.source_author_id, message_ref=suggestion.source_message_ref,
                message_id=suggestion.message_id, captured_at=suggestion.source_at or (message.at if message else None) or suggestion.created_at)
        result.append(out)
    return result



async def _check_type(db: AsyncSession, type_id: uuid.UUID | None) -> None:
    if type_id is not None and await db.get(PersonalDemandType, type_id) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Unknown demand type")


@router.post("/demands", response_model=PersonalDemandOut, status_code=status.HTTP_201_CREATED)
async def create_demand(payload: PersonalDemandCreate, actor: str = Depends(personal_actor),
                        db: AsyncSession = Depends(get_db)) -> PersonalDemand:
    await _check_type(db, payload.type_id)
    if payload.origin is not None:
        from app.core.personal_demand_sources import create_direct_demand
        return await create_direct_demand(db, payload, actor)
    demand = PersonalDemand(**payload.model_dump(exclude={'origin'}), created_by=actor)
    db.add(demand)
    await db.commit()
    await db.refresh(demand)
    return demand


@router.patch("/demands/{demand_id}", response_model=PersonalDemandOut)
async def update_demand(demand_id: uuid.UUID, payload: PersonalDemandUpdate, actor: str = Depends(personal_actor),
                        db: AsyncSession = Depends(get_db)) -> PersonalDemand:
    demand = (await db.execute(select(PersonalDemand).where(PersonalDemand.id == demand_id).with_for_update())).scalar_one_or_none()
    if demand is None:
        raise HTTPException(404, 'PersonalDemand not found')
    changes = payload.model_dump(exclude_unset=True)
    if "type_id" in changes:
        await _check_type(db, changes["type_id"])
    if "status" in changes and changes["status"] != demand.status:
        from app.core.personal_captures import audit
        previous_status = demand.status
        demand.completed_at = datetime.now().astimezone() if changes["status"] == "done" else None
        demand.completed_by = actor if changes['status'] == 'done' else None
        audit(db, 'personal_demand', demand.id, 'completed' if changes['status'] == 'done' else 'reopened', actor,
              {'from_status': previous_status, 'to_status': changes['status'],
               'completed_at': demand.completed_at.isoformat() if demand.completed_at else None})
    for key, value in changes.items():
        setattr(demand, key, value)
    await db.commit()
    await db.refresh(demand)
    return demand


@router.post("/demands:delete", status_code=status.HTTP_204_NO_CONTENT)
async def delete_demands(payload: PersonalDemandsDelete, actor: str = Depends(personal_actor),
                         db: AsyncSession = Depends(get_db)) -> None:
    """One or many at once (the screen's bulk delete); unknown ids are simply ignored."""
    _owner_only(actor)
    await db.execute(delete(PersonalDemand).where(PersonalDemand.id.in_(payload.ids)))
    await db.commit()




# --- current location and daily summaries -----------------------------------------------------

async def _current_location(db: AsyncSession) -> PersonalLocation | None:
    """Marcelo's current GPS location; None means the weather falls back to the configured or
    default city -- never the VPS's."""
    return (await db.execute(select(PersonalLocation).limit(1))).scalar_one_or_none()


@router.get("/location", response_model=PersonalLocationOut | None)
async def get_location(actor: str = Depends(personal_actor),
                       db: AsyncSession = Depends(get_db)) -> PersonalLocation | None:
    return await _current_location(db)


@router.put("/location", response_model=PersonalLocationOut)
async def set_location(payload: PersonalLocationSet, actor: str = Depends(personal_actor),
                       db: AsyncSession = Depends(get_db)) -> PersonalLocation:
    """Replace the current GPS location: a pin the Maia received (``source`` telegram|whatsapp)
    or the browser's GPS when Marcelo calls. City and state come from a reverse geocode."""
    city, state = await reverse_geocode(payload.latitude, payload.longitude)
    values = {
        "latitude": payload.latitude, "longitude": payload.longitude, "accuracy_m": payload.accuracy_m,
        "city": city, "state": state, "source": "browser" if actor == OWNER else payload.source,
        "shared_at": datetime.now(timezone.utc),
    }
    location = await _current_location(db)
    if location is None:
        location = PersonalLocation(**values)
        db.add(location)
    else:
        for key, value in values.items():
            setattr(location, key, value)
    await db.commit()
    await db.refresh(location)
    return location


@router.get("/daily-summaries", response_model=list[PersonalDailySummaryOut])
async def list_daily_summaries(start: date | None = None, end: date | None = None,
                               actor: str = Depends(personal_actor),
                               db: AsyncSession = Depends(get_db)) -> list[PersonalDailySummary]:
    """The Maia's morning summaries between ``start`` and ``end`` (default: the last 30 days), newest first."""
    end = end or now_local().date()
    start = start or end - timedelta(days=30)
    return list((await db.execute(
        select(PersonalDailySummary)
        .where(PersonalDailySummary.day >= start, PersonalDailySummary.day <= end)
        .order_by(PersonalDailySummary.day.desc())
    )).scalars())


@router.put("/daily-summaries/{day}", response_model=PersonalDailySummaryOut)
async def save_daily_summary(day: date, payload: PersonalDailySummarySave, actor: str = Depends(personal_actor),
                             db: AsyncSession = Depends(get_db)) -> PersonalDailySummary:
    """Record the summary the Maia sent on ``day``; saving again the same day replaces it.
    The current location is copied in, since it keeps no history of its own."""
    location = await _current_location(db)
    values = {
        "content": payload.content,
        "location_city": location.city if location else None,
        "location_state": location.state if location else None,
        "latitude": location.latitude if location else None,
        "longitude": location.longitude if location else None,
        "created_by": actor,
    }
    summary_row = (await db.execute(
        select(PersonalDailySummary).where(PersonalDailySummary.day == day)
    )).scalar_one_or_none()
    if summary_row is None:
        summary_row = PersonalDailySummary(day=day, **values)
        db.add(summary_row)
    else:
        for key, value in values.items():
            setattr(summary_row, key, value)
    await db.commit()
    await db.refresh(summary_row)
    return summary_row


@router.post("/daily-summaries:delete", status_code=status.HTTP_204_NO_CONTENT)
async def delete_daily_summaries(
    payload: PersonalDailySummariesDelete,
    actor: str = Depends(personal_actor),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Delete one or more daily summaries selected by Marcelo."""
    _owner_only(actor)
    await db.execute(delete(PersonalDailySummary).where(PersonalDailySummary.id.in_(payload.ids)))
    await db.commit()


@router.post("/daily-summaries:cleanup", response_model=PersonalCleanupResultOut)
async def cleanup_daily_summaries(
    payload: PersonalDailySummariesCleanup,
    actor: str = Depends(personal_actor),
    db: AsyncSession = Depends(get_db),
) -> PersonalCleanupResultOut:
    """Keep only the last ``keep_days`` days of daily summaries (default: 15 days)."""
    _owner_only(actor)
    cutoff = now_local().date() - timedelta(days=payload.keep_days)
    result = await db.execute(delete(PersonalDailySummary).where(PersonalDailySummary.day < cutoff))
    await db.commit()
    return PersonalCleanupResultOut(deleted=result.rowcount or 0)



# --- combined agenda, reminders, summary -------------------------------------------------------

@router.get("/agenda", response_model=list[AgendaItemOut])
async def agenda(
    start: datetime | None = None,
    end: datetime | None = None,
    actor: str = Depends(personal_actor),
    db: AsyncSession = Depends(get_db),
) -> list[AgendaItemOut]:
    """Events and dated tasks between start and end (default: today and the next 7 days), plus
    every overdue pending task."""
    now = now_local()
    start = (start.replace(tzinfo=None) if start else now.replace(hour=0, minute=0))
    end = (end.replace(tzinfo=None) if end else start + timedelta(days=8))
    events = (await db.execute(select(PersonalEvent).where(and_(
        PersonalEvent.status == "scheduled", PersonalEvent.starts_at >= start, PersonalEvent.starts_at < end,
    )))).scalars()
    tasks = (await db.execute(select(PersonalTask).where(and_(
        PersonalTask.status == "pending", PersonalTask.due_at.is_not(None), PersonalTask.due_at < end,
    )))).scalars()
    items = [AgendaItemOut(kind="event", id=e.id, title=e.title, starts_at=e.starts_at, ends_at=e.ends_at,
                           has_time=not e.all_day, location=e.location, status=e.status) for e in events]
    for t in tasks:
        moment = task_moment(t)
        overdue = moment < now
        if moment < start and not overdue:
            continue
        items.append(AgendaItemOut(kind="task", id=t.id, title=t.title, starts_at=moment, has_time=t.due_has_time,
                                   status=t.status, list_name=t.list_name, overdue=overdue))
    return sorted(items, key=lambda i: i.starts_at)


@router.post("/reminders:due", response_model=RemindersDueOut)
async def reminders_due(actor: str = Depends(personal_actor), db: AsyncSession = Depends(get_db)) -> RemindersDueOut:
    """Reminder lines that came due (marks them sent; recurring items roll forward)."""
    now = now_local()
    horizon = now + timedelta(days=8)  # longest reminder is 7 days before
    events = list((await db.execute(select(PersonalEvent).where(and_(
        PersonalEvent.status == "scheduled", PersonalEvent.starts_at < horizon,
        PersonalEvent.starts_at > now - timedelta(days=400),
    )))).scalars())
    tasks = list((await db.execute(select(PersonalTask).where(and_(
        PersonalTask.status == "pending", PersonalTask.due_at.is_not(None), PersonalTask.due_at < horizon,
    )))).scalars())
    lines = collect_due([("event", e) for e in events] + [("task", t) for t in tasks], now)
    await db.commit()
    return RemindersDueOut(lines=lines)


@router.get("/weather", response_model=WeatherOut)
async def weather(day: date | None = None, actor: str = Depends(personal_actor),
                  db: AsyncSession = Depends(get_db)) -> WeatherOut:
    day = day or now_local().date()
    try:
        return await get_weather(day, await _current_location(db))
    except WeatherError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc


@router.get("/summary", response_model=DaySummaryOut)
async def summary(day: date | None = None, actor: str = Depends(personal_actor),
                  db: AsyncSession = Depends(get_db)) -> DaySummaryOut:
    day = day or now_local().date()
    start = datetime.combine(day, datetime.min.time())
    events = list((await db.execute(select(PersonalEvent).where(and_(
        PersonalEvent.status == "scheduled", PersonalEvent.starts_at >= start,
        PersonalEvent.starts_at < start + timedelta(days=4),
    )))).scalars())
    tasks = list((await db.execute(select(PersonalTask).where(and_(
        PersonalTask.status == "pending", PersonalTask.due_at.is_not(None),
        PersonalTask.due_at < start + timedelta(days=4),
    )))).scalars())
    text = day_summary(day, events, tasks)
    weather = None
    if settings.WEATHER_ENABLED:
        try:
            weather = await get_weather(day, await _current_location(db))
            text += "\n" + format_summary(weather)
        except WeatherError:
            # Weather is an optional enrichment; agenda summaries remain available.
            pass
    return DaySummaryOut(day=day.isoformat(), text=text, weather=weather)
