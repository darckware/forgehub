"""Regression tests for controlled browser open session validation and bridge schema."""
import importlib.util
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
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
