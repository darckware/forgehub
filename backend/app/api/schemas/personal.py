"""Schemas of the personal domain (Marcelo's tasks, agenda and notes -- see db/models/personal.py).

Datetimes are naive America/Sao_Paulo wall time ("2026-10-08T15:00"), the same convention the
model uses; a timezone-aware value is converted to São Paulo time and stripped.
"""
import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.personal_schedule import TZ
from app.db.models.personal import (
    PERSONAL_DEMAND_STATUSES,
    PERSONAL_EVENT_STATUSES,
    PERSONAL_RECURRENCES,
    PERSONAL_TASK_PRIORITIES,
    PERSONAL_TASK_STATUSES,
)


def _local(v: datetime | None) -> datetime | None:
    if v is None or v.tzinfo is None:
        return v
    return v.astimezone(TZ).replace(tzinfo=None)


def _choice(v: str | None, allowed: tuple[str, ...], field: str) -> str | None:
    if v is not None and v not in allowed:
        raise ValueError(f"{field} must be one of {allowed}")
    return v


def _reminders(v: list[int] | None) -> list[int] | None:
    if v is None:
        return v
    if any(not isinstance(x, int) or x < 0 or x > 10080 for x in v):
        raise ValueError("reminders are minutes before, between 0 and 10080 (7 days)")
    return sorted(set(v), reverse=True)


class _TaskFields(BaseModel):
    notes: str | None = None
    list_name: str | None = Field(default=None, max_length=80)
    priority: str | None = None
    due_at: datetime | None = None
    due_has_time: bool | None = None
    recurrence: str | None = None
    reminders: list[int] | None = None

    _due = field_validator("due_at")(classmethod(lambda cls, v: _local(v)))
    _prio = field_validator("priority")(classmethod(lambda cls, v: _choice(v, PERSONAL_TASK_PRIORITIES, "priority")))
    _rec = field_validator("recurrence")(classmethod(lambda cls, v: _choice(v, PERSONAL_RECURRENCES, "recurrence")))
    _rem = field_validator("reminders")(classmethod(lambda cls, v: _reminders(v)))


class PersonalTaskCreate(_TaskFields):
    title: str = Field(min_length=1, max_length=300)


class PersonalTaskUpdate(_TaskFields):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    status: str | None = None

    _status = field_validator("status")(classmethod(lambda cls, v: _choice(v, PERSONAL_TASK_STATUSES, "status")))


class PersonalTaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    notes: str | None
    list_name: str
    priority: str
    status: str
    due_at: datetime | None
    due_has_time: bool
    recurrence: str
    reminders: list[int]
    completed_at: datetime | None
    created_by: str
    created_at: datetime
    updated_at: datetime


class PersonalTaskGenerateIn(BaseModel):
    instruction: str = Field(min_length=1, max_length=10000)
    agent_id: uuid.UUID | None = None

    @field_validator("instruction")
    @classmethod
    def _nonblank_instruction(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Instruction must not be blank")
        return value


class PersonalTaskGenerateOut(BaseModel):
    task: PersonalTaskOut
    demand_id: uuid.UUID
    demand_number: int
    agent_id: uuid.UUID
    agent_name: str


class _EventFields(BaseModel):
    ends_at: datetime | None = None
    all_day: bool | None = None
    location: str | None = Field(default=None, max_length=300)
    notes: str | None = None
    recurrence: str | None = None
    reminders: list[int] | None = None

    _ends = field_validator("ends_at")(classmethod(lambda cls, v: _local(v)))
    _rec = field_validator("recurrence")(classmethod(lambda cls, v: _choice(v, PERSONAL_RECURRENCES, "recurrence")))
    _rem = field_validator("reminders")(classmethod(lambda cls, v: _reminders(v)))


class PersonalEventCreate(_EventFields):
    title: str = Field(min_length=1, max_length=300)
    starts_at: datetime

    _starts = field_validator("starts_at")(classmethod(lambda cls, v: _local(v)))


class PersonalEventUpdate(_EventFields):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    starts_at: datetime | None = None
    status: str | None = None

    _starts = field_validator("starts_at")(classmethod(lambda cls, v: _local(v)))
    _status = field_validator("status")(classmethod(lambda cls, v: _choice(v, PERSONAL_EVENT_STATUSES, "status")))


class PersonalEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    starts_at: datetime
    ends_at: datetime | None
    all_day: bool
    location: str | None
    notes: str | None
    status: str
    recurrence: str
    reminders: list[int]
    created_by: str
    created_at: datetime
    updated_at: datetime


class PersonalNoteCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    content: str = ""
    tags: list[str] = Field(default_factory=list)
    pinned: bool = False


class PersonalNoteUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    content: str | None = None
    tags: list[str] | None = None
    pinned: bool | None = None
    archived: bool | None = None


class PersonalNoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    content: str
    tags: list[str]
    pinned: bool
    archived: bool
    created_by: str
    created_at: datetime
    updated_at: datetime


class AgendaItemOut(BaseModel):
    """One row of the combined agenda view: an event, or a task with a due date."""

    kind: str  # "event" | "task"
    id: uuid.UUID
    title: str
    starts_at: datetime
    ends_at: datetime | None = None
    has_time: bool
    location: str | None = None
    status: str
    list_name: str | None = None
    overdue: bool = False


class RemindersDueOut(BaseModel):
    lines: list[str]


class WeatherOut(BaseModel):
    location: str
    latitude: float
    longitude: float
    timezone: str
    date: str | None
    condition: str
    weather_code: int | None
    temperature_max: float | None
    temperature_min: float | None
    precipitation_sum: float | None
    current: dict


class DaySummaryOut(BaseModel):
    day: str
    text: str
    weather: WeatherOut | None = None


class PersonalDemandTypeCreate(BaseModel):
    name: str = Field(min_length=1, max_length=60)

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("name is required")
        return v


class PersonalDemandTypeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    created_by: str
    created_at: datetime


class PersonalDemandSource(BaseModel):
    model_config = ConfigDict(extra='forbid')
    kind: Literal['group', 'contact']
    group_whatsapp_id: str | None = Field(default=None, pattern=r'^\d+(?:-\d+)?@g\.us$', max_length=160)
    contact_id: uuid.UUID | None = None
    message_ref: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')
    message_id: uuid.UUID | None = None
    item_key: str = Field(default='principal', min_length=1, max_length=80, pattern=r'^[a-zA-Z0-9_-]+$')

    @model_validator(mode='after')
    def validate_source(self):
        if self.kind == 'group':
            if not self.group_whatsapp_id or not self.message_ref or self.contact_id or self.message_id:
                raise ValueError('Group origin requires its real WhatsApp id and message reference only')
        elif not self.contact_id or self.group_whatsapp_id or self.message_ref:
            raise ValueError('Contact origin requires its real contact id only')
        return self


class PersonalDemandCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    notes: str | None = None
    type_id: uuid.UUID | None = None
    origin: PersonalDemandSource | None = None

    @field_validator('title')
    @classmethod
    def nonblank_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError('Title must not be blank')
        return value


class PersonalDemandUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    notes: str | None = None
    type_id: uuid.UUID | None = None
    status: str | None = None

    @field_validator("status")
    @classmethod
    def _status(cls, v: str | None) -> str | None:
        return _choice(v, PERSONAL_DEMAND_STATUSES, "status")


class PersonalDemandOrigin(BaseModel):
    kind: str
    contact_id: uuid.UUID | None = None
    contact_name: str = ''
    group_id: uuid.UUID | None = None
    group_name: str = ''
    author: str = ''
    author_id: str | None = None
    message_ref: str | None = None
    message_id: uuid.UUID | None = None
    captured_at: datetime | None = None


class PersonalDemandOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    origin: PersonalDemandOrigin | None = None

    id: uuid.UUID
    title: str
    notes: str | None
    type_id: uuid.UUID | None
    status: str
    completed_at: datetime | None
    completed_by: str | None = None
    created_by: str
    created_at: datetime
    updated_at: datetime


class PersonalDemandsDelete(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=200)


class PersonalLocationSet(BaseModel):
    """A GPS fix. ``source`` is only read from the Maia (telegram|whatsapp); Marcelo's is "browser"."""
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    accuracy_m: float | None = Field(default=None, ge=0)
    source: Literal["telegram", "whatsapp"] = "telegram"


class PersonalLocationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    latitude: float
    longitude: float
    accuracy_m: float | None
    city: str | None
    state: str | None
    source: str
    shared_at: datetime


class PersonalDailySummarySave(BaseModel):
    content: str = Field(min_length=1, max_length=20000)


class PersonalDailySummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    day: date
    content: str
    location_city: str | None
    location_state: str | None
    latitude: float | None
    longitude: float | None
    created_by: str
    created_at: datetime
    updated_at: datetime


class PersonalDailySummariesDelete(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=200)


class PersonalDailySummariesCleanup(BaseModel):
    keep_days: int = Field(default=15, ge=1, le=365)


class PersonalCleanupResultOut(BaseModel):
    deleted: int

