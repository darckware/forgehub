"""Tests for single and bulk delete in /api/v1/personal/occurrences/actions."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select

from app.api.routes.personal import OWNER
from app.core.security import create_access_token
from app.db.base import AsyncSessionLocal
from app.db.models.governance import AuditEvent
from app.db.models.personal import PersonalOccurrence, PersonalOccurrenceReport
from app.db.models.user import User
from app.main import app


@pytest_asyncio.fixture
async def owner_headers():
    async with AsyncSessionLocal() as db:
        owner = await db.scalar(select(User).where(User.username == OWNER))
        created = False
        if owner is None:
            owner = User(username=OWNER, hashed_password="x", is_active=True, is_admin=True)
            db.add(owner)
            await db.commit()
            created = True
    try:
        yield {"Authorization": f"Bearer {create_access_token(subject=OWNER)}"}
    finally:
        if created:
            async with AsyncSessionLocal() as db:
                await db.execute(delete(User).where(User.username == OWNER))
                await db.commit()


@pytest_asyncio.fixture
async def occurrences_fixture():
    ids = [uuid.uuid4(), uuid.uuid4(), uuid.uuid4()]
    now = datetime.now(timezone.utc)
    async with AsyncSessionLocal() as db:
        for idx, occ_id in enumerate(ids):
            db.add(PersonalOccurrence(
                id=occ_id,
                source_kind="group",
                source_id="120363000000000000@g.us",
                source_name="SEMED CI Instrutor",
                title=f"Ocorrência teste {idx} {occ_id.hex[:6]}",
                unit="E.M. Teste",
                status="registered",
                archived=(idx > 0),
            ))
            await db.flush()
            db.add(PersonalOccurrenceReport(
                occurrence_id=occ_id,
                source_key=f"test-{occ_id.hex}",
                message_ref=f"msg-{occ_id.hex[:10]}",
                author="Tester",
                reported_at=now,
                details="Relato de teste",
            ))
        await db.commit()
    try:
        yield ids
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(delete(AuditEvent).where(AuditEvent.entity_id.in_(ids)))
            await db.execute(delete(PersonalOccurrence).where(PersonalOccurrence.id.in_(ids)))
            await db.commit()


@pytest.mark.asyncio
async def test_owner_can_delete_single_active_and_bulk_archived_occurrences(owner_headers, occurrences_fixture):
    active_id, arch1_id, arch2_id = occurrences_fixture
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Single delete of active occurrence
        r1 = await client.post(
            "/api/v1/personal/occurrences/actions",
            headers=owner_headers,
            json={"action": "delete", "ids": [str(active_id)]},
        )
        assert r1.status_code == 200, r1.text
        assert r1.json() == {"count": 1}

        # 2. Bulk delete of archived occurrences
        r2 = await client.post(
            "/api/v1/personal/occurrences/actions",
            headers=owner_headers,
            json={"action": "delete", "ids": [str(arch1_id), str(arch2_id)]},
        )
        assert r2.status_code == 200, r2.text
        assert r2.json() == {"count": 2}

        # 3. Missing ID returns 404
        r3 = await client.post(
            "/api/v1/personal/occurrences/actions",
            headers=owner_headers,
            json={"action": "delete", "ids": [str(active_id)]},
        )
        assert r3.status_code == 404

    async with AsyncSessionLocal() as db:
        remaining = (await db.scalars(
            select(PersonalOccurrence.id).where(PersonalOccurrence.id.in_(occurrences_fixture))
        )).all()
        reports = (await db.scalars(
            select(PersonalOccurrenceReport.id).where(PersonalOccurrenceReport.occurrence_id.in_(occurrences_fixture))
        )).all()
        audits = (await db.scalars(
            select(AuditEvent.event_type).where(AuditEvent.entity_id.in_(occurrences_fixture))
        )).all()
    assert remaining == []
    assert reports == []
    assert len(audits) == 3
