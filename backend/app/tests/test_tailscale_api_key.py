"""Tailscale API key setting and generated machine passwords tests."""
import uuid
from unittest.mock import patch

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select

from app.api.routes import vpn as vpn_routes
from app.core.host_preparation import generate_password
from app.db.base import AsyncSessionLocal
from app.db.models.governance import AuditEvent
from app.db.models.vpn import RemoteAccessSecret


def test_generated_passwords_are_strong_and_unique():
    pws = {generate_password() for _ in range(50)}
    assert len(pws) == 50
    for pw in pws:
        assert len(pw) == 20 and any(c.isupper() for c in pw) and any(c.isdigit() for c in pw)
        assert not set(pw) & set("'\"`$\\ ")


@pytest_asyncio.fixture
async def client(admin_headers):
    app = FastAPI()
    app.include_router(vpn_routes.router)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test", headers=admin_headers) as ac:
        yield ac


@pytest.mark.asyncio
async def test_tailscale_api_key_setting_never_returns_the_key(client):
    name = f"test-key-{uuid.uuid4().hex[:6]}"
    try:
        with patch.object(vpn_routes, "API_KEY_NAME", name):
            assert (await client.get("/api/v1/vpn/tailscale-api-key")).json()["configured"] is False
            assert (await client.put("/api/v1/vpn/tailscale-api-key", json={"api_key": "not-a-key"})).status_code == 422
            saved = await client.put("/api/v1/vpn/tailscale-api-key", json={"api_key": "tskey-api-kSecret123-abcd"})
            assert saved.json()["configured"] is True and saved.json()["hint"] == "abcd"
            assert "kSecret123" not in saved.text
            assert (await client.delete("/api/v1/vpn/tailscale-api-key")).json()["configured"] is False
    finally:
        async with AsyncSessionLocal() as db:
            ids = list((await db.execute(select(RemoteAccessSecret.id).where(RemoteAccessSecret.name == name))).scalars())
            await db.execute(delete(AuditEvent).where(AuditEvent.entity_type == "remote_access_secret",
                                                     AuditEvent.actor.like("test-admin-%")))
            if ids:
                await db.execute(delete(RemoteAccessSecret).where(RemoteAccessSecret.id.in_(ids)))
            await db.commit()
