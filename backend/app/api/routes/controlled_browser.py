"""Admin governance API + MCP execution bridge for the Controlled Browser.

Human administrators manage:
- Global kill-switch (`enabled`, default False — fail closed)
- Explicit domain allowlist (`allowed_domains`, HTTPS public domains only)
- Explicit authorized agent allowlist (`allowed_agent_ids`)
- Active isolated sessions (inspect + force close)
- Audit trail of all controlled browser operations (never storing secrets/passwords)
"""
from __future__ import annotations

import hashlib
import ipaddress
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Literal
from urllib.parse import quote, urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.controlled_browser_blocklists import (
    parse_blocklist_entry,
    parse_blocklist_text,
    push_blocklist_snapshot_to_bridge,
    seed_default_blocklists,
    sync_blocklist_feed,
)
from app.core.deps import ActorPrincipal, get_actor_principal
from app.db.base import get_db
from app.db.models.agent import Agent
from app.db.models.controlled_browser import ControlledBrowserBlocklist, ControlledBrowserPolicy
from app.db.models.governance import AuditEvent

router = APIRouter(prefix="/api/v1/controlled-browser", tags=["controlled-browser"])

_BLOCKED_DOMAIN_SUFFIXES = (".local", ".internal", ".localhost", ".lan", ".home")
_SCOPE_RE = re.compile(r"^controlled:(?:admin:)?[0-9a-fA-F-]{36}$")


def _sanitize_audit_url(raw: str | None) -> str | None:
    if not raw:
        return None
    try:
        parts = urlsplit(raw.strip())
        if parts.scheme and parts.netloc:
            return f"{parts.scheme}://{parts.netloc}{parts.path}"[:300]
    except ValueError:
        pass
    return raw.strip().split("?", 1)[0].split("#", 1)[0][:300] or None


def _require_human_admin(principal: ActorPrincipal = Depends(get_actor_principal)) -> ActorPrincipal:
    if principal.principal_type != "user" or not principal.is_admin:
        raise HTTPException(403, "Human administrator required to manage the controlled browser")
    return principal


def normalize_and_validate_domain(raw: str) -> str:
    value = (raw or "").strip().lower()
    if value.startswith(("https://", "http://")):
        value = (urlsplit(value).hostname or "").strip().lower()
    value = value.rstrip(".")
    if not value or "." not in value or " " in value or "/" in value or ":" in value:
        raise HTTPException(422, f"Invalid domain: '{raw}'")
    if value == "localhost" or value.endswith(_BLOCKED_DOMAIN_SUFFIXES):
        raise HTTPException(422, f"Internal/local domains are not permitted: '{value}'")
    if value == "darckware.net" or value.endswith(".darckware.net"):
        raise HTTPException(422, f"Internal Darckware platform domain cannot be added to agent allowlist: '{value}'")
    try:
        ipaddress.ip_address(value)
    except ValueError:
        pass
    else:
        raise HTTPException(422, f"Raw IP addresses are not permitted: '{value}'")
    return value


def normalize_and_validate_blocklist_entry(raw: str) -> str:
    """Validate a manual blocklist entry: accepts any valid domain, IP, or CIDR (including internal/Darckware)."""
    dom, ip_val = parse_blocklist_entry(raw)
    if dom:
        return dom
    if ip_val:
        return ip_val
    raise HTTPException(422, f"Invalid blocklist domain or IP/CIDR: '{raw}'")


async def _list_available_agents(db: AsyncSession) -> list[dict[str, str]]:
    agents = (
        await db.execute(
            select(Agent).where(Agent.is_active == True).order_by(Agent.name)  # noqa: E712
        )
    ).scalars().all()
    return [
        {
            "id": str(a.id),
            "name": a.name,
            "role": a.default_role or a.agent_type or "agent",
            "status": a.status,
        }
        for a in agents
    ]


def _serialize_blocklist(row: ControlledBrowserBlocklist) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "slug": row.slug,
        "name": row.name,
        "category": row.category,
        "source_type": row.source_type,
        "source_url": row.source_url,
        "enabled": row.enabled,
        "domains_count": row.domains_count,
        "ips_count": row.ips_count,
        "last_synced_at": row.last_synced_at.isoformat() if row.last_synced_at else None,
        "last_error": row.last_error,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


async def get_or_create_policy(db: AsyncSession) -> ControlledBrowserPolicy:
    policy = await db.get(ControlledBrowserPolicy, 1)
    if policy is None:
        policy = ControlledBrowserPolicy(
            id=1,
            enabled=False,
            policy_mode="allowlist",
            allowed_domains=[],
            blocked_domains=[],
            allowed_agent_ids=[],
            session_ttl_seconds=1800,
        )
        db.add(policy)
        await db.commit()
        await db.refresh(policy)
    return policy


class ControlledBrowserPolicyUpdate(BaseModel):
    enabled: bool
    policy_mode: Literal["allowlist", "blocklist"] = "allowlist"
    allowed_domains: list[str] = Field(default_factory=list, max_length=100)
    blocked_domains: list[str] = Field(default_factory=list, max_length=200)
    allowed_agent_ids: list[str] = Field(default_factory=list, max_length=100)
    session_ttl_seconds: int = Field(default=1800, ge=60, le=3600)
    blocklist_auto_update: bool | None = None
    blocklist_update_interval_hours: int | None = Field(default=None, ge=1, le=168)


@router.get("/policy")
async def get_controlled_browser_policy(
    _principal: ActorPrincipal = Depends(_require_human_admin),
    db: AsyncSession = Depends(get_db),
):
    policy = await get_or_create_policy(db)
    available_agents = await _list_available_agents(db)
    return {
        "enabled": policy.enabled,
        "policy_mode": policy.policy_mode or "allowlist",
        "allowed_domains": list(policy.allowed_domains or []),
        "blocked_domains": list(policy.blocked_domains or []),
        "allowed_agent_ids": list(policy.allowed_agent_ids or []),
        "session_ttl_seconds": policy.session_ttl_seconds,
        "blocklist_auto_update": bool(policy.blocklist_auto_update),
        "blocklist_update_interval_hours": int(policy.blocklist_update_interval_hours or 12),
        "updated_by": policy.updated_by,
        "updated_at": policy.updated_at.isoformat() if policy.updated_at else None,
        "available_agents": available_agents,
    }


@router.put("/policy")
async def update_controlled_browser_policy(
    payload: ControlledBrowserPolicyUpdate,
    principal: ActorPrincipal = Depends(_require_human_admin),
    db: AsyncSession = Depends(get_db),
):
    domains = sorted({normalize_and_validate_domain(d) for d in payload.allowed_domains if d.strip()})
    blocked = sorted({normalize_and_validate_blocklist_entry(d) for d in payload.blocked_domains if d.strip()})

    valid_agent_ids: list[str] = []
    for raw_id in payload.allowed_agent_ids:
        try:
            uid = uuid.UUID(str(raw_id).strip())
        except ValueError:
            raise HTTPException(422, f"Invalid agent UUID: '{raw_id}'") from None
        agent = await db.get(Agent, uid)
        if agent is None:
            raise HTTPException(404, f"Agent not found: '{uid}'")
        valid_agent_ids.append(str(uid))
    valid_agent_ids = sorted(set(valid_agent_ids))

    policy = await get_or_create_policy(db)
    was_enabled = policy.enabled
    policy.enabled = payload.enabled
    policy.policy_mode = payload.policy_mode
    policy.allowed_domains = domains
    policy.blocked_domains = blocked
    policy.allowed_agent_ids = valid_agent_ids
    policy.session_ttl_seconds = payload.session_ttl_seconds
    if payload.blocklist_auto_update is not None:
        policy.blocklist_auto_update = payload.blocklist_auto_update
    if payload.blocklist_update_interval_hours is not None:
        policy.blocklist_update_interval_hours = payload.blocklist_update_interval_hours
    policy.updated_by = principal.display_name
    policy.updated_at = datetime.now(timezone.utc)

    # If kill-switch turned OFF, proactively close any active incognito sessions.
    if was_enabled and not policy.enabled:
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                sess_resp = await client.get(
                    f"{settings.CHAT_BRIDGE_URL}/v1/controlled-browser/sessions",
                    headers={"X-Bridge-Token": settings.CHAT_BRIDGE_TOKEN},
                )
                if sess_resp.status_code == 200:
                    for item in sess_resp.json().get("sessions", []):
                        sc = str(item.get("scope") or "")
                        if _SCOPE_RE.match(sc):
                            await client.post(
                                f"{settings.CHAT_BRIDGE_URL}/v1/controlled-browser/sessions/{quote(sc, safe='')}/close",
                                headers={"X-Bridge-Token": settings.CHAT_BRIDGE_TOKEN},
                            )
        except Exception:
            pass

    db.add(
        AuditEvent(
            entity_type="controlled_browser_policy",
            entity_id=uuid.uuid5(uuid.NAMESPACE_DNS, "forgehub.controlled_browser_policy"),
            event_type="policy_updated",
            actor=f"user:{principal.display_name}"[:150],
            payload={
                "enabled": policy.enabled,
                "policy_mode": policy.policy_mode,
                "allowed_domains": domains,
                "blocked_domains": blocked,
                "allowed_agent_ids": valid_agent_ids,
                "session_ttl_seconds": policy.session_ttl_seconds,
            },
        )
    )
    await db.commit()
    await db.refresh(policy)
    await push_blocklist_snapshot_to_bridge(db)
    available_agents = await _list_available_agents(db)

    return {
        "enabled": policy.enabled,
        "policy_mode": policy.policy_mode,
        "allowed_domains": list(policy.allowed_domains or []),
        "blocked_domains": list(policy.blocked_domains or []),
        "allowed_agent_ids": list(policy.allowed_agent_ids or []),
        "session_ttl_seconds": policy.session_ttl_seconds,
        "blocklist_auto_update": bool(policy.blocklist_auto_update),
        "blocklist_update_interval_hours": int(policy.blocklist_update_interval_hours or 12),
        "updated_by": policy.updated_by,
        "updated_at": policy.updated_at.isoformat() if policy.updated_at else None,
        "available_agents": available_agents,
    }


# ---------------------------------------------------------------------------
# Blocklist Feeds & Custom .txt Lists
# ---------------------------------------------------------------------------


class BlocklistUploadRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=5_000_000)


class BlocklistPatchRequest(BaseModel):
    enabled: bool | None = None
    name: str | None = Field(default=None, min_length=1, max_length=200)


@router.get("/blocklists")
async def list_controlled_browser_blocklists(
    _principal: ActorPrincipal = Depends(_require_human_admin),
    db: AsyncSession = Depends(get_db),
):
    rows = await seed_default_blocklists(db)
    policy = await get_or_create_policy(db)
    total_domains = sum(r.domains_count for r in rows if r.enabled)
    total_ips = sum(r.ips_count for r in rows if r.enabled)
    active_lists = sum(1 for r in rows if r.enabled)
    return {
        "blocklists": [_serialize_blocklist(r) for r in rows],
        "auto_update": bool(policy.blocklist_auto_update),
        "update_interval_hours": int(policy.blocklist_update_interval_hours or 12),
        "active_lists_count": active_lists,
        "total_domains_count": total_domains,
        "total_ips_count": total_ips,
    }


@router.post("/blocklists/upload")
async def upload_custom_blocklist(
    payload: BlocklistUploadRequest,
    principal: ActorPrincipal = Depends(_require_human_admin),
    db: AsyncSession = Depends(get_db),
):
    domains, ip_cidrs = parse_blocklist_text(payload.content)
    if not domains and not ip_cidrs:
        raise HTTPException(422, "Nenhum domínio ou IP/CIDR válido encontrado no arquivo .txt.")
    clean_name = payload.name.strip()
    base_slug = re.sub(r"[^a-z0-9]+", "-", clean_name.lower()).strip("-") or "custom-list"
    slug = f"custom-{base_slug[:80]}-{uuid.uuid4().hex[:6]}"
    category = "domains" if domains and not ip_cidrs else "ips" if ip_cidrs and not domains else "mixed"
    row = ControlledBrowserBlocklist(
        id=uuid.uuid4(),
        slug=slug,
        name=clean_name,
        category=category,
        source_type="custom_txt",
        source_url=None,
        enabled=True,
        domains=domains,
        ip_cidrs=ip_cidrs,
        domains_count=len(domains),
        ips_count=len(ip_cidrs),
        last_synced_at=datetime.now(timezone.utc),
        last_error=None,
    )
    db.add(row)
    db.add(
        AuditEvent(
            entity_type="controlled_browser_policy",
            entity_id=row.id,
            event_type="blocklist_uploaded",
            actor=f"user:{principal.display_name}"[:150],
            payload={"name": clean_name, "domains_count": len(domains), "ips_count": len(ip_cidrs)},
        )
    )
    await db.commit()
    await db.refresh(row)
    bridge_sync = await push_blocklist_snapshot_to_bridge(db)
    return {"blocklist": _serialize_blocklist(row), "bridge_sync": bridge_sync}


class CustomBlocklistFeedRequest(BaseModel):
    name: str = Field(default="", max_length=120)
    url: str = Field(min_length=8, max_length=2048)


def _validate_public_feed_url(raw_url: str) -> str:
    import ipaddress
    import socket
    from urllib.parse import urlparse

    url = (raw_url or "").strip()
    parsed = urlparse(url)
    host = (parsed.hostname or "").strip().lower()
    if parsed.scheme not in {"https", "http"} or not host or "." not in host:
        raise HTTPException(400, "Informe uma URL pública válida (https://... ou http://...).")
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except OSError:
        raise HTTPException(400, f"Não foi possível resolver o domínio do feed: {host}") from None
    for info in infos:
        ip_str = info[4][0]
        addr = ipaddress.ip_address(ip_str)
        if getattr(addr, "ipv4_mapped", None) is not None:
            addr = addr.ipv4_mapped
        if not addr.is_global:
            raise HTTPException(400, "URL do feed bloqueada: endereço privado ou interno não é permitido.")
    return url


@router.post("/blocklists/feed", status_code=201)
async def add_custom_blocklist_feed(
    payload: CustomBlocklistFeedRequest,
    principal: ActorPrincipal = Depends(_require_human_admin),
    db: AsyncSession = Depends(get_db),
):
    from urllib.parse import urlparse

    clean_url = _validate_public_feed_url(payload.url)
    parsed = urlparse(clean_url)
    clean_name = (payload.name or "").strip() or (parsed.hostname or "Feed personalizado")
    base_slug = re.sub(r"[^a-z0-9]+", "-", clean_name.lower()).strip("-") or "custom-feed"
    slug = f"custom-feed-{base_slug[:70]}-{uuid.uuid4().hex[:6]}"
    row = ControlledBrowserBlocklist(
        id=uuid.uuid4(),
        slug=slug,
        name=clean_name[:120],
        category="mixed",
        source_type="custom_feed",
        source_url=clean_url,
        enabled=True,
        domains=[],
        ip_cidrs=[],
        domains_count=0,
        ips_count=0,
    )
    db.add(row)
    await db.flush()
    row = await sync_blocklist_feed(db, row)
    if row.last_error:
        await db.rollback()
        raise HTTPException(400, f"Não foi possível baixar o feed: {row.last_error}")
    if row.domains_count == 0 and row.ips_count == 0:
        await db.rollback()
        raise HTTPException(400, "O link não retornou nenhum domínio, IP ou CIDR válido.")
    row.category = (
        "domains" if row.domains_count > 0 and row.ips_count == 0
        else "ips" if row.ips_count > 0 and row.domains_count == 0
        else "mixed"
    )
    db.add(
        AuditEvent(
            entity_type="controlled_browser_policy",
            entity_id=row.id,
            event_type="blocklist_feed_added",
            actor=f"user:{principal.display_name}"[:150],
            payload={
                "name": clean_name,
                "url": clean_url,
                "domains_count": row.domains_count,
                "ips_count": row.ips_count,
            },
        )
    )
    await db.commit()
    await db.refresh(row)
    bridge_sync = await push_blocklist_snapshot_to_bridge(db)
    return {"blocklist": _serialize_blocklist(row), "bridge_sync": bridge_sync}


@router.patch("/blocklists/{blocklist_id}")
async def update_controlled_browser_blocklist(
    blocklist_id: uuid.UUID,
    payload: BlocklistPatchRequest,
    principal: ActorPrincipal = Depends(_require_human_admin),
    db: AsyncSession = Depends(get_db),
):
    row = await db.get(ControlledBrowserBlocklist, blocklist_id)
    if row is None:
        raise HTTPException(404, "Lista negra não encontrada.")
    if payload.enabled is not None:
        row.enabled = payload.enabled
    if payload.name is not None:
        row.name = payload.name.strip()
    db.add(
        AuditEvent(
            entity_type="controlled_browser_policy",
            entity_id=row.id,
            event_type="blocklist_updated",
            actor=f"user:{principal.display_name}"[:150],
            payload={"slug": row.slug, "enabled": row.enabled, "name": row.name},
        )
    )
    await db.commit()
    await db.refresh(row)
    bridge_sync = await push_blocklist_snapshot_to_bridge(db)
    return {"blocklist": _serialize_blocklist(row), "bridge_sync": bridge_sync}


@router.post("/blocklists/sync-all")
async def sync_all_controlled_browser_blocklists(
    principal: ActorPrincipal = Depends(_require_human_admin),
    db: AsyncSession = Depends(get_db),
):
    rows = await seed_default_blocklists(db)
    synced_rows: list[ControlledBrowserBlocklist] = []
    for row in rows:
        if row.source_type in ("feed", "custom_feed") and row.enabled:
            synced_rows.append(await sync_blocklist_feed(db, row))
        else:
            synced_rows.append(row)
    bridge_sync = await push_blocklist_snapshot_to_bridge(db)
    db.add(
        AuditEvent(
            entity_type="controlled_browser_policy",
            entity_id=uuid.uuid5(uuid.NAMESPACE_DNS, "forgehub.controlled_browser_policy"),
            event_type="blocklists_synced_all",
            actor=f"user:{principal.display_name}"[:150],
            payload=bridge_sync,
        )
    )
    await db.commit()
    return {
        "blocklists": [_serialize_blocklist(r) for r in synced_rows],
        "bridge_sync": bridge_sync,
    }


@router.post("/blocklists/{blocklist_id}/sync")
async def sync_single_controlled_browser_blocklist(
    blocklist_id: uuid.UUID,
    principal: ActorPrincipal = Depends(_require_human_admin),
    db: AsyncSession = Depends(get_db),
):
    row = await db.get(ControlledBrowserBlocklist, blocklist_id)
    if row is None:
        raise HTTPException(404, "Lista negra não encontrada.")
    if row.source_type not in ("feed", "custom_feed"):
        raise HTTPException(400, "Apenas feeds remotos suportam sincronização.")
    row = await sync_blocklist_feed(db, row)
    bridge_sync = await push_blocklist_snapshot_to_bridge(db)
    db.add(
        AuditEvent(
            entity_type="controlled_browser_policy",
            entity_id=row.id,
            event_type="blocklist_synced",
            actor=f"user:{principal.display_name}"[:150],
            payload={"slug": row.slug, "domains_count": row.domains_count, "ips_count": row.ips_count, "error": row.last_error},
        )
    )
    await db.commit()
    return {"blocklist": _serialize_blocklist(row), "bridge_sync": bridge_sync}


@router.delete("/blocklists/{blocklist_id}", status_code=204)
async def delete_controlled_browser_blocklist(
    blocklist_id: uuid.UUID,
    principal: ActorPrincipal = Depends(_require_human_admin),
    db: AsyncSession = Depends(get_db),
):
    row = await db.get(ControlledBrowserBlocklist, blocklist_id)
    if row is None:
        raise HTTPException(404, "Lista negra não encontrada.")
    if row.source_type == "feed":
        raise HTTPException(400, "Feeds do catálogo não podem ser excluídos — desative o feed se não quiser usá-lo.")
    db.add(
        AuditEvent(
            entity_type="controlled_browser_policy",
            entity_id=row.id,
            event_type="blocklist_deleted",
            actor=f"user:{principal.display_name}"[:150],
            payload={"slug": row.slug, "name": row.name},
        )
    )
    await db.delete(row)
    await db.commit()
    await push_blocklist_snapshot_to_bridge(db)


@router.get("/sessions")
async def list_controlled_browser_sessions(
    _principal: ActorPrincipal = Depends(_require_human_admin),
):
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(
                f"{settings.CHAT_BRIDGE_URL}/v1/controlled-browser/sessions",
                headers={"X-Bridge-Token": settings.CHAT_BRIDGE_TOKEN},
            )
            if resp.status_code == 404:
                return {"sessions": [], "bridge_available": False}
            resp.raise_for_status()
            data = resp.json()
            sessions = data.get("sessions", [])
            for session in sessions:
                session["interactive"] = session["scope"] == f"controlled:admin:{_principal.principal_id}"
            return {"sessions": sessions, "bridge_available": True}
    except Exception:
        return {"sessions": [], "bridge_available": False}


class AdminOpenSessionRequest(BaseModel):
    url: str = Field(default="", max_length=2048)


class AdminNavigateRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2048)


def _validate_admin_session_url(raw_url: str) -> str:
    cleaned = (raw_url or "").strip()
    if not cleaned:
        raise HTTPException(
            400,
            "Informe um link/URL para iniciar a sessão (ex.: https://google.com).",
        )
    if not cleaned.startswith(("http://", "https://")):
        cleaned = f"https://{cleaned}"
    from urllib.parse import urlparse
    parsed = urlparse(cleaned)
    host = (parsed.hostname or "").strip()
    if parsed.scheme not in {"http", "https"} or not host or ("." not in host and host != "localhost"):
        raise HTTPException(
            400,
            "Link inválido. Informe uma URL válida (ex.: https://google.com).",
        )
    return cleaned


@router.post("/sessions/open")
async def admin_open_preview_session(
    payload: AdminOpenSessionRequest | None = None,
    principal: ActorPrincipal = Depends(_require_human_admin),
    db: AsyncSession = Depends(get_db),
):
    target_url = _validate_admin_session_url(payload.url if payload else "")
    scope = f"controlled:admin:{principal.principal_id}"
    data = await _navigate_preview(scope, target_url, principal, db)
    return {"scope": scope, **data}


async def _navigate_preview(scope: str, url: str, principal: ActorPrincipal, db: AsyncSession):
    if scope != f"controlled:admin:{principal.principal_id}":
        raise HTTPException(403, "Controle disponível apenas na sua própria sessão.")
    from app.db.models.user import User
    lang = await db.scalar(select(User.ui_language).where(User.id == principal.principal_id))
    locale = lang if lang in ("en", "es") else "pt-BR"
    if url.rstrip("/") in ("https://google.com", "https://www.google.com"):
        url = url.rstrip("/") + "/?hl=" + locale
    policy = await get_or_create_policy(db)
    mode = policy.policy_mode or "allowlist"
    if mode == "allowlist" and not policy.allowed_domains:
        raise HTTPException(400, "Adicione um domínio autorizado em Configurações antes de navegar.")
    command = {
        "scope": scope,
        "agent_name": f"Admin ({principal.display_name})",
        "locale": locale,
        "policy_mode": mode,
        "allowed_hosts": list(policy.allowed_domains or []),
        "blocked_hosts": list(policy.blocked_domains or []),
        "ttl_seconds": policy.session_ttl_seconds,
    }

    async def send(client: httpx.AsyncClient, action: str, **params):
        response = await client.post(
            f"{settings.CHAT_BRIDGE_URL}/v1/controlled-browser/command",
            headers={"X-Bridge-Token": settings.CHAT_BRIDGE_TOKEN},
            json={**command, "action": action, **params},
        )
        if response.status_code >= 400:
            if response.status_code == 409 and "capacity reached" in response.text:
                raise HTTPException(409, "Limite de sessões atingido. Encerre uma sessão e tente novamente.")
            if response.status_code == 409 and "session missing" in response.text:
                raise HTTPException(409, "Sessão indisponível ou expirada. Atualize a lista de sessões.")
            messages = {
                403: "A política de navegação não permite acessar este endereço.",
                422: "Informe um endereço HTTPS público válido, sem credenciais.",
            }
            raise HTTPException(response.status_code, messages.get(
                response.status_code, "Não foi possível concluir a operação no navegador controlado."))
        return response.json()

    try:
        async with httpx.AsyncClient(timeout=30) as client:
            # The bridge reuses a live session without extending its TTL.
            # Never create sessions on behalf of an agent or another admin.
            if scope == f"controlled:admin:{principal.principal_id}":
                await send(client, "open", url=url)
            return await send(client, "navigate", url=url)
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "Falha na comunicação com o navegador controlado.") from None


@router.post("/sessions/{scope:path}/input")
async def interact_preview(scope: str, request: Request,
                           principal: ActorPrincipal = Depends(_require_human_admin),
                           db: AsyncSession = Depends(get_db)):
    if scope != f"controlled:admin:{principal.principal_id}":
        raise HTTPException(403, "Controle disponível apenas na sua própria sessão.")
    policy = await get_or_create_policy(db)
    if not policy.enabled:
        raise HTTPException(403, "Navegador controlado desativado.")
    try:
        raw = await request.body()
        if len(raw) > 65536:
            raise HTTPException(413, "Entrada muito longa.")
        data = await request.json()
        if not isinstance(data, dict):
            raise ValueError()
    except ValueError:
        raise HTTPException(422, "Entrada inválida.") from None
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post(
                f"{settings.CHAT_BRIDGE_URL}/v1/controlled-browser/input",
                headers={"X-Bridge-Token": settings.CHAT_BRIDGE_TOKEN},
                json={"scope": scope, "document": data.get("document"), "event": data.get("event"),
                      "allowed_hosts": policy.allowed_domains or [], "blocked_hosts": policy.blocked_domains or [],
                      "policy_mode": policy.policy_mode or "allowlist"},
            )
            if response.is_error:
                raise HTTPException(response.status_code, {
                    403: "Domínio não autorizado. Confira o endereço atual na política de navegação.",
                    409: "A página ou o campo mudou. Atualize a imagem e clique novamente.",
                }.get(response.status_code, "Não foi possível enviar a entrada."))
            result = response.json()
            return {"focus": result.get("focus"), "selection": result.get("selection")}
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "Falha na comunicação com o navegador.") from None


@router.get("/sessions/{scope:path}/screenshot")
async def get_controlled_browser_screenshot(
    scope: str,
    _principal: ActorPrincipal = Depends(_require_human_admin),
):
    clean_scope = scope.strip()
    if not _SCOPE_RE.match(clean_scope):
        raise HTTPException(422, "Invalid session scope")
    try:
        encoded_scope = quote(clean_scope, safe="")
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(
                f"{settings.CHAT_BRIDGE_URL}/v1/controlled-browser/sessions/{encoded_scope}/screenshot",
                headers={"X-Bridge-Token": settings.CHAT_BRIDGE_TOKEN},
            )
            if resp.status_code == 404:
                raise HTTPException(404, "Sessão não encontrada ou encerrada.")
            resp.raise_for_status()
            return resp.json()
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(502, "Erro ao capturar tela do navegador controlado.") from None


@router.post("/sessions/{scope:path}/navigate")
async def admin_navigate_controlled_browser(
    scope: str,
    payload: AdminNavigateRequest,
    principal: ActorPrincipal = Depends(_require_human_admin),
    db: AsyncSession = Depends(get_db),
):
    clean_scope = scope.strip()
    if not _SCOPE_RE.match(clean_scope):
        raise HTTPException(422, "Invalid session scope")
    return await _navigate_preview(clean_scope, _validate_admin_session_url(payload.url), principal, db)


@router.post("/sessions/{scope:path}/close")
async def force_close_controlled_browser_session(
    scope: str,
    principal: ActorPrincipal = Depends(_require_human_admin),
    db: AsyncSession = Depends(get_db),
):
    clean_scope = scope.strip()
    if not _SCOPE_RE.match(clean_scope):
        raise HTTPException(422, "Invalid session scope")
    try:
        encoded_scope = quote(clean_scope, safe="")
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(
                f"{settings.CHAT_BRIDGE_URL}/v1/controlled-browser/sessions/{encoded_scope}/close",
                headers={"X-Bridge-Token": settings.CHAT_BRIDGE_TOKEN},
            )
            resp.raise_for_status()
            result = resp.json()
    except httpx.HTTPError:
        raise HTTPException(502, "Could not reach browser bridge to close session") from None

    db.add(
        AuditEvent(
            entity_type="controlled_browser",
            entity_id=uuid.uuid4(),
            event_type="force_closed_by_admin",
            actor=f"user:{principal.display_name}"[:150],
            payload={"scope": clean_scope},
        )
    )
    await db.commit()
    return result


@router.get("/audit")
async def list_controlled_browser_audit(
    limit: int = 50,
    _principal: ActorPrincipal = Depends(_require_human_admin),
    db: AsyncSession = Depends(get_db),
):
    clamped = max(1, min(limit, 200))
    rows = (
        await db.execute(
            select(AuditEvent)
            .where(AuditEvent.entity_type.in_(("controlled_browser", "controlled_browser_policy")))
            .order_by(desc(AuditEvent.created_at))
            .limit(clamped)
        )
    ).scalars().all()
    return {
        "events": [
            {
                "id": str(e.id),
                "entity_type": e.entity_type,
                "event_type": e.event_type,
                "actor": e.actor,
                "payload": e.payload,
                "created_at": e.created_at.isoformat() if e.created_at else None,
            }
            for e in rows
        ]
    }


async def execute_controlled_browser_for_agent(
    *,
    db: AsyncSession,
    principal: ActorPrincipal,
    action: str,
    url: str | None = None,
    selector: str | None = None,
    text: str | None = None,
    capture_url: str | None = None,
) -> dict[str, Any]:
    """Enforce ControlledBrowserPolicy (fail-closed) and forward command to host-bridge."""
    if principal.principal_type != "agent":
        raise ValueError("Controlled browser MCP tools require an agent credential")

    policy = await get_or_create_policy(db)
    scope = f"controlled:{principal.principal_id}"

    mode = policy.policy_mode or "allowlist"
    # Always allow 'close' so an agent can cleanly tear down even if policy was toggled off.
    if action != "close":
        if not policy.enabled:
            raise ValueError("Controlled browser is disabled by administrator (kill-switch OFF)")
        if str(principal.principal_id) not in set(policy.allowed_agent_ids or []):
            raise ValueError(f"Agent '{principal.display_name}' is not authorized for the controlled browser")
        if mode == "allowlist" and not (policy.allowed_domains or []):
            raise ValueError("Controlled browser has no allowed domains configured")

    audit_payload: dict[str, Any] = {
        "scope": scope,
        "action": action,
        "url": _sanitize_audit_url(url),
        "selector": (selector or "")[:120] or None,
        # NEVER log fill text or raw capture_url token!
        "has_text": bool(text),
        "capture_url_hash": hashlib.sha256(capture_url.encode()).hexdigest()[:16] if capture_url else None,
    }
    event_id = uuid.uuid4()

    try:
        async with httpx.AsyncClient(timeout=45) as client:
            resp = await client.post(
                f"{settings.CHAT_BRIDGE_URL}/v1/controlled-browser/command",
                headers={"X-Bridge-Token": settings.CHAT_BRIDGE_TOKEN},
                json={
                    "scope": scope,
                    "agent_name": principal.display_name,
                    "action": action,
                    "policy_mode": mode,
                    "allowed_hosts": list(policy.allowed_domains or []),
                    "blocked_hosts": list(policy.blocked_domains or []),
                    "url": url,
                    "selector": selector,
                    "text": text,
                    "capture_url": capture_url,
                    "ttl_seconds": policy.session_ttl_seconds,
                },
            )
        if resp.status_code >= 400:
            detail = ""
            try:
                body = resp.json()
                detail = str(body.get("detail") or body.get("message") or resp.status_code)
            except Exception:
                detail = str(resp.status_code)
            db.add(
                AuditEvent(
                    entity_type="controlled_browser",
                    entity_id=event_id,
                    event_type=f"{action}_refused",
                    actor=f"agent:{principal.display_name}"[:150],
                    payload={**audit_payload, "status_code": resp.status_code, "detail": detail[:200]},
                )
            )
            await db.commit()
            raise ValueError(detail)

        result = resp.json()
    except ValueError:
        raise
    except Exception:
        db.add(
            AuditEvent(
                entity_type="controlled_browser",
                entity_id=event_id,
                event_type=f"{action}_error",
                actor=f"agent:{principal.display_name}"[:150],
                payload=audit_payload,
            )
        )
        await db.commit()
        raise ValueError("Controlled browser bridge is unreachable") from None

    # Audit success (never logging page content or credentials)
    result_summary = {
        "secretId": result.get("secretId"),
        "secretName": result.get("secretName"),
        "url": _sanitize_audit_url(result.get("url") or (result.get("page") or {}).get("url")),
    }
    db.add(
        AuditEvent(
            entity_type="controlled_browser",
            entity_id=event_id,
            event_type=f"{action}_ok",
            actor=f"agent:{principal.display_name}"[:150],
            payload={**audit_payload, **{k: v for k, v in result_summary.items() if v is not None}},
        )
    )
    await db.commit()
    return result
