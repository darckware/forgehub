"""Tests for controlled browser blocklists, parser, auto-update settings, and policy fixes."""
import uuid
from unittest.mock import AsyncMock, patch

from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from app.core.controlled_browser_blocklists import DEFAULT_BLOCKLIST_FEEDS, parse_blocklist_text
from app.db.base import AsyncSessionLocal
from app.db.models.controlled_browser import ControlledBrowserBlocklist, ControlledBrowserPolicy
from app.main import app


def test_parse_blocklist_text_handles_domains_urls_hosts_ips_cidrs_and_comments():
    raw = """
    # Comment line
    ; Spamhaus style comment
    ! Adblock style comment

    evil.example.com
    0.0.0.0 malware.test
    127.0.0.1 localhost
    https://phish.example.org/login?a=1
    185.220.101.1
    192.0.2.0/24 ; SBL123456
    2001:db8::/32
    *.sub.badsite.net
    not a valid line
    """
    domains, ip_cidrs = parse_blocklist_text(raw)
    assert domains == ["evil.example.com", "malware.test", "phish.example.org", "sub.badsite.net"]
    assert ip_cidrs == ["185.220.101.1", "192.0.2.0/24", "2001:db8::/32"]


async def test_policy_put_returns_available_agents_and_allows_darckware_or_ip_in_blocklist(admin_headers):
    with patch(
        "app.api.routes.controlled_browser.push_blocklist_snapshot_to_bridge",
        new=AsyncMock(return_value={"synced": True, "domains_count": 1, "ips_count": 2}),
    ):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # Allowlist still rejects darckware.net
            bad = await client.put("/api/v1/controlled-browser/policy", headers=admin_headers, json={
                "enabled": False,
                "policy_mode": "allowlist",
                "allowed_domains": ["darckware.net"],
                "blocked_domains": [],
                "allowed_agent_ids": [],
                "session_ttl_seconds": 1800,
            })
            assert bad.status_code == 422

            # Blocklist accepts darckware.net + IP + CIDR and returns available_agents
            ok = await client.put("/api/v1/controlled-browser/policy", headers=admin_headers, json={
                "enabled": False,
                "policy_mode": "blocklist",
                "allowed_domains": [],
                "blocked_domains": ["darckware.net", "185.220.101.1", "192.0.2.0/24"],
                "allowed_agent_ids": [],
                "session_ttl_seconds": 1800,
                "blocklist_auto_update": True,
                "blocklist_update_interval_hours": 6,
            })
            assert ok.status_code == 200, ok.text
            body = ok.json()
            assert body["policy_mode"] == "blocklist"
            assert body["blocked_domains"] == ["185.220.101.1", "192.0.2.0/24", "darckware.net"]
            assert body["blocklist_auto_update"] is True
            assert body["blocklist_update_interval_hours"] == 6
            assert isinstance(body["available_agents"], list)
    async with AsyncSessionLocal() as db:
        policy = await db.get(ControlledBrowserPolicy, 1)
        if policy:
            policy.policy_mode = "allowlist"
            policy.blocked_domains = []
            policy.blocklist_update_interval_hours = 12
            await db.commit()


async def test_blocklists_seed_upload_toggle_and_delete(admin_headers):
    uploaded_id = None
    with patch(
        "app.api.routes.controlled_browser.push_blocklist_snapshot_to_bridge",
        new=AsyncMock(return_value={"synced": True, "domains_count": 2, "ips_count": 1}),
    ):
        try:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                listed = await client.get("/api/v1/controlled-browser/blocklists", headers=admin_headers)
                assert listed.status_code == 200, listed.text
                slugs = {item["slug"] for item in listed.json()["blocklists"]}
                for feed in DEFAULT_BLOCKLIST_FEEDS:
                    assert feed["slug"] in slugs

                # Built-in feed cannot be deleted
                first_feed_id = next(item["id"] for item in listed.json()["blocklists"] if item["source_type"] == "feed")
                del_feed = await client.delete(f"/api/v1/controlled-browser/blocklists/{first_feed_id}", headers=admin_headers)
                assert del_feed.status_code == 400

                # Upload custom .txt list
                up = await client.post("/api/v1/controlled-browser/blocklists/upload", headers=admin_headers, json={
                    "name": f"Custom Test {uuid.uuid4().hex[:6]}",
                    "content": "# custom\nbad1.example.com\nbad2.example.com\n198.51.100.5\n",
                })
                assert up.status_code == 200, up.text
                bl = up.json()["blocklist"]
                uploaded_id = bl["id"]
                assert bl["source_type"] == "custom_txt"
                assert bl["domains_count"] == 2
                assert bl["ips_count"] == 1

                # Toggle disabled
                patched = await client.patch(f"/api/v1/controlled-browser/blocklists/{uploaded_id}", headers=admin_headers, json={
                    "enabled": False,
                })
                assert patched.status_code == 200
                assert patched.json()["blocklist"]["enabled"] is False

                # Delete custom list
                deleted = await client.delete(f"/api/v1/controlled-browser/blocklists/{uploaded_id}", headers=admin_headers)
                assert deleted.status_code == 204
                uploaded_id = None
        finally:
            if uploaded_id:
                async with AsyncSessionLocal() as db:
                    await db.execute(delete(ControlledBrowserBlocklist).where(ControlledBrowserBlocklist.id == uuid.UUID(uploaded_id)))
                    await db.commit()
