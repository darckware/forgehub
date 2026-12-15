"""Tests for per-user public IP/CIDR restriction, single-session concurrency, and timeout."""
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select

from app.core.auth_rate_limit import reset_auth_rate_limits
from app.db.base import AsyncSessionLocal
from app.db.models.governance import AuditEvent
from app.db.models.user import User
from app.db.models.user_session import UserSession
from app.main import app


@pytest.mark.asyncio
async def test_public_ip_allowlist_and_single_session_enforcement(admin_headers):
    reset_auth_rate_limits()
    uname = f"ip_pol_{uuid.uuid4().hex[:8]}"
    pw = "Str0ng!IpPolicy99"
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # Reject /0 CIDR and malformed IP
            bad_cidr = await client.post(
                "/api/v1/users",
                headers=admin_headers,
                json={
                    "username": uname,
                    "password": pw,
                    "connection_policy": {"allowed_ip_ranges": ["0.0.0.0/0"]},
                },
            )
            assert bad_cidr.status_code == 400

            bad_ip = await client.post(
                "/api/v1/users",
                headers=admin_headers,
                json={
                    "username": uname,
                    "password": pw,
                    "connection_policy": {"allowed_ip_ranges": ["not-an-ip"]},
                },
            )
            assert bad_ip.status_code == 400

            # Create user restricted to 198.51.100.0/24 with strict single session
            created = await client.post(
                "/api/v1/users",
                headers=admin_headers,
                json={
                    "username": uname,
                    "password": pw,
                    "must_change_password": False,
                    "connection_policy": {
                        "concurrency": "single",
                        "timeout_hours": 1,
                        "revoke_existing_on_reset": True,
                        "allowed_ip_ranges": ["198.51.100.0/24"],
                    },
                },
            )
            assert created.status_code == 201, created.text
            uid = uuid.UUID(created.json()["id"])

            # Login from unauthorized public IP is blocked with 403
            denied = await client.post(
                "/api/v1/auth/token",
                headers={"X-Real-IP": "203.0.113.55"},
                data={"username": uname, "password": pw},
            )
            assert denied.status_code == 403

            # Login from authorized public IP succeeds
            ok1 = await client.post(
                "/api/v1/auth/token",
                headers={"X-Real-IP": "198.51.100.42"},
                data={"username": uname, "password": pw},
            )
            assert ok1.status_code == 200
            tok1 = ok1.json()["access_token"]

            # Authenticated request from authorized IP succeeds
            me_ok = await client.get(
                "/api/v1/users/me",
                headers={"Authorization": f"Bearer {tok1}", "X-Real-IP": "198.51.100.42"},
            )
            assert me_ok.status_code == 200

            # Same token from unauthorized public IP is blocked by middleware (403 IP_NOT_ALLOWED)
            me_blocked = await client.get(
                "/api/v1/users/me",
                headers={"Authorization": f"Bearer {tok1}", "X-Real-IP": "203.0.113.99"},
            )
            assert me_blocked.status_code == 403
            assert me_blocked.json().get("code") == "IP_NOT_ALLOWED"

            # Second login from authorized IP revokes first session (single-session concurrency)
            ok2 = await client.post(
                "/api/v1/auth/token",
                headers={"X-Real-IP": "198.51.100.43"},
                data={"username": uname, "password": pw},
            )
            assert ok2.status_code == 200
            tok2 = ok2.json()["access_token"]

            s1_dead = await client.get(
                "/api/v1/users/me",
                headers={"Authorization": f"Bearer {tok1}", "X-Real-IP": "198.51.100.42"},
            )
            assert s1_dead.status_code == 401

            s2_live = await client.get(
                "/api/v1/users/me",
                headers={"Authorization": f"Bearer {tok2}", "X-Real-IP": "198.51.100.43"},
            )
            assert s2_live.status_code == 200

        async with AsyncSessionLocal() as db:
            events = (
                await db.execute(
                    select(AuditEvent.event_type).where(
                        AuditEvent.entity_type == "user_access",
                        AuditEvent.entity_id == uid,
                    )
                )
            ).scalars().all()
            assert "login_ip_blocked" in set(events)
    finally:
        reset_auth_rate_limits()
        async with AsyncSessionLocal() as db:
            await db.execute(delete(UserSession).where(UserSession.user_id.in_(select(User.id).where(User.username == uname))))
            await db.execute(delete(User).where(User.username == uname))
            await db.commit()


@pytest.mark.asyncio
async def test_block_user_ip_revokes_sessions_and_blocks_future_logins(admin_headers):
    reset_auth_rate_limits()
    uname = f"ip_blk_{uuid.uuid4().hex[:8]}"
    pw = "Str0ng!IpBlock99"
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            created = await client.post(
                "/api/v1/users",
                headers=admin_headers,
                json={"username": uname, "password": pw, "must_change_password": False},
            )
            assert created.status_code == 201, created.text
            uid = created.json()["id"]

            login = await client.post(
                "/api/v1/auth/token",
                headers={"X-Real-IP": "203.0.113.77"},
                data={"username": uname, "password": pw},
            )
            assert login.status_code == 200
            tok = login.json()["access_token"]

            blocked = await client.post(
                f"/api/v1/users/{uid}/connections/block-ip",
                headers=admin_headers,
                json={"ip_address": "203.0.113.77"},
            )
            assert blocked.status_code == 200, blocked.text
            body = blocked.json()
            assert "203.0.113.77" in body["connection_policy"]["blocked_ip_ranges"]
            assert body["revoked_sessions"] == 1

            # Active token from blocked IP is immediately rejected
            me_after = await client.get(
                "/api/v1/users/me",
                headers={"Authorization": f"Bearer {tok}", "X-Real-IP": "203.0.113.77"},
            )
            assert me_after.status_code in (401, 403)

            # Future login from blocked IP is refused with 403
            relogin = await client.post(
                "/api/v1/auth/token",
                headers={"X-Real-IP": "203.0.113.77"},
                data={"username": uname, "password": pw},
            )
            assert relogin.status_code == 403
    finally:
        reset_auth_rate_limits()
        async with AsyncSessionLocal() as db:
            await db.execute(delete(UserSession).where(UserSession.user_id.in_(select(User.id).where(User.username == uname))))
            await db.execute(delete(User).where(User.username == uname))
            await db.commit()
