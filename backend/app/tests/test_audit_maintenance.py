"""Tests for unified audit export (CSV/JSON), controlled purge, and retention policies."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select

from app.core.audit_maintenance import run_due_audit_retentions
from app.db.base import AsyncSessionLocal
from app.db.models.governance import AuditEvent, AuditRetentionPolicy
from app.main import app


@pytest.mark.asyncio
async def test_audit_export_csv_formula_protection_and_json(admin_headers):
    marker_id = uuid.uuid4()
    async with AsyncSessionLocal() as db:
        db.add(
            AuditEvent(
                entity_type="controlled_browser_policy",
                entity_id=marker_id,
                event_type="policy_updated",
                actor="=CMD|'/C calc'!A0",
                payload={"note": "export-test"},
            )
        )
        await db.commit()

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            csv_res = await client.get(
                "/api/v1/audit-maintenance/controlled_browser/export?format=csv",
                headers=admin_headers,
            )
            assert csv_res.status_code == 200
            assert "text/csv" in csv_res.headers["content-type"]
            assert "attachment; filename=" in csv_res.headers["content-disposition"]
            csv_text = csv_res.content.decode("utf-8-sig")
            # Formula injection neutralized with leading apostrophe
            assert "'=CMD|'/C calc'!A0" in csv_text

            json_res = await client.get(
                "/api/v1/audit-maintenance/controlled_browser/export?format=json",
                headers=admin_headers,
            )
            assert json_res.status_code == 200
            body = json_res.json()
            assert body["scope"] == "controlled_browser"
            assert body["count"] >= 1
            assert any(e["entity_id"] == str(marker_id) for e in body["events"])
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(delete(AuditEvent).where(AuditEvent.entity_id == marker_id))
            await db.commit()


@pytest.mark.asyncio
async def test_audit_purge_and_retention_policy(admin_headers):
    old_id = uuid.uuid4()
    recent_id = uuid.uuid4()
    old_ts = datetime.now(timezone.utc) - timedelta(days=45)

    async with AsyncSessionLocal() as db:
        db.add_all([
            AuditEvent(
                entity_type="controlled_browser_policy",
                entity_id=old_id,
                event_type="policy_updated",
                actor="user:old",
                payload={"age": "old"},
                created_at=old_ts,
            ),
            AuditEvent(
                entity_type="controlled_browser_policy",
                entity_id=recent_id,
                event_type="policy_updated",
                actor="user:recent",
                payload={"age": "recent"},
            ),
        ])
        await db.commit()

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # Purge requires justification
            bad = await client.post(
                "/api/v1/audit-maintenance/controlled_browser/purge",
                headers=admin_headers,
                json={"older_than_days": 30, "justification": "  "},
            )
            assert bad.status_code in (400, 422)

            # Purge older than 30 days removes old_id but preserves recent_id + creates residual audit_purged
            ok = await client.post(
                "/api/v1/audit-maintenance/controlled_browser/purge",
                headers=admin_headers,
                json={"older_than_days": 30, "justification": "Monthly cleanup after JSON backup"},
            )
            assert ok.status_code == 200
            assert ok.json()["deleted_count"] >= 1

            # Configure and verify retention policy
            put_ret = await client.put(
                "/api/v1/audit-maintenance/controlled_browser/retention",
                headers=admin_headers,
                json={"retention_days": 90},
            )
            assert put_ret.status_code == 200
            assert put_ret.json()["retention_days"] == 90

            get_ret = await client.get(
                "/api/v1/audit-maintenance/controlled_browser/retention",
                headers=admin_headers,
            )
            assert get_ret.status_code == 200
            assert get_ret.json()["retention_days"] == 90

        async with AsyncSessionLocal() as db:
            old_row = (await db.execute(select(AuditEvent).where(AuditEvent.entity_id == old_id))).scalar_one_or_none()
            recent_row = (await db.execute(select(AuditEvent).where(AuditEvent.entity_id == recent_id))).scalar_one_or_none()
            assert old_row is None
            assert recent_row is not None

            purged_events = (
                await db.execute(
                    select(AuditEvent).where(
                        AuditEvent.entity_type == "controlled_browser_policy",
                        AuditEvent.event_type == "audit_purged",
                    )
                )
            ).scalars().all()
            assert len(purged_events) >= 1

            # Test scheduled retention runner executes without error
            await run_due_audit_retentions(db)
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(delete(AuditEvent).where(AuditEvent.entity_id.in_([old_id, recent_id])))
            await db.execute(delete(AuditRetentionPolicy).where(AuditRetentionPolicy.scope == "controlled_browser"))
            await db.commit()


@pytest.mark.asyncio
async def test_custom_blocklist_feed_rejects_private_and_invalid_urls(admin_headers):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r_bad = await client.post(
            "/api/v1/controlled-browser/blocklists/feed",
            headers=admin_headers,
            json={"name": "Bad", "url": "ftp://example.com/list.txt"},
        )
        assert r_bad.status_code == 400

        r_local = await client.post(
            "/api/v1/controlled-browser/blocklists/feed",
            headers=admin_headers,
            json={"name": "SSRF", "url": "http://127.0.0.1:8000/secret.txt"},
        )
        assert r_local.status_code == 400

