"""Tests for 2FA recovery-codes regeneration, remaining count, and admin 2FA reset."""
import json
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.security import create_access_token, hash_password
from app.core.totp import generate_recovery_codes, generate_totp_secret, hash_recovery_code
from app.db.base import AsyncSessionLocal
from app.db.models.governance import AuditEvent
from app.db.models.user import User
from app.main import app


@pytest.mark.asyncio
async def test_totp_recovery_codes_regenerate_and_admin_reset():
    suffix = uuid.uuid4().hex[:8]
    admin_username = f"adm2fa_{suffix}"
    target_username = f"usr2fa_{suffix}"
    target_password = "Str0ng!Password123"

    async with AsyncSessionLocal() as db:
        admin = User(
            id=uuid.uuid4(),
            username=admin_username,
            hashed_password=hash_password("Adm!Password123"),
            is_active=True,
            is_admin=True,
        )
        initial_codes = generate_recovery_codes()
        target = User(
            id=uuid.uuid4(),
            username=target_username,
            hashed_password=hash_password(target_password),
            is_active=True,
            is_admin=False,
            totp_enabled=True,
            totp_secret=generate_totp_secret(),
            totp_recovery_codes=json.dumps([hash_recovery_code(c) for c in initial_codes]),
        )
        db.add_all([admin, target])
        await db.commit()
        admin_id, target_id = admin.id, target.id

    admin_headers = {"Authorization": f"Bearer {create_access_token(admin_username)}"}
    target_headers = {"Authorization": f"Bearer {create_access_token(target_username)}"}

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # 1. UserOut reports remaining recovery codes count
            me_res = await client.get("/api/v1/users/me", headers=target_headers)
            assert me_res.status_code == 200
            assert me_res.json()["totp_recovery_codes_remaining"] == len(initial_codes)

            # 2. Wrong password rejected when regenerating recovery codes
            bad_res = await client.post(
                "/api/v1/auth/totp/recovery-codes",
                headers=target_headers,
                json={"password": "WrongPassword!123"},
            )
            assert bad_res.status_code == 400

            # 3. Correct password regenerates fresh recovery codes
            regen_res = await client.post(
                "/api/v1/auth/totp/recovery-codes",
                headers=target_headers,
                json={"password": target_password},
            )
            assert regen_res.status_code == 200
            new_codes = regen_res.json()["recovery_codes"]
            assert len(new_codes) == 8
            assert set(new_codes) != set(initial_codes)

            # 4. Admin reset 2FA requires justification (>= 3 chars)
            bad_reset = await client.post(
                f"/api/v1/users/{target_id}/reset-2fa",
                headers=admin_headers,
                json={"justification": "  "},
            )
            assert bad_reset.status_code in (400, 422)

            # 5. Admin reset 2FA succeeds, clears 2FA, and records audit event
            ok_reset = await client.post(
                f"/api/v1/users/{target_id}/reset-2fa",
                headers=admin_headers,
                json={"justification": "User lost phone - ticket #99"},
            )
            assert ok_reset.status_code == 200
            body = ok_reset.json()
            assert body["totp_enabled"] is False
            assert body["totp_recovery_codes_remaining"] == 0

        async with AsyncSessionLocal() as db:
            events = (
                await db.execute(
                    select(AuditEvent).where(
                        AuditEvent.entity_type == "user_access",
                        AuditEvent.entity_id == target_id,
                    )
                )
            ).scalars().all()
            event_types = {e.event_type for e in events}
            assert "two_factor_recovery_codes_regenerated" in event_types
            assert "two_factor_admin_reset" in event_types
    finally:
        async with AsyncSessionLocal() as db:
            for uid in (admin_id, target_id):
                u = await db.get(User, uid)
                if u is not None:
                    await db.delete(u)
            await db.commit()
