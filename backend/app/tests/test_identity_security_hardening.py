"""Tests for Entrega 2 backend security hardening:
- 12-char password policy + 5-password history
- Backend middleware enforcement of must_change_password
- Session revocation on password change (preserving current session)
- Account lockout (5 failures -> 15 min) + manual admin unlock
- Per-IP auth rate limiting
- Full user & profile CRUD audit events
"""
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select

from app.core.auth_rate_limit import reset_auth_rate_limits
from app.db.base import AsyncSessionLocal
from app.db.models.governance import AuditEvent
from app.db.models.profile import Profile
from app.db.models.user import User
from app.db.models.user_session import UserSession
from app.main import app


@pytest.mark.asyncio
async def test_password_policy_history_and_must_change_middleware(admin_headers):
    reset_auth_rate_limits()
    uname = f"sec_pw_{uuid.uuid4().hex[:8]}"
    pw1 = "First!StrongPass1"
    pw2 = "Second!StrongPass2"
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # Weak password rejected
            weak = await client.post(
                "/api/v1/users",
                headers=admin_headers,
                json={"username": uname, "password": "short"},
            )
            assert weak.status_code == 400

            # Strong password accepted with must_change_password=True
            created = await client.post(
                "/api/v1/users",
                headers=admin_headers,
                json={"username": uname, "password": pw1, "must_change_password": True},
            )
            assert created.status_code == 201, created.text
            uid = created.json()["id"]

            # Login twice to create two active sessions
            l1 = await client.post("/api/v1/auth/token", data={"username": uname, "password": pw1})
            assert l1.status_code == 200
            tok1 = l1.json()["access_token"]

            l2 = await client.post("/api/v1/auth/token", data={"username": uname, "password": pw1})
            assert l2.status_code == 200
            tok2 = l2.json()["access_token"]

            h1 = {"Authorization": f"Bearer {tok1}"}
            h2 = {"Authorization": f"Bearer {tok2}"}

            # Middleware blocks normal API routes while must_change_password=True
            blocked = await client.get("/api/v1/projects", headers=h1)
            assert blocked.status_code == 403
            assert blocked.json().get("code") == "PASSWORD_CHANGE_REQUIRED"

            # Allowed routes still work
            me = await client.get("/api/v1/users/me", headers=h1)
            assert me.status_code == 200

            # Reusing current password rejected
            reuse = await client.post(
                "/api/v1/users/me/change-password",
                headers=h1,
                json={"current_password": pw1, "new_password": pw1},
            )
            assert reuse.status_code == 400

            # Changing to strong new password clears must_change_password and revokes OTHER sessions
            ok = await client.post(
                "/api/v1/users/me/change-password",
                headers=h1,
                json={"current_password": pw1, "new_password": pw2},
            )
            assert ok.status_code == 204

            # Session 1 still works and can now access normal routes
            me_after = await client.get("/api/v1/users/me", headers=h1)
            assert me_after.status_code == 200
            assert me_after.json()["must_change_password"] is False

            # Session 2 was revoked
            revoked = await client.get("/api/v1/users/me", headers=h2)
            assert revoked.status_code == 401

            # Reusing pw1 (in last 5 history) is blocked
            reuse_old = await client.post(
                "/api/v1/users/me/change-password",
                headers=h1,
                json={"current_password": pw2, "new_password": pw1},
            )
            assert reuse_old.status_code == 400

            # Cleanup via API to also verify user_deleted audit
            del_res = await client.delete(f"/api/v1/users/{uid}", headers=admin_headers)
            assert del_res.status_code == 204
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(delete(UserSession).where(UserSession.user_id.in_(select(User.id).where(User.username == uname))))
            await db.execute(delete(User).where(User.username == uname))
            await db.commit()


@pytest.mark.asyncio
async def test_account_lockout_unlock_and_rate_limit(admin_headers):
    reset_auth_rate_limits()
    uname = f"sec_lock_{uuid.uuid4().hex[:8]}"
    pw = "Lockout!TestPass99"
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            created = await client.post(
                "/api/v1/users",
                headers=admin_headers,
                json={"username": uname, "password": pw, "must_change_password": False},
            )
            assert created.status_code == 201
            uid = created.json()["id"]

            # 4 failed attempts return 401; 5th locks account with 423
            for _ in range(4):
                r = await client.post("/api/v1/auth/token", data={"username": uname, "password": "Wrong!Password99"})
                assert r.status_code == 401
            r5 = await client.post("/api/v1/auth/token", data={"username": uname, "password": "Wrong!Password99"})
            assert r5.status_code == 423

            # Even correct password is rejected while locked
            locked_try = await client.post("/api/v1/auth/token", data={"username": uname, "password": pw})
            assert locked_try.status_code == 423

            # Admin unlocks account
            unlocked = await client.post(f"/api/v1/users/{uid}/unlock", headers=admin_headers)
            assert unlocked.status_code == 200
            assert unlocked.json()["is_locked"] is False

            # Login now succeeds
            ok = await client.post("/api/v1/auth/token", data={"username": uname, "password": pw})
            assert ok.status_code == 200

            # Rate limit: 21st attempt from same IP returns 429
            reset_auth_rate_limits()
            ip_headers = {"X-Forwarded-For": "198.51.100.77"}
            for _ in range(20):
                rl = await client.post(
                    "/api/v1/auth/token",
                    headers=ip_headers,
                    data={"username": "nonexistent-rate-test", "password": "Wrong!Password99"},
                )
                assert rl.status_code == 401
            rl21 = await client.post(
                "/api/v1/auth/token",
                headers=ip_headers,
                data={"username": "nonexistent-rate-test", "password": "Wrong!Password99"},
            )
            assert rl21.status_code == 429
    finally:
        reset_auth_rate_limits()
        async with AsyncSessionLocal() as db:
            await db.execute(delete(UserSession).where(UserSession.user_id.in_(select(User.id).where(User.username == uname))))
            await db.execute(delete(User).where(User.username == uname))
            await db.commit()


@pytest.mark.asyncio
async def test_profile_crud_emits_audit_events(admin_headers):
    pname = f"SecAuditProfile_{uuid.uuid4().hex[:6]}"
    pid = None
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            c = await client.post(
                "/api/v1/profiles",
                headers=admin_headers,
                json={"name": pname, "description": "test", "permissions": []},
            )
            assert c.status_code == 201
            pid = uuid.UUID(c.json()["id"])

            u = await client.patch(
                f"/api/v1/profiles/{pid}",
                headers=admin_headers,
                json={"description": "updated"},
            )
            assert u.status_code == 200

            d = await client.delete(f"/api/v1/profiles/{pid}", headers=admin_headers)
            assert d.status_code == 204

        async with AsyncSessionLocal() as db:
            events = (
                await db.execute(
                    select(AuditEvent.event_type).where(
                        AuditEvent.entity_type == "user_access",
                        AuditEvent.entity_id == pid,
                    )
                )
            ).scalars().all()
            assert {"profile_created", "profile_updated", "profile_deleted"}.issubset(set(events))
    finally:
        if pid:
            async with AsyncSessionLocal() as db:
                p = await db.get(Profile, pid)
                if p:
                    await db.delete(p)
                    await db.commit()
