"""Agent security (MSG-082): contaminated and blocked agents, and Marcelo's two actions.

Admin only. The list feeds the Messages banner, the "Segurança dos agentes" panel, the agent board
marker and the Dashboard tile; the excerpts are agent-written text, shown as quoted data."""
from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import agent_security
from app.core.deps import get_current_admin
from app.db.base import get_db
from app.db.models.agent import Agent
from app.db.models.user import User

router = APIRouter(prefix="/api/v1/agent-security", tags=["agent-security"])


class StrikeOut(BaseModel):
    id: str
    kind: str | None
    why: str | None
    number: int | None
    demand_id: str | None
    excerpt: str | None
    at: datetime


class MarkedAgentOut(BaseModel):
    agent_id: str
    name: str
    slug: str | None
    state: str  # blocked | contaminated
    since: datetime | None
    strikes: list[StrikeOut]


class SecurityStatusOut(BaseModel):
    agents: list[MarkedAgentOut]
    blocked: int
    contaminated: int


class ReasonIn(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)


@router.get("", response_model=SecurityStatusOut)
async def get_agent_security(db: AsyncSession = Depends(get_db), _: User = Depends(get_current_admin)):
    rows = await agent_security.status(db)
    return SecurityStatusOut(agents=rows, blocked=sum(r["state"] == "blocked" for r in rows),
                             contaminated=sum(r["state"] == "contaminated" for r in rows))


async def _agent(db: AsyncSession, agent_id: uuid.UUID) -> Agent:
    agent = await db.get(Agent, agent_id)
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    return agent


@router.post("/{agent_id}:reactivate", response_model=SecurityStatusOut)
async def reactivate_agent(agent_id: uuid.UUID, body: ReasonIn, db: AsyncSession = Depends(get_db),
                           user: User = Depends(get_current_admin)):
    """Unblock: the agent is active again and its infractions stop counting."""
    agent = await _agent(db, agent_id)
    await agent_security.reactivate(db, agent, reason=body.reason, actor=f"user:{user.username}")
    await db.commit()
    return await get_agent_security(db, user)


@router.post("/{agent_id}:clear", response_model=SecurityStatusOut)
async def clear_agent(agent_id: uuid.UUID, body: ReasonIn, db: AsyncSession = Depends(get_db),
                      user: User = Depends(get_current_admin)):
    """False positive: the mark is cleared; a blocked agent stays blocked until reactivated."""
    await _agent(db, agent_id)
    await agent_security.clear(db, agent_id, reason=body.reason, actor=f"user:{user.username}")
    await db.commit()
    return await get_agent_security(db, user)
