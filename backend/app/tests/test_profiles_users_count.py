"""Profiles endpoints report how many users are assigned to each profile."""
import uuid

from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from app.core.security import hash_password
from app.db.base import AsyncSessionLocal
from app.db.models.profile import Profile
from app.db.models.user import User
from app.main import app


async def test_profiles_include_users_count(admin_headers):
    pname = f"prof-count-{uuid.uuid4().hex[:8]}"
    u1 = f"prof-u1-{uuid.uuid4().hex[:8]}"
    u2 = f"prof-u2-{uuid.uuid4().hex[:8]}"
    profile_id = None
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            created = await client.post("/api/v1/profiles", headers=admin_headers, json={
                "name": pname, "description": "Count test", "permissions": [],
            })
            assert created.status_code == 201, created.text
            assert created.json()["users_count"] == 0
            profile_id = uuid.UUID(created.json()["id"])

            async with AsyncSessionLocal() as db:
                db.add(User(username=u1, hashed_password=hash_password("pw1"), profile_id=profile_id))
                db.add(User(username=u2, hashed_password=hash_password("pw2"), profile_id=profile_id))
                await db.commit()

            listed = await client.get("/api/v1/profiles", headers=admin_headers)
            assert listed.status_code == 200
            found = next(p for p in listed.json() if p["id"] == str(profile_id))
            assert found["users_count"] == 2

            detail = await client.get(f"/api/v1/profiles/{profile_id}", headers=admin_headers)
            assert detail.status_code == 200
            assert detail.json()["users_count"] == 2
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(delete(User).where(User.username.in_([u1, u2])))
            if profile_id is not None:
                await db.execute(delete(Profile).where(Profile.id == profile_id))
            await db.commit()
