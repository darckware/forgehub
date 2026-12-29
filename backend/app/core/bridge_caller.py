"""Who is calling a bridge-token route (MCP split plan, Fase 2a; docs/architecture/MCP_FASE2_AUTHORIZATION_SPEC.md).

The agent-facing routes used to trust the shared bridge token alone and take the agent from the
request (``from_agent``, ``agent``), so any holder of the token could act as any agent. From 2a
the ForgeHub MCP also sends the agent's own ``agt_`` credential. When it is present:

- the route checks it is an active credential of an active agent (401 otherwise), and
- the agent the request names must be that agent (403 ``AGENT_IMPERSONATION``).

Without it nothing changes yet (2a keeps every permission); the middleware logs those calls so
2d can stop accepting the bridge token alone once none remain.
"""
from __future__ import annotations

import hashlib
import logging
import time
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, Request
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.agent import Agent, AgentServiceCredential

logger = logging.getLogger("forgehub.bridge_caller")

_STATE_KEY = "bridge_caller_agent"


def agent_credential(request: Request | None) -> str | None:
    if request is None:  # a route function called directly (tests, internal callers)
        return None
    header = request.headers.get("authorization", "")
    token = header[7:].strip() if header.lower().startswith("bearer ") else ""
    return token if token.startswith("agt_") else None


async def caller_agent(request: Request | None, db: AsyncSession) -> Agent | None:
    """The agent behind the request's ``agt_`` credential, or None when it carries none.
    A credential that is unknown, revoked, expired or of an inactive agent is refused (401):
    a caller that presents an identity must present a valid one."""
    if request is None:
        return None
    if hasattr(request.state, _STATE_KEY):
        return getattr(request.state, _STATE_KEY)
    token = agent_credential(request)
    agent: Agent | None = None
    if token is not None:
        agent = (await db.execute(
            select(Agent)
            .join(AgentServiceCredential, AgentServiceCredential.agent_id == Agent.id)
            .where(
                AgentServiceCredential.token_hash == hashlib.sha256(token.encode()).hexdigest(),
                AgentServiceCredential.revoked_at.is_(None),
                or_(AgentServiceCredential.expires_at.is_(None),
                    AgentServiceCredential.expires_at > datetime.now(timezone.utc)),
                Agent.is_active.is_(True), Agent.status == "active",
            )
        )).scalar_one_or_none()
        if agent is None:
            raise HTTPException(status_code=401, detail={
                "code": "AGENT_CREDENTIAL_INVALID",
                "message": "The agent credential is unknown, revoked, expired or of an inactive agent.",
            })
    setattr(request.state, _STATE_KEY, agent)
    return agent


def _same_agent(agent: Agent, claimed: str | None) -> bool:
    """Exactly the slug the routes resolve by (``Agent.profile_slug ==``): a name or a different
    case could match one agent here and resolve another in the route (review F4)."""
    return bool(agent.profile_slug) and (claimed or "").strip() == agent.profile_slug


def _refuse(request: Request, agent: Agent, claimed: object) -> HTTPException:
    logger.warning("agent %s tried to act as %r on %s %s", agent.profile_slug, claimed,
                   request.method, request.url.path)
    return HTTPException(status_code=403, detail={
        "code": "AGENT_IMPERSONATION",
        "message": f"This credential belongs to {agent.profile_slug or agent.name}; "
                   "a request may only act as the agent that authenticated it.",
    })


async def _refuse_inactive(db: AsyncSession, claimed: str | None, claimed_id: uuid.UUID | None) -> None:
    """A bridge-token-only call naming an inactive agent is refused too (MSG-082, review 29/12):
    blocking an agent must not leave it a door without its credential."""
    inactive = False
    if claimed_id is not None:
        # The id wins when the demand is created, so its row decides (re-review 29/12).
        inactive = await db.scalar(select(Agent.is_active).where(Agent.id == claimed_id)) is False
    if not inactive and claimed:
        by_slug = (await db.execute(select(Agent.is_active).where(Agent.profile_slug == claimed))).scalars().all()
        rows = by_slug or (await db.execute(select(Agent.is_active).where(Agent.name == claimed))).scalars().all()
        inactive = bool(rows) and not any(rows)
    if inactive:
        raise HTTPException(status_code=403, detail={
            "code": "AGENT_INACTIVE", "message": "This agent is inactive (blocked or retired)."})


async def assert_acts_as(request: Request | None, db: AsyncSession, claimed: str | None,
                         claimed_id: uuid.UUID | None = None) -> Agent | None:
    """Refuse a request that names an agent other than the authenticated one, by slug and,
    when the request also carries one, by id (review F1: ``from_agent_id`` wins over the slug
    in /demands/submit). Returns the authenticated agent; None for a bridge-token-only call,
    still accepted in 2a and logged."""
    agent = await caller_agent(request, db)
    if agent is None:
        if request is not None:
            log_bridge_only_call(request)
        await _refuse_inactive(db, claimed, claimed_id)
        return None
    if not _same_agent(agent, claimed):
        raise _refuse(request, agent, claimed)
    if claimed_id is not None and claimed_id != agent.id:
        raise _refuse(request, agent, str(claimed_id))
    return agent


# One line per (method, path) per hour: enough to know what still calls without a credential
# (2d readiness) without a line for every inbox poll (review F6).
_LOG_EVERY_SECONDS = 3600
_last_logged: dict[tuple[str, str], float] = {}


def log_bridge_only_call(request: Request) -> None:
    """A bridge-token call that carries no agent credential."""
    if agent_credential(request) is not None:
        return
    key = (request.method, request.url.path)
    now = time.monotonic()
    if now - _last_logged.get(key, -_LOG_EVERY_SECONDS) < _LOG_EVERY_SECONDS:
        return
    if len(_last_logged) > 5000:
        _last_logged.clear()
    _last_logged[key] = now
    logger.info("bridge-token call without agent credential: %s %s", request.method, request.url.path)


async def agent_action_gate(request: Request, action: str, params: dict[str, str]):
    """Middleware hook for the two actions that may need approval (Fase 2b, MCP-023): nothing is ever
    refused. Inside the agent's function, or with an admin delegation, the call goes through (None).
    Otherwise it becomes an approval request and the agent is told where its result will be."""
    import json

    from fastapi.responses import JSONResponse

    from app.core.agent_action_requests import request_approval
    from app.core.agent_mcp_actions import OPS_DATABASE_QUERY, mode_for
    from app.core.deps import ActorPrincipal, authorize_action
    from app.db.base import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        try:
            agent = await caller_agent(request, db)
        except HTTPException as exc:
            return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
        if agent is None:
            return None
        from app.db.models.agent_mcp_access import AgentMcpAccess

        access = await db.get(AgentMcpAccess, agent.id)
        if mode_for(access, agent.department, action) == "direct":
            return None
        try:
            await authorize_action(db, ActorPrincipal("agent", agent.id, agent.name), action)
            return None
        except HTTPException:
            pass
        values = dict(params)
        if action == OPS_DATABASE_QUERY:
            try:
                body = json.loads(await request.body() or b"{}")
            except ValueError:
                return JSONResponse({"detail": "Body must be JSON"}, status_code=422)
            values.update({k: body[k] for k in ("sql", "instance", "db", "limit", "offset") if k in body})
        from app.core.agent_action_requests import InvalidActionRequest

        try:
            demand = await request_approval(db, agent, action, values)
        except InvalidActionRequest as exc:
            return JSONResponse({"detail": {"code": "INVALID_ACTION_REQUEST", "message": str(exc)}}, status_code=422)
        logger.info("agent %s: %s sent for approval as #%s", agent.profile_slug, action, demand.number)
        return JSONResponse({"detail": {
            "code": "APPROVAL_REQUESTED",
            "message": f"Fora da função de {agent.profile_slug}: pedido #{demand.number} enviado para aprovação do "
                       "Marcelo. Aprovado, o ForgeHub executa e grava o resultado nessa mensagem "
                       "(get_agent_message). Não repita a chamada.",
            "message_number": demand.number,
            "action": action,
        }}, status_code=202)
