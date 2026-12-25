"""Isolated unit tests for Security CVEs & GitHub Dependabot monitoring.

Uses an in-memory SQLite AsyncSession — NEVER touches production PostgreSQL.
Mocks ForgeVault and GitHub REST API via httpx.MockTransport.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core import security_cves as svc
from app.db.base import Base
from app.db.models.notification import Notification
from app.db.models.project import Project
from app.db.models.security_cve import (
    SecurityCveAlert,
    SecurityCveConfig,
    SecurityMonitoredRepo,
    SecuritySyncRun,
)


@pytest_asyncio.fixture
async def db_session() -> AsyncSession:
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        execution_options={"schema_translate_map": {"company": None}},
    )
    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all,
            tables=[
                Project.__table__,
                Notification.__table__,
                SecurityCveConfig.__table__,
                SecurityMonitoredRepo.__table__,
                SecurityCveAlert.__table__,
                SecuritySyncRun.__table__,
            ],
        )
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        yield session
    await engine.dispose()


def test_validation_and_redaction():
    assert svc.validate_vault_secret_name("GITHUB_DEPENDABOT_TOKEN") == "GITHUB_DEPENDABOT_TOKEN"
    assert svc.validate_vault_secret_name("DEPENDABOT_PAT_PROD") == "DEPENDABOT_PAT_PROD"
    assert svc.validate_vault_secret_name("SECURITY_CVE_READ_TOKEN") == "SECURITY_CVE_READ_TOKEN"
    for bad in ("lower_case_not_allowed", "BAD;INJECT", "WS_CLIENT_PC01_SSH_KEY", "RUSTDESK_SERVER_KEY", "OTHER_SECRET"):
        with pytest.raises(ValueError):
            svc.validate_vault_secret_name(bad)

    assert svc.validate_github_slug("darckware", "Dashboard-SAEDAS") == ("darckware", "Dashboard-SAEDAS")
    with pytest.raises(ValueError):
        svc.validate_github_slug("darckware/evil", "repo")
    with pytest.raises(ValueError):
        svc.validate_github_slug("darckware", "..")

    assert svc._safe_github_html_url("https://github.com/darckware/darckware/security/dependabot/1") is not None
    assert svc._safe_github_html_url("javascript:alert(1)") is None
    assert svc._safe_github_html_url("http://github.com/darckware/darckware") is None
    assert svc._safe_github_html_url("https://evil.example.com/darckware/darckware") is None

    expected = "/repos/darckware/darckware/dependabot/alerts"
    assert (
        svc._next_link(
            '<https://api.github.com/repos/darckware/darckware/dependabot/alerts?page=2>; rel="next"',
            expected,
        )
        == "https://api.github.com/repos/darckware/darckware/dependabot/alerts?page=2"
    )
    assert svc._next_link('<https://evil.com/repos/darckware/darckware/dependabot/alerts?page=2>; rel="next"', expected) is None
    assert svc._next_link('<https://api.github.com/user/repos?page=2>; rel="next"', expected) is None

    redacted = svc._sanitize_error("Failed with github_pat_11ABCDEF1234567890 ghr_abc123456 fv_sa_secret999 Bearer supersecret")
    assert "github_pat_" not in redacted
    assert "ghr_" not in redacted
    assert "fv_sa_" not in redacted
    assert "supersecret" not in redacted
    assert "[REDACTED]" in redacted


@pytest.mark.asyncio
async def test_default_seed_includes_darckware_site_and_excludes_hermes(db_session: AsyncSession):
    repos = await svc.ensure_default_repos(db_session)
    cfg = await svc.get_or_create_config(db_session)

    slugs = {f"{r.owner}/{r.repo}" for r in repos}
    assert "darckware/darckware" in slugs
    assert "darckware/forgehub" in slugs
    assert "darckware/Dashboard-SAEDAS" in slugs
    assert "darckware/coreti" in slugs
    assert "darckware/SEMUG" in slugs
    assert all(r.repo.lower() != "hermes" for r in repos)

    site_repo = next(r for r in repos if r.repo == "darckware")
    assert site_repo.category == "site"
    assert cfg.sync_interval_hours == 168  # weekly default
    assert cfg.vault_secret_name == "GITHUB_DEPENDABOT_TOKEN"
    assert cfg.auto_sync_enabled is True
    assert cfg.notify_on_critical_high is True


@pytest.mark.asyncio
async def test_store_token_routes_exclusively_to_forgevault(monkeypatch):
    mock_store = AsyncMock(return_value="sec-uuid-123")
    monkeypatch.setattr(svc, "vault_store", mock_store)

    secret_id = await svc.store_github_token_in_vault("GITHUB_DEPENDABOT_TOKEN", "github_pat_fake_1234567890")
    assert secret_id == "sec-uuid-123"
    mock_store.assert_awaited_once()
    kwargs = mock_store.await_args.kwargs
    assert kwargs["name"] == "GITHUB_DEPENDABOT_TOKEN"
    assert kwargs["secret_type"] == "ApiKey"


@pytest.mark.asyncio
async def test_sync_paginates_alerts_emits_deduped_notifications_and_tracks_fixes(
    db_session: AsyncSession, monkeypatch
):
    await svc.ensure_default_repos(db_session)
    # Keep only darckware/darckware enabled for a crisp focused sync test.
    all_repos = (await db_session.execute(select(SecurityMonitoredRepo))).scalars().all()
    for r in all_repos:
        r.enabled = r.repo == "darckware"
    await db_session.commit()

    monkeypatch.setattr(svc, "vault_reveal_name", AsyncMock(return_value="github_pat_test_token_12345"))

    # Pass 1: 1 critical open (page 1) + 1 low open (page 2) + 1 already fixed
    pass_mode = {"fixed_first": False}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Bearer github_pat_test_token_12345"
        if request.url.path == "/repos/darckware/darckware":
            return httpx.Response(200, json={"private": True})
        if request.url.path == "/repos/darckware/darckware/dependabot/alerts":
            page = request.url.params.get("page", "1")
            if page == "1":
                first_state = "fixed" if pass_mode["fixed_first"] else "open"
                return httpx.Response(
                    200,
                    headers={"Link": '<https://api.github.com/repos/darckware/darckware/dependabot/alerts?per_page=100&page=2>; rel="next"'},
                    json=[
                        {
                            "number": 101,
                            "state": first_state,
                            "created_at": "2026-12-20T10:00:00Z",
                            "fixed_at": "2026-12-25T12:00:00Z" if first_state == "fixed" else None,
                            "html_url": "https://github.com/darckware/darckware/security/dependabot/101",
                            "dependency": {
                                "package": {"name": "next", "ecosystem": "npm"},
                                "manifest_path": "frontend/package-lock.json",
                            },
                            "security_vulnerability": {
                                "severity": "critical",
                                "vulnerable_version_range": "< 16.5.3",
                                "first_patched_version": {"identifier": "16.5.3"},
                            },
                            "security_advisory": {
                                "cve_id": "CVE-2026-99999",
                                "ghsa_id": "GHSA-aaaa-bbbb-cccc",
                                "summary": "Critical Next.js issue",
                                "cvss": {"score": 9.8},
                            },
                        }
                    ],
                )
            return httpx.Response(
                200,
                json=[
                    {
                        "number": 102,
                        "state": "open",
                        "created_at": "2026-12-21T10:00:00Z",
                        "html_url": "https://github.com/darckware/darckware/security/dependabot/102",
                        "dependency": {
                            "package": {"name": "minimatch", "ecosystem": "npm"},
                            "manifest_path": "frontend/package-lock.json",
                        },
                        "security_vulnerability": {
                            "severity": "low",
                            "vulnerable_version_range": "< 11.0.10",
                            "first_patched_version": {"identifier": "11.0.10"},
                        },
                        "security_advisory": {
                            "cve_id": None,
                            "ghsa_id": "GHSA-low1-low2-low3",
                            "summary": "Low severity regex issue",
                            "cvss": {"score": 3.1},
                        },
                    }
                ],
            )
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        run1 = await svc.run_security_cve_sync(db_session, trigger="manual", triggered_by="marcelo", http_client=client)
        assert run1.status == "completed"
        assert run1.repos_synced == 1
        assert run1.repos_failed == 0
        assert run1.alerts_total_open == 2
        assert run1.new_alerts_count == 2
        assert run1.fixed_alerts_count == 0

        # Only the Critical alert should emit a Notification (Low must NOT notify).
        notifs = (await db_session.execute(select(Notification))).scalars().all()
        assert len(notifs) == 1
        assert notifs[0].severity == "error"
        assert "CVE-2026-99999" in notifs[0].title

        # Second sync with same state must NOT duplicate notifications or new alerts.
        run2 = await svc.run_security_cve_sync(db_session, trigger="manual", triggered_by="marcelo", http_client=client)
        assert run2.new_alerts_count == 0
        notifs_after = (await db_session.execute(select(Notification))).scalars().all()
        assert len(notifs_after) == 1

        # Pass 3: critical alert #101 is now fixed on GitHub.
        pass_mode["fixed_first"] = True
        run3 = await svc.run_security_cve_sync(db_session, trigger="scheduled", triggered_by="scheduler", http_client=client)
        assert run3.fixed_alerts_count == 1
        assert run3.alerts_total_open == 1

        site_repo = (
            await db_session.execute(select(SecurityMonitoredRepo).where(SecurityMonitoredRepo.repo == "darckware"))
        ).scalar_one()
        assert site_repo.critical_count == 0
        assert site_repo.low_count == 1
        assert site_repo.fixed_count == 1


@pytest.mark.asyncio
async def test_weekly_scheduler_respects_interval_and_toggle(db_session: AsyncSession, monkeypatch):
    cfg = await svc.get_or_create_config(db_session)
    cfg.auto_sync_enabled = True
    cfg.sync_interval_hours = 168
    cfg.last_auto_sync_at = datetime.now(timezone.utc) - timedelta(hours=24)
    await db_session.commit()

    # Not due yet (only 24h elapsed of 168h).
    assert await svc.run_due_security_cve_sync(db_session) is None

    # Disable auto-sync even when overdue -> must skip.
    cfg.last_auto_sync_at = datetime.now(timezone.utc) - timedelta(hours=200)
    cfg.auto_sync_enabled = False
    await db_session.commit()
    assert await svc.run_due_security_cve_sync(db_session) is None

    # Re-enable with overdue timestamp -> triggers scheduled sync.
    cfg.auto_sync_enabled = True
    await db_session.commit()
    called = AsyncMock(return_value=SecuritySyncRun(trigger="scheduled", status="completed", started_at=datetime.now(timezone.utc)))
    monkeypatch.setattr(svc, "run_security_cve_sync", called)
    result = await svc.run_due_security_cve_sync(db_session)
    assert result is not None
    called.assert_awaited_once()
    assert called.await_args.kwargs["trigger"] == "scheduled"


@pytest.mark.asyncio
async def test_discover_repos_excludes_hermes_and_archived(db_session: AsyncSession, monkeypatch):
    await svc.ensure_default_repos(db_session)
    monkeypatch.setattr(svc, "vault_reveal_name", AsyncMock(return_value="github_pat_test_token_12345"))

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=[
                {"owner": {"login": "darckware"}, "name": "darckware", "private": True, "archived": False, "description": "Site"},
                {"owner": {"login": "darckware"}, "name": "Hermes", "private": True, "archived": False, "description": "Excluded"},
                {"owner": {"login": "darckware"}, "name": "moodle", "private": True, "archived": False, "description": "LMS"},
                {"owner": {"login": "darckware"}, "name": "old-repo", "private": True, "archived": True, "description": "Archived"},
            ],
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        discovered = await svc.discover_github_repos(db_session, owner="darckware", http_client=client)

    names = [d["repo"] for d in discovered]
    assert "darckware" in names
    assert "moodle" in names
    assert "Hermes" not in names
    assert "old-repo" not in names
    by_name = {d["repo"]: d for d in discovered}
    assert by_name["darckware"]["already_monitored"] is True
    assert by_name["moodle"]["already_monitored"] is False


@pytest.mark.asyncio
async def test_api_routes_and_rbac_guards(db_session: AsyncSession):
    import uuid
    from fastapi import FastAPI
    from app.api.routes import security_cves as route_mod
    from app.core.deps import get_current_user
    from app.db.base import get_db
    from app.db.models.user import User

    app = FastAPI()
    app.include_router(route_mod.router)

    admin_user = User(id=uuid.uuid4(), username="marcelo", email="m@darckware.net", hashed_password="x", is_active=True, is_admin=True)
    regular_user = User(id=uuid.uuid4(), username="viewer", email="v@darckware.net", hashed_password="x", is_active=True, is_admin=False, profile_id=None)
    current = {"user": admin_user}

    async def override_db():
        yield db_session

    async def override_user():
        return current["user"]

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = override_user

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # Admin can view overview, repos (including Darckware site), and update weekly schedule
        ov = await client.get("/api/v1/security-cves/overview")
        assert ov.status_code == 200
        assert ov.json()["total_repos"] == 10
        assert ov.json()["sync_interval_hours"] == 168

        upd = await client.put("/api/v1/security-cves/config", json={"sync_interval_hours": 24, "auto_sync_enabled": True})
        assert upd.status_code == 200
        assert upd.json()["sync_interval_hours"] == 24

        # Non-admin without profile is denied on both read and admin-only ForgeVault write
        current["user"] = regular_user
        denied_ov = await client.get("/api/v1/security-cves/overview")
        assert denied_ov.status_code == 403
        denied_vault = await client.post(
            "/api/v1/security-cves/config/vault-token",
            json={"token": "github_pat_unauthorized_123456"},
        )
        assert denied_vault.status_code == 403

        # Admin is rejected with 422 when trying to touch an unrelated ForgeVault secret namespace
        current["user"] = admin_user
        bad_ns = await client.put("/api/v1/security-cves/config", json={"vault_secret_name": "RUSTDESK_SERVER_KEY"})
        assert bad_ns.status_code == 422

        # Overlapping manual sync while lock is held returns 409 Conflict
        async with svc._SYNC_LOCK:
            conflict = await client.post("/api/v1/security-cves/sync")
            assert conflict.status_code == 409

