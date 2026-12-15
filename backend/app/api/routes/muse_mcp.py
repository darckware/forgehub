"""Curated Streamable HTTP MCP endpoint for external agents (Meta Muse).

Mounted at `/api/mcp` so it never collides with the ForgeHub SPA's `/mcp` page
and rides through the existing `location /api/` nginx proxy (which already has
`proxy_buffering off` and extended read timeouts). Follows Darckware
`/root/project/web-app/docs/MCP_CONNECTOR_STANDARD.md` v1.0.0:
- Exact `/api/mcp` POST handler (no 307 redirect).
- Bearer authentication via `require_mcp_agent_credential` (`agt_...` AgentServiceCredential
  only); unauthenticated requests and user JWTs always receive HTTP 401.
- Curated safe toolset ONLY: never exposes SSH/remote execution, raw SQL,
  maintenance scripts, or credential issuance/revocation over public HTTPS.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import ActorPrincipal, bearer_scheme
from app.db.base import get_db
from app.db.models.agent import Agent, AgentServiceCredential
from app.db.models.backlog import PlanningItem
from app.db.models.demand import AgentDemand
from app.db.models.governance import AuditEvent
from app.db.models.project import Project
from app.db.models.task import ProjectTask

router = APIRouter(tags=["mcp-remote"])


async def require_mcp_agent_credential(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> ActorPrincipal:
    """Strictly require an active `agt_...` AgentServiceCredential for remote MCP.

    User JWTs (including `totp_pending` and screen-access agent sessions) are
    deliberately rejected here so `/api/mcp` cannot bypass 2FA or session revocation.
    """
    if credentials is None or not credentials.credentials.startswith("agt_"):
        raise HTTPException(
            status_code=401,
            detail="Agent service credential (agt_...) required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token_hash = hashlib.sha256(credentials.credentials.encode()).hexdigest()
    credential = (await db.execute(select(AgentServiceCredential).where(
        AgentServiceCredential.token_hash == token_hash,
        AgentServiceCredential.revoked_at.is_(None),
    ))).scalar_one_or_none()
    if credential is None or (credential.expires_at and credential.expires_at <= datetime.now(timezone.utc)):
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired agent credential",
            headers={"WWW-Authenticate": "Bearer"},
        )

    agent = await db.get(Agent, credential.agent_id)
    if agent is None or not agent.is_active or agent.status != "active":
        raise HTTPException(status_code=403, detail="Agent principal is inactive")

    return ActorPrincipal(
        principal_type="agent",
        principal_id=agent.id,
        display_name=agent.name,
        credential_id=credential.id,
        credential_label=credential.label,
    )

MCP_PROTOCOL_VERSION = "2025-03-26"
MCP_SECURITY_HEADERS = {
    "Cache-Control": "no-store, no-cache",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "get_system_status",
        "description": "Returns a high-level ForgeHub status summary (active projects, tasks, and agents).",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "list_projects",
        "description": "Lists ForgeHub projects with optional status filter (planned, active, on_hold, completed, cancelled).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {"type": "string", "description": "Optional project status filter"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 50},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "get_project_context",
        "description": "Returns metadata and recent tasks for a specific ForgeHub project.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string", "description": "Project UUID"},
            },
            "required": ["project_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "list_project_tasks",
        "description": "Lists tasks inside a ForgeHub project, optionally filtered by status.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string", "description": "Project UUID"},
                "status": {"type": "string", "description": "Optional task status filter"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 50},
            },
            "required": ["project_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "list_agents",
        "description": "Lists active agents registered in ForgeHub (metadata only — never credentials).",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "check_agent_inbox",
        "description": "Checks unread ('new') messages addressed to the authenticated agent.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 20},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "list_agent_messages",
        "description": "Lists messages sent by or addressed to the authenticated agent.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "status": {"type": "string", "description": "Optional status filter (new, read, converted, archived)"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 20},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "send_agent_message",
        "description": "Submits a message/note to ForgeHub's inbox (optionally addressed to a target agent by name).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "subject": {"type": "string", "minLength": 1, "maxLength": 255},
                "body": {"type": "string", "minLength": 1, "maxLength": 16000},
                "target_agent_name": {"type": "string", "description": "Optional target agent name (e.g. 'Athos', 'Dartan')"},
            },
            "required": ["subject", "body"],
            "additionalProperties": False,
        },
    },
    {
        "name": "browser_session",
        "description": (
            "Controls an isolated incognito browser on the ForgeHub VPS, strictly gated by the "
            "administrator's Controlled Browser policy (kill-switch ON, agent explicitly authorized, "
            "and target domain allowed by policy). Supports navigation, copying, pasting, and filling forms. "
            "Actions: open, navigate, back, forward, reload, read, click, fill, paste, copy, select, press_key, submit, close."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "open", "navigate", "back", "forward", "reload", "read",
                        "click", "fill", "paste", "copy", "select", "press_key",
                        "submit", "close",
                    ],
                },
                "url": {"type": "string", "maxLength": 2048, "description": "Required for action='navigate' (must be allowed by policy)."},
                "selector": {"type": "string", "maxLength": 1000, "description": "CSS selector for click, fill, select, submit, or optional target for copy/paste/press_key."},
                "text": {"type": "string", "maxLength": 10000, "description": "Text value for fill/paste/select, or key name for press_key (Enter, Tab, Escape, etc.)."},
            },
            "required": ["action"],
            "additionalProperties": False,
        },
    },
    {
        "name": "browser_capture_to_vault",
        "description": (
            "Reads a newly created credential from the active Controlled Browser tab (via CSS selector "
            "or the browser clipboard) and submits it directly to a ForgeVault one-time capture link "
            "(https://forgevault.darckware.net/capture/fv_cap_...). Returns ONLY the resulting secretId "
            "(UUID); the plaintext value never enters the conversation."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "capture_url": {
                    "type": "string",
                    "maxLength": 2048,
                    "description": "One-time ForgeVault capture URL returned by secret.capture_link.create.",
                },
                "selector": {
                    "type": "string",
                    "maxLength": 1000,
                    "description": "Optional CSS selector containing the credential; if omitted, reads the browser clipboard and scrubs it.",
                },
            },
            "required": ["capture_url"],
            "additionalProperties": False,
        },
    },
]

_TOOL_NAMES = frozenset(t["name"] for t in TOOL_DEFINITIONS)


def _jsonrpc_ok(req_id: Any, result: Any) -> JSONResponse:
    return JSONResponse(
        {"jsonrpc": "2.0", "id": req_id, "result": result},
        headers=MCP_SECURITY_HEADERS,
    )


def _jsonrpc_err(req_id: Any, code: int, message: str, status_code: int = 200) -> JSONResponse:
    return JSONResponse(
        {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}},
        status_code=status_code,
        headers=MCP_SECURITY_HEADERS,
    )


def _tool_text(payload: Any, is_error: bool = False) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, default=str)}],
        "isError": is_error,
    }


def _parse_uuid(raw: Any, field: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(raw))
    except (ValueError, TypeError) as exc:
        raise ValueError(f"Invalid UUID for '{field}'") from exc


def _clamp_limit(raw: Any, default: int, maximum: int) -> int:
    try:
        val = int(raw) if raw is not None else default
    except (ValueError, TypeError):
        val = default
    return max(1, min(val, maximum))


async def _dispatch_tool(
    name: str,
    args: dict[str, Any],
    principal: ActorPrincipal,
    db: AsyncSession,
) -> dict[str, Any]:
    if name == "get_system_status":
        projects_total = await db.scalar(select(func.count(Project.id))) or 0
        tasks_total = await db.scalar(select(func.count(ProjectTask.id))) or 0
        agents_active = await db.scalar(select(func.count(Agent.id)).where(Agent.is_active.is_(True))) or 0
        return _tool_text({
            "service": "ForgeHub",
            "status": "ok",
            "actor": {"type": principal.principal_type, "name": principal.display_name},
            "counts": {
                "projects": int(projects_total),
                "tasks": int(tasks_total),
                "active_agents": int(agents_active),
            },
        })

    if name == "list_projects":
        limit = _clamp_limit(args.get("limit"), 50, 100)
        stmt = select(Project).order_by(Project.updated_at.desc()).limit(limit)
        if status_filter := args.get("status"):
            stmt = stmt.where(Project.status == str(status_filter))
        rows = (await db.execute(stmt)).scalars().all()
        return _tool_text([
            {
                "id": str(p.id),
                "name": p.name,
                "description": p.description,
                "status": p.status,
                "updated_at": p.updated_at.isoformat() if p.updated_at else None,
            }
            for p in rows
        ])

    if name == "get_project_context":
        project_id = _parse_uuid(args.get("project_id"), "project_id")
        project = await db.get(Project, project_id)
        if project is None:
            return _tool_text({"error": "project_not_found"}, is_error=True)
        tasks = (await db.execute(
            select(ProjectTask)
            .join(PlanningItem, ProjectTask.planning_item_id == PlanningItem.id)
            .where(PlanningItem.project_id == project_id)
            .order_by(ProjectTask.number.desc())
            .limit(30)
        )).scalars().all()
        return _tool_text({
            "id": str(project.id),
            "name": project.name,
            "description": project.description,
            "status": project.status,
            "tasks": [
                {
                    "id": str(t.id),
                    "number": t.number,
                    "title": t.title,
                    "status": t.status,
                    "priority": t.priority,
                }
                for t in tasks
            ],
        })

    if name == "list_project_tasks":
        project_id = _parse_uuid(args.get("project_id"), "project_id")
        limit = _clamp_limit(args.get("limit"), 50, 100)
        stmt = (
            select(ProjectTask)
            .join(PlanningItem, ProjectTask.planning_item_id == PlanningItem.id)
            .where(PlanningItem.project_id == project_id)
            .order_by(ProjectTask.number.desc())
            .limit(limit)
        )
        if status_filter := args.get("status"):
            stmt = stmt.where(ProjectTask.status == str(status_filter))
        tasks = (await db.execute(stmt)).scalars().all()
        return _tool_text([
            {
                "id": str(t.id),
                "number": t.number,
                "title": t.title,
                "description": t.description,
                "status": t.status,
                "priority": t.priority,
            }
            for t in tasks
        ])

    if name == "list_agents":
        agents = (await db.execute(
            select(Agent).where(Agent.is_active.is_(True)).order_by(Agent.name.asc())
        )).scalars().all()
        return _tool_text([
            {
                "id": str(a.id),
                "name": a.name,
                "role": getattr(a, "default_role", None),
                "status": a.status,
            }
            for a in agents
        ])

    if name == "check_agent_inbox":
        limit = _clamp_limit(args.get("limit"), 20, 50)
        rows = (await db.execute(
            select(AgentDemand)
            .where(
                AgentDemand.target_agent_id == principal.principal_id,
                AgentDemand.status == "new",
            )
            .order_by(AgentDemand.created_at.desc())
            .limit(limit)
        )).scalars().all()
        return _tool_text([
            {
                "id": str(m.id),
                "number": m.number,
                "subject": m.subject,
                "body": m.body,
                "status": m.status,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in rows
        ])

    if name == "list_agent_messages":
        limit = _clamp_limit(args.get("limit"), 20, 50)
        stmt = select(AgentDemand).where(
            or_(
                AgentDemand.target_agent_id == principal.principal_id,
                AgentDemand.from_agent_id == principal.principal_id,
            )
        )
        if status_filter := args.get("status"):
            stmt = stmt.where(AgentDemand.status == str(status_filter))
        rows = (await db.execute(stmt.order_by(AgentDemand.created_at.desc()).limit(limit))).scalars().all()
        return _tool_text([
            {
                "id": str(m.id),
                "number": m.number,
                "subject": m.subject,
                "body": m.body,
                "status": m.status,
                "created_at": m.created_at.isoformat() if m.created_at else None,
            }
            for m in rows
        ])

    if name == "send_agent_message":
        subject = str(args.get("subject") or "").strip()
        body = str(args.get("body") or "").strip()
        if not subject or not body:
            return _tool_text({"error": "subject_and_body_required"}, is_error=True)
        if len(subject) > 255 or len(body) > 16000:
            return _tool_text({"error": "message_too_large"}, is_error=True)

        target_agent_id: uuid.UUID | None = None
        target_name = str(args.get("target_agent_name") or "").strip()
        if target_name:
            target = (await db.execute(
                select(Agent).where(func.lower(Agent.name) == target_name.lower(), Agent.is_active.is_(True))
            )).scalar_one_or_none()
            if target is None:
                return _tool_text({"error": "target_agent_not_found"}, is_error=True)
            target_agent_id = target.id

        msg = AgentDemand(
            from_agent=principal.display_name[:50],
            subject=subject,
            body=body,
            status="new",
            origin_type="incubation",
            from_agent_id=principal.principal_id,
            target_agent_id=target_agent_id,
        )
        db.add(msg)
        await db.flush()
        db.add(AuditEvent(
            entity_type="agent_demand",
            entity_id=msg.id,
            event_type="mcp_send_agent_message",
            actor=f"{principal.principal_type}:{principal.display_name}"[:150],
            payload={"subject": subject[:120], "target_agent_name": target_name or None},
        ))
        await db.commit()
        return _tool_text({"id": str(msg.id), "number": msg.number, "status": msg.status})

    if name == "browser_session":
        from app.api.routes.controlled_browser import execute_controlled_browser_for_agent

        action = str(args.get("action") or "").strip()
        if action not in {
            "open", "navigate", "back", "forward", "reload", "read",
            "click", "fill", "paste", "copy", "select", "press_key",
            "submit", "close",
        }:
            return _tool_text({"error": "invalid_browser_action"}, is_error=True)
        result = await execute_controlled_browser_for_agent(
            db=db,
            principal=principal,
            action=action,
            url=args.get("url"),
            selector=args.get("selector"),
            text=args.get("text"),
        )
        return _tool_text(result)

    if name == "browser_capture_to_vault":
        from app.api.routes.controlled_browser import execute_controlled_browser_for_agent

        capture_url = str(args.get("capture_url") or "").strip()
        if not capture_url:
            return _tool_text({"error": "capture_url_required"}, is_error=True)
        result = await execute_controlled_browser_for_agent(
            db=db,
            principal=principal,
            action="capture_to_vault",
            selector=args.get("selector"),
            capture_url=capture_url,
        )
        return _tool_text(result)

    return _tool_text({"error": "unknown_tool"}, is_error=True)


@router.post("/api/mcp")
async def mcp_streamable_http(
    request: Request,
    principal: ActorPrincipal = Depends(require_mcp_agent_credential),
    db: AsyncSession = Depends(get_db),
):
    """Streamable HTTP MCP JSON-RPC 2.0 endpoint (no 307 redirect, Bearer-authenticated)."""
    try:
        payload = await request.json()
    except Exception:
        return _jsonrpc_err(None, -32700, "Parse error", status_code=400)

    if not isinstance(payload, dict) or payload.get("jsonrpc") != "2.0" or "method" not in payload:
        return _jsonrpc_err(payload.get("id") if isinstance(payload, dict) else None, -32600, "Invalid Request", status_code=400)

    req_id = payload.get("id")
    method = payload.get("method")
    params = payload.get("params") or {}

    if method == "notifications/initialized":
        return Response(status_code=202, headers=MCP_SECURITY_HEADERS)

    if method == "initialize":
        return _jsonrpc_ok(req_id, {
            "protocolVersion": MCP_PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "ForgeHub", "version": "1.0.0"},
        })

    if method == "ping":
        return _jsonrpc_ok(req_id, {})

    if method == "tools/list":
        return _jsonrpc_ok(req_id, {"tools": TOOL_DEFINITIONS})

    if method == "tools/call":
        tool_name = params.get("name")
        arguments = params.get("arguments") or {}
        if tool_name not in _TOOL_NAMES:
            return _jsonrpc_err(req_id, -32602, f"Unknown tool: {tool_name}")
        if not isinstance(arguments, dict):
            return _jsonrpc_err(req_id, -32602, "Tool arguments must be an object")
        try:
            result = await _dispatch_tool(tool_name, arguments, principal, db)
            return _jsonrpc_ok(req_id, result)
        except ValueError as exc:
            return _jsonrpc_ok(req_id, _tool_text({"error": str(exc)}, is_error=True))

    return _jsonrpc_err(req_id, -32601, f"Method not found: {method}")
