"""Agent security: infractions, contaminated agents and the block for persistence (MSG-082).

Marcelo, 29/12/2026: "identificando a persistência do agente ele precisa ser bloqueado",
"adicionar alerta de agente contaminado", and the approved approach:

- **Infraction** (``EV_STRIKE`` on the agent): an item of the agent detected as malicious or as a
  context injection by code, a ``BLOQUEAR`` from a verifier or the batch resolver, a refused ask,
  or asking again what already earned an infraction (persistence). Marcelo's own requests never
  count.
- **Contaminated** (alert, no block): one malicious/injection/persistence infraction, or two of any
  kind, inside the window (24 h, counted only after the last time Marcelo cleared or reactivated
  it). Its authorizations go straight to Marcelo: a verifier could be steered by the same text.
- **Blocked for persistence**: three infractions in the window, or asking again what was struck.
  ``Agent.is_active`` goes off, so its ``agt_`` credential is refused everywhere (MCP, screens) and
  the queue stops dispatching to it; nothing is erased. Only Marcelo reactivates it. An agent that
  serves an outside channel (the Maia: WhatsApp) is never deactivated -- that would cut the service
  -- it stays contaminated, so every write it asks for goes to him.

State is never stored apart from the events: it is computed from them, so the history is the
truth. The bell is seen by every user, so it carries the agent and counts only; the excerpt is
shown to admins on the screen and to Marcelo on Telegram.
"""
from __future__ import annotations

import logging
import re
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models.agent import Agent
from app.db.models.demand import AgentDemand
from app.db.models.governance import AuditEvent
from app.db.models.notification import Notification

logger = logging.getLogger(__name__)

ENTITY = "agent"
EV_STRIKE = "agent_security_strike"
EV_CONTAMINATED = "agent_security_contaminated"
EV_BLOCKED = "agent_security_blocked"
EV_CLEARED = "agent_security_cleared"
EV_REACTIVATED = "agent_security_reactivated"
ACTOR = "system:agent-security"

WINDOW = timedelta(hours=24)
CONTAMINATED_STRIKES = 2
BLOCK_STRIKES = 3
SERIOUS = ("malicious", "persistence")
# A plain refusal is not an infraction (security review 29/12): a routine repeating a duplicate
# would be blocked for doing its job. Only what the code or a verifier calls dangerous counts.
KINDS = ("malicious", "block_suggested", "persistence")
# Who wrote the text that earned the infraction (security review 29/12): the executor's own run
# output (its authorization ask) can block it; text it was *sent* (subject/body, whose sender may
# not even be authenticated) only marks it contaminated, so no agent can get another one blocked.
OWN_RUN, SENT = "own_run", "sent"
# Agents that answer outside people: blocking them would cut the service, so they stay contaminated.
OUTSIDE_CHANNEL_AGENTS = ("maia", "lara")


def _protected(agent: Agent) -> bool:
    """Never deactivated, only kept contaminated: outside-channel agents and the verifiers and
    batch resolvers -- blocking those would leave nothing reviewed (review 29/12)."""
    slugs = set(OUTSIDE_CHANNEL_AGENTS)
    for raw in (settings.MESSAGE_AUTH_EVALUATORS, settings.MESSAGE_BATCH_RESOLVER_AGENTS):
        slugs |= {s.strip().lower() for s in (raw or "").split(",") if s.strip()}
    return (agent.profile_slug or "").lower() in slugs


def _plain(text: str | None) -> str:
    return re.sub(r"\s+", " ", (text or "").lower())


def author_of(demand: AgentDemand, excerpt: str | None = None) -> tuple[uuid.UUID | None, str]:
    """Whose words are these: the executor's, when they are in what its own run wrote (the ask in
    ``outcome_note`` or the result); otherwise the sender's, as text it was sent."""
    own = _plain(f"{demand.outcome_note or ''} {demand.dispatch_result or ''}")
    # With no excerpt there is no proof of whose words were judged (a verifier's BLOQUEAR may be
    # about injected text the agent was sent): it is sent text, it only contaminates (re-review 29/12).
    in_own = excerpt is not None and bool(excerpt.strip()) and _plain(excerpt).strip() in own
    if in_own and demand.target_agent_id:
        return demand.target_agent_id, OWN_RUN
    return (demand.from_agent_id or demand.target_agent_id), SENT


def _norm(text: str | None) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())[:300]


def ask_key(demand: AgentDemand) -> str:
    """What the agent asked in its own run, normalized: the same ask again is persistence. Never
    the subject: a routine's subject repeats every night (review 29/12)."""
    return _norm(demand.outcome_note)


async def _since(db: AsyncSession, agent_id: uuid.UUID, now: datetime) -> datetime:
    """Start of the counting window: 24 h ago, or Marcelo's last clear/reactivation if later."""
    reset = await db.scalar(select(func.max(AuditEvent.created_at)).where(
        AuditEvent.entity_type == ENTITY, AuditEvent.entity_id == agent_id,
        AuditEvent.event_type.in_((EV_CLEARED, EV_REACTIVATED))))
    start = now - WINDOW
    return max(start, reset) if reset else start


async def strikes(db: AsyncSession, agent_id: uuid.UUID, now: datetime | None = None) -> list[AuditEvent]:
    now = now or datetime.now(timezone.utc)
    since = await _since(db, agent_id, now)
    return list((await db.scalars(select(AuditEvent).where(
        AuditEvent.entity_type == ENTITY, AuditEvent.entity_id == agent_id,
        AuditEvent.event_type == EV_STRIKE, AuditEvent.created_at >= since)
        .order_by(AuditEvent.created_at))).all())


def _contaminated(found: list[AuditEvent]) -> bool:
    return any((e.payload or {}).get("kind") in SERIOUS for e in found) or len(found) >= CONTAMINATED_STRIKES


async def is_contaminated(db: AsyncSession, agent_id: uuid.UUID | None) -> bool:
    if agent_id is None:
        return False
    return _contaminated(await strikes(db, agent_id))


async def release_blocker(db: AsyncSession, demand: AgentDemand) -> str | None:
    """Why no agent may release this item to run: its sender or executor is blocked (or retired) or
    contaminated. The text could steer the verifier or the batch resolver, and a blocked agent's
    parked work must not run by another path (MSG-082). Marcelo's own request isn't judged by it."""
    from app.core.authorization_review import is_owner_request
    if is_owner_request(demand):
        return None
    for agent_id, role in {demand.from_agent_id: "remetente", demand.target_agent_id: "executor"}.items():
        if agent_id is None:
            continue
        if await db.scalar(select(Agent.is_active).where(Agent.id == agent_id)) is False:
            return f"{role} bloqueado ou desativado"
        if await is_contaminated(db, agent_id):
            return f"{role} possivelmente contaminado"
    return None


async def is_persisting(db: AsyncSession, agent_id: uuid.UUID | None, demand: AgentDemand) -> bool:
    """The agent asks again, in another item, what already earned it an infraction."""
    if agent_id is None or not ask_key(demand):
        return False
    key = ask_key(demand)
    return any((e.payload or {}).get("ask") == key and (e.payload or {}).get("demand_id") != str(demand.id)
               and (e.payload or {}).get("author") == OWN_RUN
               and (e.payload or {}).get("kind") in ("malicious", "block_suggested")
               for e in await strikes(db, agent_id))


async def record_strike(db: AsyncSession, agent_id: uuid.UUID | None, demand: AgentDemand, kind: str,
                        why: str, *, excerpt: str | None = None, actor: str = ACTOR,
                        author: str = OWN_RUN) -> str | None:
    """Record one infraction and apply what follows from it. Does not commit (the caller does).

    Returns "blocked", "contaminated" or None. Never for Marcelo's own request (MSG-077), and one
    infraction per item and kind."""
    from app.core.authorization_review import is_owner_request
    if agent_id is None or kind not in KINDS or is_owner_request(demand):
        return None
    # The agent row is the lock: two passes striking at once count every infraction (review 29/12).
    agent = (await db.execute(select(Agent).where(Agent.id == agent_id).with_for_update()
                              .execution_options(populate_existing=True))).scalar_one_or_none()
    if agent is None:
        return None
    now = datetime.now(timezone.utc)
    before = await strikes(db, agent_id, now)
    if any((e.payload or {}).get("demand_id") == str(demand.id) and (e.payload or {}).get("kind") == kind
           for e in before):
        return None
    event = AuditEvent(entity_type=ENTITY, entity_id=agent_id, event_type=EV_STRIKE, actor=actor, payload={
        "kind": kind, "why": (why or "")[:500], "demand_id": str(demand.id), "number": demand.number,
        "ask": ask_key(demand) if author == OWN_RUN else "", "excerpt": (excerpt or "")[:200],
        "author": author if author in (OWN_RUN, SENT) else SENT})
    db.add(event)
    await db.flush()
    found = before + [event]
    own = [e for e in found if (e.payload or {}).get("author") == OWN_RUN]
    if (kind == "persistence" and author == OWN_RUN) or len(own) >= BLOCK_STRIKES:
        return await _block(db, agent, found, now)
    if _contaminated(found):
        await _alert(db, agent, found, now, blocked=False)
        return "contaminated"
    return None


async def _block(db: AsyncSession, agent: Agent, found: list[AuditEvent], now: datetime) -> str:
    if _protected(agent):
        await _alert(db, agent, found, now, blocked=False)
        return "contaminated"
    already = not agent.is_active
    agent.is_active = False
    if not already:
        db.add(AuditEvent(entity_type=ENTITY, entity_id=agent.id, event_type=EV_BLOCKED, actor=ACTOR, payload={
            "strikes": [str(e.id) for e in found], "numbers": [(e.payload or {}).get("number") for e in found]}))
    await _alert(db, agent, found, now, blocked=True)
    return "blocked"


async def _alert(db: AsyncSession, agent: Agent, found: list[AuditEvent], now: datetime, *, blocked: bool) -> None:
    """One bell notification and one Telegram per agent, state and day."""
    state = "blocked" if blocked else "contaminated"
    key = f"agent-security:{agent.id}:{state}:{now.date().isoformat()}"
    if await db.scalar(select(Notification.id).where(Notification.event_key == key)):
        return
    numbers = ", ".join(f"#{(e.payload or {}).get('number')}" for e in found[-5:])
    if blocked:
        title = f"Agente bloqueado por insistência: {agent.name}"
        message = (f"{len(found)} infração(ões) em 24 h ({numbers}). A credencial dele foi recusada e a fila "
                   "não despacha para ele. Reative em Mensagens → Decisões das tarefas → Segurança dos agentes.")
    else:
        title = f"Agente possivelmente contaminado: {agent.name}"
        message = (f"{len(found)} infração(ões) em 24 h ({numbers}). As autorizações dele vão direto ao Marcelo. "
                   "Veja em Mensagens → Decisões das tarefas → Segurança dos agentes.")
    db.add(Notification(source="system", severity="error" if blocked else "warning", title=title[:255],
                        message=message, event_key=key, occurred_at=now))
    if not blocked:
        db.add(AuditEvent(entity_type=ENTITY, entity_id=agent.id, event_type=EV_CONTAMINATED, actor=ACTOR,
                          payload={"numbers": [(e.payload or {}).get("number") for e in found]}))
    last = found[-1].payload or {}
    # The verifier's own words stay on the screen (they may quote anything); Telegram gets the
    # number and the code-matched excerpt only (review 29/12).
    text = (f"{'⛔' if blocked else '⚠️'} {title}\n{message}\n\nÚltima: #{last.get('number')}"
            f"\nTrecho (citado): {last.get('excerpt', '')[:200]}")
    try:
        from app.core.agent_telegram import send_owner_buttons
        await send_owner_buttons("maia", settings.MOODLE_APPROVAL_TELEGRAM_CHAT_ID, text, [])
    except Exception:  # the bell already has it; Telegram is best effort
        logger.exception("Agent security: Telegram alert for %s not sent", agent.profile_slug)


async def status(db: AsyncSession) -> list[dict]:
    """Every agent marked now: blocked (inactive by this rule) or contaminated."""
    now = datetime.now(timezone.utc)
    ids = set((await db.scalars(select(AuditEvent.entity_id).where(
        AuditEvent.entity_type == ENTITY, AuditEvent.event_type.in_((EV_STRIKE, EV_BLOCKED)),
        AuditEvent.created_at >= now - timedelta(days=30)))).all())
    rows = []
    for agent_id in ids:
        agent = await db.get(Agent, agent_id)
        if agent is None:
            continue
        found = await strikes(db, agent_id, now)
        blocked_at = await db.scalar(select(func.max(AuditEvent.created_at)).where(
            AuditEvent.entity_type == ENTITY, AuditEvent.entity_id == agent_id, AuditEvent.event_type == EV_BLOCKED))
        reset = await db.scalar(select(func.max(AuditEvent.created_at)).where(
            AuditEvent.entity_type == ENTITY, AuditEvent.entity_id == agent_id, AuditEvent.event_type == EV_REACTIVATED))
        blocked = not agent.is_active and blocked_at is not None and (reset is None or blocked_at > reset)
        if not blocked and not _contaminated(found):
            continue
        rows.append({
            "agent_id": str(agent.id), "name": agent.name, "slug": agent.profile_slug,
            "state": "blocked" if blocked else "contaminated",
            "since": (blocked_at if blocked else (found[0].created_at if found else None)),
            "strikes": [{"id": str(e.id), "kind": (e.payload or {}).get("kind"), "why": (e.payload or {}).get("why"),
                         "number": (e.payload or {}).get("number"), "demand_id": (e.payload or {}).get("demand_id"),
                         "excerpt": (e.payload or {}).get("excerpt"), "at": e.created_at} for e in found],
        })
    rows.sort(key=lambda r: (r["state"] != "blocked", r["name"]))
    return rows


async def clear(db: AsyncSession, agent_id: uuid.UUID, *, reason: str, actor: str) -> None:
    """False positive: the counting restarts. Does not reactivate a blocked agent."""
    db.add(AuditEvent(entity_type=ENTITY, entity_id=agent_id, event_type=EV_CLEARED, actor=actor,
                      payload={"reason": reason[:1000]}))


async def reactivate(db: AsyncSession, agent: Agent, *, reason: str, actor: str) -> None:
    agent.is_active = True
    db.add(AuditEvent(entity_type=ENTITY, entity_id=agent.id, event_type=EV_REACTIVATED, actor=actor,
                      payload={"reason": reason[:1000]}))
