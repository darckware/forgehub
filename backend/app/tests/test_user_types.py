"""Tests for canonical 3-type user model (admin | user | agent) and privilege invariants."""
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from app.db.base import AsyncSessionLocal
from app.db.models.user import User
from app.main import app


@pytest.mark.asyncio
async def test_user_types_admin_user_agent_and_privilege_ceiling(admin_headers):
    suffix = uuid.uuid4().hex[:6]
    u_agent = f"ut-agent-{suffix}"
    u_user = f"ut-user-{suffix}"
    u_admin = f"ut-admin-{suffix}"
    pw = "Str0ng!UserType99"

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # 1. Create agent account
            r_agent = await client.post(
                "/api/v1/users",
                headers=admin_headers,
                json={"username": u_agent, "password": pw, "user_type": "agent"},
            )
            assert r_agent.status_code == 201, r_agent.text
            assert r_agent.json()["user_type"] == "agent"
            assert r_agent.json()["is_admin"] is False

            # 2. Agent account CANNOT hold is_admin=True
            r_forbid = await client.post(
                "/api/v1/users",
                headers=admin_headers,
                json={"username": f"bad-{suffix}", "password": pw, "user_type": "agent", "is_admin": True},
            )
            assert r_forbid.status_code == 400

            # 3. Create standard user, then promote to admin via user_type
            r_user = await client.post(
                "/api/v1/users",
                headers=admin_headers,
                json={"username": u_user, "password": pw, "user_type": "user"},
            )
            assert r_user.status_code == 201
            assert r_user.json()["user_type"] == "user"
            assert r_user.json()["is_admin"] is False

            # 4. Create admin via user_type="admin"
            r_admin = await client.post(
                "/api/v1/users",
                headers=admin_headers,
                json={"username": u_admin, "password": pw, "user_type": "admin"},
            )
            assert r_admin.status_code == 201
            assert r_admin.json()["user_type"] == "admin"
            assert r_admin.json()["is_admin"] is True

            # 5. Switching user -> agent works and keeps is_admin=False
            p_agent = await client.patch(
                f"/api/v1/users/{r_user.json()['id']}",
                headers=admin_headers,
                json={"user_type": "agent"},
            )
            assert p_agent.status_code == 200
            assert p_agent.json()["user_type"] == "agent"
            assert p_agent.json()["is_admin"] is False
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(delete(User).where(User.username.in_([u_agent, u_user, u_admin])))
            await db.commit()
