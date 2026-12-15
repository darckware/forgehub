"""Regression tests for controlled browser open session validation and bridge schema."""
import importlib.util
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4
from pathlib import Path

import pytest
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient

from app.main import app


def test_host_bridge_controlled_browser_uses_json_body_not_query_param(tmp_path, monkeypatch):
    """ControlledCommand and BlocklistSyncPayload must resolve as JSON bodies, not query params."""
    bridge_dir = Path(__file__).resolve().parents[3] / "host-bridge"
    monkeypatch.syspath_prepend(str(bridge_dir))
    bridge_file = bridge_dir / "controlled_browser.py"
    spec = importlib.util.spec_from_file_location("controlled_browser_bridge_test", bridge_file)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    monkeypatch.setitem(sys.modules, spec.name, mod)
    spec.loader.exec_module(mod)

    bridge_app = FastAPI()

    async def noop_launch():
        return None

    async def noop_cdp(*_args, **_kwargs):
        return {}

    mod.register_controlled_browser(
        bridge_app,
        check_token=lambda _tok: None,
        launch=noop_launch,
        cdp=noop_cdp,
        path=tmp_path / "sessions.db",
    )

    schema = bridge_app.openapi()
    cmd_op = schema["paths"]["/v1/controlled-browser/command"]["post"]
    sync_op = schema["paths"]["/v1/controlled-browser/blocklists/sync"]["post"]

    assert "requestBody" in cmd_op
    assert not any(p.get("name") == "payload" and p.get("in") == "query" for p in cmd_op.get("parameters", []))
    assert "requestBody" in sync_op
    assert not any(p.get("name") == "payload" and p.get("in") == "query" for p in sync_op.get("parameters", []))


@pytest.mark.asyncio
async def test_open_controlled_browser_session_requires_valid_url(admin_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r_empty = await client.post(
            "/api/v1/controlled-browser/sessions/open",
            headers=admin_headers,
            json={},
        )
        assert r_empty.status_code == 400
        assert "link" in r_empty.json()["detail"].lower() or "url" in r_empty.json()["detail"].lower()

        r_invalid = await client.post(
            "/api/v1/controlled-browser/sessions/open",
            headers=admin_headers,
            json={"url": "not-a-valid-host"},
        )
        assert r_invalid.status_code == 400


@pytest.mark.asyncio
async def test_admin_session_lifecycle(tmp_path, monkeypatch):
    from app.api.routes import controlled_browser as routes
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[3] / "host-bridge"))
    import controlled_browser as bridge

    calls = []

    async def cdp(target, method, params):
        calls.append(method)
        return {"browserContextId": "ctx", "targetId": "tab", "frameId": "frame"}

    local = FastAPI()
    bridge.register_controlled_browser(local, lambda _: None, AsyncMock(), cdp, tmp_path / "test.db")
    monkeypatch.setattr(routes.httpx, "AsyncClient", lambda **kw: AsyncClient(
        transport=ASGITransport(app=local), base_url="http://bridge"))
    policy = SimpleNamespace(policy_mode="allowlist", allowed_domains=["1.1.1.1"],
                             blocked_domains=[], session_ttl_seconds=600)
    monkeypatch.setattr(routes, "get_or_create_policy", AsyncMock(return_value=policy))
    admin = SimpleNamespace(principal_id=uuid4(), display_name="Test")
    scope = f"controlled:admin:{admin.principal_id}"
    database = SimpleNamespace(scalar=AsyncMock(return_value="pt-BR"))
    with pytest.raises(HTTPException) as blocked:
        await routes.admin_open_preview_session(
            routes.AdminOpenSessionRequest(url="https://example.org"), admin, database)
    assert blocked.value.status_code == 403
    assert calls == []
    url = "https://1.1.1.1/"
    result = await routes.admin_open_preview_session(routes.AdminOpenSessionRequest(url=url), admin, database)
    assert result["scope"] == scope and result["url"] == url
    assert calls == ["Target.createBrowserContext", "Target.createTarget", "Page.navigate"]
    nav = routes.AdminNavigateRequest(url=url)
    await routes.admin_navigate_controlled_browser(scope, nav, admin, database)
    assert calls.count("Target.createTarget") == 1
    broker = bridge.ControlledBrowserBroker(tmp_path / "test.db", cdp)
    with broker.connect() as db:
        db.execute("UPDATE controlled_sessions SET expires=0 WHERE scope=?", (scope,))
    await routes.admin_navigate_controlled_browser(scope, nav, admin, database)
    assert calls.count("Target.createTarget") == 2
    assert calls[-4:] == ["Target.disposeBrowserContext", "Target.createBrowserContext",
                          "Target.createTarget", "Page.navigate"]
    with pytest.raises(HTTPException) as expired:
        await routes.admin_navigate_controlled_browser(f"controlled:{uuid4()}", nav, admin, database)
    assert expired.value.status_code == 403
    with pytest.raises(HTTPException) as denied:
        await routes.admin_navigate_controlled_browser(
            scope, routes.AdminNavigateRequest(url="https://example.org"), admin, database)
    assert denied.value.status_code == 403
    assert calls.count("Target.createTarget") == 2 and calls.count("Page.navigate") == 3

    with pytest.raises(HTTPException) as foreign:
        await routes.interact_preview(f"controlled:admin:{uuid4()}", None, admin, database)
    assert foreign.value.status_code == 403
    policy.enabled = False
    with pytest.raises(HTTPException) as disabled:
        await routes.interact_preview(scope, None, admin, database)
    assert disabled.value.status_code == 403
    policy.enabled = True
    policy.allowed_domains = ["google.com"]
    monkeypatch.setattr(bridge, "check_controlled_url", lambda *args: args[0])
    for locale in ("pt-BR", "es", "en"):
        database.scalar.return_value = locale
        result = await routes.admin_navigate_controlled_browser(
            scope, routes.AdminNavigateRequest(url="https://google.com"), admin, database)
        assert result["url"] == "https://google.com/?hl=" + locale
