"""Unit tests for ForgeHub's curated Streamable HTTP MCP endpoint (/api/mcp)."""
from __future__ import annotations

import json
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes import muse_mcp
from app.core.deps import ActorPrincipal
from app.db.base import get_db


def _make_app(principal: ActorPrincipal | None = None, db: AsyncMock | None = None) -> FastAPI:
    app = FastAPI()
    app.include_router(muse_mcp.router)
    if principal is not None:
        app.dependency_overrides[muse_mcp.require_mcp_agent_credential] = lambda: principal
    app.dependency_overrides[get_db] = lambda: (db or AsyncMock())
    return app


def test_mcp_requires_agent_service_credential_and_rejects_jwt():
    client = TestClient(_make_app(principal=None))
    unauth = client.post(
        "/api/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        follow_redirects=False,
    )
    assert unauth.status_code == 401

    jwt_attempt = client.post(
        "/api/mcp",
        headers={"Authorization": "Bearer eyJhbGciOiJIUzI1NiJ9.fake.sig"},
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        follow_redirects=False,
    )
    assert jwt_attempt.status_code == 401


def test_mcp_initialize_ping_and_curated_tools_list():
    principal = ActorPrincipal(
        principal_type="agent",
        principal_id=uuid.uuid4(),
        display_name="muse",
    )
    client = TestClient(_make_app(principal))

    init = client.post(
        "/api/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        follow_redirects=False,
    )
    assert init.status_code == 200
    assert init.headers["cache-control"] == "no-store, no-cache"
    assert init.headers["x-frame-options"] == "DENY"
    assert init.json()["result"]["serverInfo"]["name"] == "ForgeHub"

    notif = client.post(
        "/api/mcp",
        json={"jsonrpc": "2.0", "method": "notifications/initialized"},
        follow_redirects=False,
    )
    assert notif.status_code == 202

    ping = client.post("/api/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "ping"})
    assert ping.status_code == 200
    assert ping.json()["result"] == {}

    listed = client.post("/api/mcp", json={"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
    assert listed.status_code == 200
    names = {t["name"] for t in listed.json()["result"]["tools"]}
    assert "list_projects" in names
    assert "send_agent_message" in names
    for forbidden in (
        "run_remote_command",
        "execute_database_query",
        "run_maintenance_script",
        "issue_agent_credential",
        "revoke_agent_credential",
    ):
        assert forbidden not in names


def test_mcp_tools_call_dispatch_and_validation():
    principal = ActorPrincipal(
        principal_type="agent",
        principal_id=uuid.uuid4(),
        display_name="muse",
    )
    db = AsyncMock()
    db.scalar = AsyncMock(side_effect=[2, 5, 3])
    result_scalars = MagicMock()
    result_scalars.scalars.return_value.all.return_value = []
    db.execute = AsyncMock(return_value=result_scalars)
    db.get = AsyncMock(return_value=SimpleNamespace(
        id=uuid.uuid4(), name="Muse", description="desc", status="active",
    ))

    def _add(obj):
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()
        if hasattr(obj, "number") and getattr(obj, "number", None) is None:
            obj.number = 42

    db.add = MagicMock(side_effect=_add)
    client = TestClient(_make_app(principal, db))

    status_resp = client.post(
        "/api/mcp",
        json={"jsonrpc": "2.0", "id": 10, "method": "tools/call", "params": {"name": "get_system_status", "arguments": {}}},
    )
    assert status_resp.status_code == 200
    payload = json.loads(status_resp.json()["result"]["content"][0]["text"])
    assert payload["counts"] == {"projects": 2, "tasks": 5, "active_agents": 3}

    pid = str(uuid.uuid4())
    for tool_name, arguments in [
        ("list_projects", {}),
        ("get_project_context", {"project_id": pid}),
        ("list_project_tasks", {"project_id": pid}),
        ("list_agents", {}),
        ("check_agent_inbox", {}),
        ("list_agent_messages", {}),
        ("send_agent_message", {"subject": "Oi", "body": "Teste MCP"}),
    ]:
        resp = client.post(
            "/api/mcp",
            json={"jsonrpc": "2.0", "id": 11, "method": "tools/call", "params": {"name": tool_name, "arguments": arguments}},
        )
        assert resp.status_code == 200
        assert resp.json()["result"]["isError"] is False


def test_mcp_rejects_unknown_method_and_unknown_tool():
    principal = ActorPrincipal(
        principal_type="agent",
        principal_id=uuid.uuid4(),
        display_name="muse",
    )
    client = TestClient(_make_app(principal))

    bad_method = client.post("/api/mcp", json={"jsonrpc": "2.0", "id": 4, "method": "nope"})
    assert bad_method.status_code == 200
    assert bad_method.json()["error"]["code"] == -32601

    bad_tool = client.post(
        "/api/mcp",
        json={"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "run_remote_command"}},
    )
    assert bad_tool.status_code == 200
    assert bad_tool.json()["error"]["code"] == -32602
