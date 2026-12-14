"""Tests for must_change_password policy, last-admin guard, and email uniqueness."""
import uuid

from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select, update

from app.core.security import create_access_token
from app.db.base import AsyncSessionLocal
from app.db.models.user import User
from app.main import app


async def test_create_user_must_change_password_default_and_override(admin_headers):
    u1 = f"mcp-def-{uuid.uuid4().hex[:8]}"
    u2 = f"mcp-off-{uuid.uuid4().hex[:8]}"
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            r1 = await client.post("/api/v1/users", headers=admin_headers, json={
                "username": u1, "password": "Secret!Password1",
            })
            assert r1.status_code == 201, r1.text
            assert r1.json()["must_change_password"] is True

            r2 = await client.post("/api/v1/users", headers=admin_headers, json={
                "username": u2, "password": "Secret!Password1", "must_change_password": False,
            })
            assert r2.status_code == 201, r2.text
            assert r2.json()["must_change_password"] is False
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(delete(User).where(User.username.in_([u1, u2])))
            await db.commit()


async def test_patch_password_rearms_must_change_password_unless_explicit(admin_headers):
    uname = f"mcp-patch-{uuid.uuid4().hex[:8]}"
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            created = await client.post("/api/v1/users", headers=admin_headers, json={
                "username": uname, "password": "Password!One123", "must_change_password": False,
            })
            assert created.status_code == 201
            uid = created.json()["id"]

            r1 = await client.patch(f"/api/v1/users/{uid}", headers=admin_headers, json={
                "password": "Password!Two123",
            })
            assert r1.status_code == 200
            assert r1.json()["must_change_password"] is True

            r2 = await client.patch(f"/api/v1/users/{uid}", headers=admin_headers, json={
                "password": "Password!Thr123", "must_change_password": False,
            })
            assert r2.status_code == 200
            assert r2.json()["must_change_password"] is False

            # Explicit null password is ignored; short/empty password is rejected with 400
            r3 = await client.patch(f"/api/v1/users/{uid}", headers=admin_headers, json={
                "password": None,
            })
            assert r3.status_code == 200
            assert r3.json()["must_change_password"] is False

            r4 = await client.patch(f"/api/v1/users/{uid}", headers=admin_headers, json={
                "password": "",
            })
            assert r4.status_code == 400
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(delete(User).where(User.username == uname))
            await db.commit()


async def test_change_my_password_clears_must_change_password(admin_headers):
    uname = f"mcp-self-{uuid.uuid4().hex[:8]}"
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            created = await client.post("/api/v1/users", headers=admin_headers, json={
                "username": uname, "password": "Old!Password123", "must_change_password": True,
            })
            assert created.status_code == 201
            token = create_access_token(subject=uname)
            headers = {"Authorization": f"Bearer {token}"}

            chg = await client.post("/api/v1/users/me/change-password", headers=headers, json={
                "current_password": "Old!Password123", "new_password": "New!Password456",
            })
            assert chg.status_code == 204, chg.text

            me = await client.get("/api/v1/users/me", headers=headers)
            assert me.status_code == 200
            assert me.json()["must_change_password"] is False
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(delete(User).where(User.username == uname))
            await db.commit()


async def test_duplicate_email_case_insensitive_returns_400(admin_headers):
    u1 = f"email-u1-{uuid.uuid4().hex[:8]}"
    u2 = f"email-u2-{uuid.uuid4().hex[:8]}"
    email = f"Dup.{uuid.uuid4().hex[:8]}@Example.COM"
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            r1 = await client.post("/api/v1/users", headers=admin_headers, json={
                "username": u1, "password": "Password!One123", "email": email,
            })
            assert r1.status_code == 201

            r2 = await client.post("/api/v1/users", headers=admin_headers, json={
                "username": u2, "password": "Password!One123", "email": email.lower(),
            })
            assert r2.status_code == 400
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(delete(User).where(User.username.in_([u1, u2])))
            await db.commit()


async def test_cannot_demote_or_deactivate_last_active_admin(admin_headers):
    async with AsyncSessionLocal() as db:
        admins = (await db.execute(
            select(User).where(User.is_admin.is_(True), User.is_active.is_(True))
        )).scalars().all()
        assert len(admins) >= 1
        target = admins[0]
        other_admin_ids = [a.id for a in admins[1:]]
        if other_admin_ids:
            await db.execute(update(User).where(User.id.in_(other_admin_ids)).values(is_active=False))
            await db.commit()
    try:
        token = create_access_token(subject=target.username)
        headers = {"Authorization": f"Bearer {token}"}
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            r1 = await client.patch(f"/api/v1/users/{target.id}", headers=headers, json={"is_admin": False})
            assert r1.status_code == 400
            r2 = await client.patch(f"/api/v1/users/{target.id}", headers=headers, json={"is_active": False})
            assert r2.status_code == 400
    finally:
        if other_admin_ids:
            async with AsyncSessionLocal() as db:
                await db.execute(update(User).where(User.id.in_(other_admin_ids)).values(is_active=True))
                await db.commit()
