"""Tests for /api/v1/personal/whatsapp-channels routes."""
from __future__ import annotations

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.api.routes import whatsapp_channels as route_mod
from app.api.routes.personal import OWNER, personal_actor
from app.main import app as main_app

BASE = "/api/v1/personal/whatsapp-channels"


def _make_test_app() -> FastAPI:
    test_app = FastAPI()
    test_app.include_router(route_mod.router)
    return test_app


def _sample_status(agent: str = "lara", *, connected: bool = False, pairing_state: str = "idle") -> dict:
    return {
        "agent": agent,
        "label": "Lara" if agent == "lara" else "Maia",
        "bridge_port": 3005 if agent == "lara" else 30303,
        "gateway_active": True,
        "bridge_reachable": connected,
        "connection_state": "connected" if connected else "logged_out",
        "connected": connected,
        "uptime_seconds": 120.0 if connected else None,
        "session_present": True,
        "account_phone": "5521998481032" if agent == "lara" else "5521964988986",
        "account_name": "Darckware" if agent == "lara" else "Marcelo",
        "last_log_line": "Logged out" if not connected else "WhatsApp connected!",
        "last_error": "Logged out" if not connected else None,
        "pairing": {
            "state": pairing_state,
            "qr": "QR-DATA-123" if pairing_state == "qr_ready" else None,
            "qr_updated_at": None,
            "started_at": None,
            "finished_at": None,
            "paired_user_id": None,
            "paired_user_name": None,
            "message": None,
            "backup_path": None,
        },
        "checked_at": "2026-12-05T19:30:00+00:00",
    }


@pytest_asyncio.fixture
async def owner_client():
    test_app = _make_test_app()
    test_app.dependency_overrides[personal_actor] = lambda: OWNER
    async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as c:
        yield c


def test_router_is_registered_on_main_app():
    paths = main_app.openapi()["paths"]
    assert BASE in paths
    assert f"{BASE}/{{agent}}/pair/start" in paths
    assert f"{BASE}/{{agent}}/restart" in paths


@pytest.mark.asyncio
async def test_non_owner_is_forbidden():
    test_app = _make_test_app()
    test_app.dependency_overrides[personal_actor] = lambda: "maia"
    async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as c:
        resp = await c.get(BASE)
        assert resp.status_code == 403


@pytest.mark.asyncio
async def test_unknown_agent_returns_404(owner_client: AsyncClient):
    resp = await owner_client.get(f"{BASE}/other")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_list_start_cancel_restart_proxy_to_host_bridge(
    owner_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    calls: list[tuple[str, str]] = []

    async def fake_call(method: str, path: str, *, timeout: float = 20.0):
        calls.append((method, path))
        if path == "/v1/whatsapp/agents":
            return [_sample_status("maia", connected=True), _sample_status("lara", connected=False)]
        if path == "/v1/whatsapp/agents/lara/pair/start":
            return _sample_status("lara", connected=False, pairing_state="qr_ready")
        if path == "/v1/whatsapp/agents/lara/pair/cancel":
            return _sample_status("lara", connected=False, pairing_state="cancelled")
        if path == "/v1/whatsapp/agents/maia/restart":
            return _sample_status("maia", connected=True, pairing_state="idle")
        if path == "/v1/whatsapp/agents/maia/status":
            return _sample_status("maia", connected=True)
        raise AssertionError(f"Unexpected call {method} {path}")

    monkeypatch.setattr(route_mod, "_call_bridge", fake_call)

    r_list = await owner_client.get(BASE)
    assert r_list.status_code == 200
    assert [x["agent"] for x in r_list.json()] == ["maia", "lara"]

    r_start = await owner_client.post(f"{BASE}/lara/pair/start")
    assert r_start.status_code == 200
    assert r_start.json()["pairing"]["state"] == "qr_ready"
    assert r_start.json()["pairing"]["qr"] == "QR-DATA-123"

    r_cancel = await owner_client.post(f"{BASE}/lara/pair/cancel")
    assert r_cancel.status_code == 200
    assert r_cancel.json()["pairing"]["state"] == "cancelled"

    r_restart = await owner_client.post(f"{BASE}/maia/restart")
    assert r_restart.status_code == 200
    assert r_restart.json()["connected"] is True

    r_status = await owner_client.get(f"{BASE}/maia")
    assert r_status.status_code == 200
    assert r_status.json()["connected"] is True

    assert calls == [
        ("GET", "/v1/whatsapp/agents"),
        ("POST", "/v1/whatsapp/agents/lara/pair/start"),
        ("POST", "/v1/whatsapp/agents/lara/pair/cancel"),
        ("POST", "/v1/whatsapp/agents/maia/restart"),
        ("GET", "/v1/whatsapp/agents/maia/status"),
    ]


@pytest.mark.asyncio
async def test_host_bridge_unreachable_returns_502(
    owner_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    class BrokenClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def request(self, *args, **kwargs):
            raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(route_mod.httpx, "AsyncClient", BrokenClient)
    resp = await owner_client.get(BASE)
    assert resp.status_code == 502
