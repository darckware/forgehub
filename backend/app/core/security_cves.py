"""Core service for Security CVE & GitHub Dependabot monitoring.

Key security invariants:
- GitHub PATs live EXCLUSIVELY in ForgeVault (stored/rotated via `vault_store`
  and revealed per-sync via `vault_reveal_name`). They are NEVER persisted in
  ForgeHub's PostgreSQL database and NEVER logged or returned by any API.
- Secret names are strictly namespaced to `^(?:GITHUB|DEPENDABOT|SECURITY_CVE)_`
  so this module can NEVER overwrite or exfiltrate unrelated ForgeVault secrets
  (such as `WS_*` or `RUSTDESK_*` infrastructure credentials).
- `darckware/Hermes` is excluded from default seeding and discovery defaults
  (Marcelo's explicit boundary).
- Sync runs are serialized (`_SYNC_LOCK`), bounded (timeout + max 20 pages per
  repository + `follow_redirects=False`), validate all external URLs strictly,
  and sanitize all error messages before persisting them.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse

import httpx
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.forgevault import VaultUnavailable, vault_reveal_name, vault_store
from app.db.models.notification import Notification
from app.db.models.project import Project
from app.db.models.security_cve import (
    ALERT_SEVERITIES,
    ALERT_STATES,
    SecurityCveAlert,
    SecurityCveConfig,
    SecurityMonitoredRepo,
    SecuritySyncRun,
)

logger = logging.getLogger(__name__)

GITHUB_API_BASE = "https://api.github.com"
GITHUB_API_VERSION = "2022-11-28"
MAX_DEPENDABOT_PAGES = 20

# Dedicated namespace prefix prevents touching WS_*, RUSTDESK_*, or other ForgeVault secrets.
VAULT_SECRET_NAME_RE = re.compile(r"^(?:GITHUB|DEPENDABOT|SECURITY_CVE)_[A-Z0-9_]{1,100}$")
GITHUB_OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
GITHUB_REPO_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
EXCLUDED_DISCOVERY_REPOS = frozenset({"hermes"})

_SYNC_LOCK = asyncio.Lock()

# Canonical Darckware ecosystem catalog (Site Darckware first; Hermes excluded).
DEFAULT_MONITORED_REPOS: tuple[dict[str, str], ...] = (
    {
        "owner": "darckware",
        "repo": "darckware",
        "display_name": "Site Darckware & Plataforma",
        "category": "site",
        "visibility": "private",
        "working_dir_hint": "/root/project/darckware",
    },
    {
        "owner": "darckware",
        "repo": "forgehub",
        "display_name": "ForgeHub Control Plane",
        "category": "platform",
        "visibility": "public",
        "working_dir_hint": "/root/project/forgehub",
    },
    {
        "owner": "darckware",
        "repo": "forgerouter",
        "display_name": "ForgeRouter Gateway",
        "category": "platform",
        "visibility": "public",
        "working_dir_hint": "/root/project/forgerouter",
    },
    {
        "owner": "darckware",
        "repo": "forgevault",
        "display_name": "ForgeVault Security",
        "category": "platform",
        "visibility": "public",
        "working_dir_hint": "/root/project/forgevault",
    },
    {
        "owner": "darckware",
        "repo": "forgeauth",
        "display_name": "ForgeAuth IAM",
        "category": "platform",
        "visibility": "private",
        "working_dir_hint": "/root/project/forgeauth",
    },
    {
        "owner": "darckware",
        "repo": "Dashboard-SAEDAS",
        "display_name": "SAEDAS Platform",
        "category": "product",
        "visibility": "private",
        "working_dir_hint": "/root/project/saedas",
    },
    {
        "owner": "darckware",
        "repo": "coreti",
        "display_name": "CoreTI Platform",
        "category": "product",
        "visibility": "private",
        "working_dir_hint": "/root/project/coreti",
    },
    {
        "owner": "darckware",
        "repo": "duplica",
        "display_name": "Duplica Reprografia",
        "category": "product",
        "visibility": "public",
        "working_dir_hint": "/root/project/duplica",
    },
    {
        "owner": "darckware",
        "repo": "filenest",
        "display_name": "FileNest",
        "category": "product",
        "visibility": "private",
        "working_dir_hint": "/root/project/filenest",
    },
    {
        "owner": "darckware",
        "repo": "SEMUG",
        "display_name": "SEMUG",
        "category": "client",
        "visibility": "private",
        "working_dir_hint": "",
    },
)


class TokenResolutionError(RuntimeError):
    """Raised when the GitHub Dependabot token cannot be resolved from ForgeVault."""


class SyncAlreadyRunningError(RuntimeError):
    """Raised when a manual sync is requested while another sync is already in flight."""


def validate_vault_secret_name(name: str) -> str:
    cleaned = (name or "").strip()
    if not VAULT_SECRET_NAME_RE.match(cleaned):
        raise ValueError(
            "Secret name must be UPPER_SNAKE_CASE starting with GITHUB_, DEPENDABOT_, or SECURITY_CVE_ "
            "(e.g. GITHUB_DEPENDABOT_TOKEN)"
        )
    return cleaned


def validate_github_slug(owner: str, repo: str) -> tuple[str, str]:
    o = (owner or "").strip()
    r = (repo or "").strip()
    if not GITHUB_OWNER_RE.match(o):
        raise ValueError(f"Invalid GitHub owner: '{owner}'")
    if not GITHUB_REPO_RE.match(r) or r in {".", ".."}:
        raise ValueError(f"Invalid GitHub repository name: '{repo}'")
    return o, r


def _safe_github_html_url(raw: str | None) -> str | None:
    """Allow only https://github.com/... URLs for persisted/rendered links."""
    if not raw or not isinstance(raw, str):
        return None
    cleaned = raw.strip()
    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return None
    if parsed.scheme != "https" or parsed.netloc.lower() != "github.com":
        return None
    if not parsed.path or parsed.path.startswith("//"):
        return None
    return cleaned[:600]


def _parse_iso_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _normalize_severity(raw: str | None) -> str:
    val = (raw or "medium").strip().lower()
    if val == "moderate":
        return "medium"
    return val if val in ALERT_SEVERITIES else "medium"


def _normalize_state(raw: str | None) -> str:
    val = (raw or "open").strip().lower()
    return val if val in ALERT_STATES else "open"


def _sanitize_error(exc: Exception | str, token: str | None = None) -> str:
    text = str(exc).strip() or type(exc).__name__
    if token and len(token) >= 6:
        text = text.replace(token, "[REDACTED]")
    text = re.sub(r"\b(?:ghp_|github_pat_|gho_|ghu_|ghs_|ghr_|fv_sa_)[A-Za-z0-9_-]+", "[REDACTED]", text)
    text = re.sub(r"(?i)\bBearer\s+\S+", "Bearer [REDACTED]", text)
    return text[:480]


def _next_link(link_header: str | None, expected_path: str) -> str | None:
    """Parse RFC 5988 Link header and strictly pin pagination to api.github.com + expected_path."""
    if not link_header:
        return None
    for part in link_header.split(","):
        match = re.match(r"^\s*<([^>]+)>\s*;(.*)$", part.strip())
        if not match:
            continue
        url, params = match.group(1).strip(), match.group(2)
        if not re.search(r'(?:^|;)\s*rel\s*=\s*"?next"?(?:\s*;|\s*$)', params):
            continue
        try:
            parsed = urlparse(url)
        except ValueError:
            continue
        if (
            parsed.scheme == "https"
            and parsed.netloc.lower() == "api.github.com"
            and parsed.path == expected_path
        ):
            return url
    return None


async def get_or_create_config(db: AsyncSession) -> SecurityCveConfig:
    result = await db.execute(select(SecurityCveConfig).where(SecurityCveConfig.singleton_key == "default"))
    cfg = result.scalar_one_or_none()
    if cfg is not None:
        return cfg

    try:
        async with db.begin_nested():
            cfg = SecurityCveConfig(
                singleton_key="default",
                vault_secret_name="GITHUB_DEPENDABOT_TOKEN",
                github_org="darckware",
                auto_sync_enabled=True,
                sync_interval_hours=168,
                notify_on_critical_high=True,
            )
            db.add(cfg)
            await db.flush()
        return cfg
    except IntegrityError:
        result = await db.execute(select(SecurityCveConfig).where(SecurityCveConfig.singleton_key == "default"))
        return result.scalar_one()


async def ensure_default_repos(db: AsyncSession) -> list[SecurityMonitoredRepo]:
    """Ensure singleton config and initial Darckware ecosystem catalog exist.

    Race-safe under concurrent first-load requests via nested savepoints.
    Only seeds DEFAULT_MONITORED_REPOS when the table is completely empty so
    operator deletions remain respected afterwards.
    """
    await get_or_create_config(db)
    existing_count = (await db.execute(select(func.count(SecurityMonitoredRepo.id)))).scalar_one()
    if existing_count == 0:
        projects = list((await db.execute(select(Project))).scalars().all())
        project_by_dir = {
            (p.working_directory_path or "").rstrip("/"): p.id
            for p in projects
            if p.working_directory_path
        }
        for entry in DEFAULT_MONITORED_REPOS:
            hint = entry["working_dir_hint"].rstrip("/")
            try:
                async with db.begin_nested():
                    db.add(
                        SecurityMonitoredRepo(
                            project_id=project_by_dir.get(hint) if hint else None,
                            owner=entry["owner"],
                            repo=entry["repo"],
                            display_name=entry["display_name"],
                            category=entry["category"],
                            visibility=entry["visibility"],
                            enabled=True,
                            last_sync_status="never",
                        )
                    )
                    await db.flush()
            except IntegrityError:
                pass
        await db.commit()

    rows = (
        await db.execute(
            select(SecurityMonitoredRepo).order_by(
                SecurityMonitoredRepo.open_count.desc(),
                SecurityMonitoredRepo.display_name.asc(),
            )
        )
    ).scalars().all()
    return list(rows)


async def resolve_github_token(config: SecurityCveConfig) -> tuple[str, str]:
    """Resolve the GitHub PAT from ForgeVault (primary) with env fallback.

    Returns (token, source) where source is 'forgevault' or 'env'.
    Never logs the token.
    """
    secret_name = validate_vault_secret_name(config.vault_secret_name)
    try:
        token = (await vault_reveal_name(secret_name)).strip()
        if token:
            return token, "forgevault"
    except VaultUnavailable as exc:
        env_fallback = os.environ.get("GITHUB_DEPENDABOT_TOKEN", "").strip()
        if env_fallback:
            return env_fallback, "env"
        raise TokenResolutionError(
            f"Segredo '{secret_name}' indisponível no ForgeVault ({_sanitize_error(exc.detail)}). "
            "Cadastre o Fine-Grained PAT do GitHub (Dependabot alerts: Read-only) no ForgeVault "
            "ou pela aba Configuração deste módulo."
        ) from exc

    raise TokenResolutionError(f"Segredo '{secret_name}' no ForgeVault está vazio.")


async def store_github_token_in_vault(secret_name: str, token_value: str) -> str:
    """Persist/rotate the GitHub PAT inside ForgeVault (never ForgeHub DB)."""
    clean_name = validate_vault_secret_name(secret_name)
    clean_token = (token_value or "").strip()
    if len(clean_token) < 10:
        raise ValueError("Token do GitHub inválido (muito curto).")
    return await vault_store(
        name=clean_name,
        value=clean_token,
        description="GitHub Fine-Grained PAT (Dependabot alerts read-only) usado pelo ForgeHub CVEs & Dependabot",
        secret_type="ApiKey",
    )


def _github_headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": GITHUB_API_VERSION,
        "User-Agent": "ForgeHub-SecurityCVE-Monitor/1.0",
    }


@dataclass
class RepoSyncOutcome:
    ok: bool
    open_count: int = 0
    new_open_alerts: list[SecurityCveAlert] | None = None
    fixed_count_delta: int = 0
    error: str | None = None


async def test_github_connection(
    db: AsyncSession,
    *,
    http_client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Verify ForgeVault secret retrieval + GitHub API authentication & rate limit."""
    cfg = await get_or_create_config(db)
    now = datetime.now(timezone.utc)
    token: str | None = None
    try:
        token, source = await resolve_github_token(cfg)
    except (TokenResolutionError, ValueError) as exc:
        cfg.last_test_at = now
        cfg.last_test_ok = False
        cfg.last_test_message = _sanitize_error(exc)
        await db.commit()
        return {
            "ok": False,
            "source": None,
            "vault_secret_name": cfg.vault_secret_name,
            "message": cfg.last_test_message,
            "rate_limit_remaining": None,
            "github_login": None,
        }

    own_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=15.0, follow_redirects=False)
    try:
        resp = await client.get(f"{GITHUB_API_BASE}/user", headers=_github_headers(token))
        remaining = resp.headers.get("X-RateLimit-Remaining")
        if resp.status_code == 200:
            payload = resp.json() if resp.content else {}
            login = (payload or {}).get("login") or "authenticated"
            msg = f"Conectado via {source} ({cfg.vault_secret_name}) como @{login}"
            if remaining is not None:
                msg += f" · rate limit restante: {remaining}"
            cfg.last_test_at = now
            cfg.last_test_ok = True
            cfg.last_test_message = msg[:500]
            await db.commit()
            return {
                "ok": True,
                "source": source,
                "vault_secret_name": cfg.vault_secret_name,
                "message": cfg.last_test_message,
                "rate_limit_remaining": int(remaining) if remaining and remaining.isdigit() else None,
                "github_login": login,
            }
        # Fine-grained PATs without account user:read return 403 on /user — probe /rate_limit instead.
        rl_resp = await client.get(f"{GITHUB_API_BASE}/rate_limit", headers=_github_headers(token))
        if rl_resp.status_code == 200:
            rl_payload = rl_resp.json() if rl_resp.content else {}
            core = (rl_payload or {}).get("resources", {}).get("core", {})
            rem = core.get("remaining")
            msg = f"Token válido via {source} ({cfg.vault_secret_name}) · rate limit restante: {rem}"
            cfg.last_test_at = now
            cfg.last_test_ok = True
            cfg.last_test_message = msg[:500]
            await db.commit()
            return {
                "ok": True,
                "source": source,
                "vault_secret_name": cfg.vault_secret_name,
                "message": cfg.last_test_message,
                "rate_limit_remaining": rem if isinstance(rem, int) else None,
                "github_login": None,
            }
        msg = f"GitHub recusou autenticação (HTTP {resp.status_code})"
        cfg.last_test_at = now
        cfg.last_test_ok = False
        cfg.last_test_message = msg
        await db.commit()
        return {
            "ok": False,
            "source": source,
            "vault_secret_name": cfg.vault_secret_name,
            "message": msg,
            "rate_limit_remaining": None,
            "github_login": None,
        }
    except (httpx.HTTPError, ValueError) as exc:
        msg = f"Falha ao consultar GitHub: {_sanitize_error(exc, token)}"
        cfg.last_test_at = now
        cfg.last_test_ok = False
        cfg.last_test_message = msg
        await db.commit()
        return {
            "ok": False,
            "source": source,
            "vault_secret_name": cfg.vault_secret_name,
            "message": msg,
            "rate_limit_remaining": None,
            "github_login": None,
        }
    finally:
        if own_client:
            await client.aclose()


async def discover_github_repos(
    db: AsyncSession,
    *,
    owner: str | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> list[dict[str, Any]]:
    """List repositories from GitHub for the configured owner, excluding Hermes."""
    cfg = await get_or_create_config(db)
    target_owner = (owner or cfg.github_org or "darckware").strip()
    if not GITHUB_OWNER_RE.match(target_owner):
        raise ValueError(f"Invalid GitHub owner: '{target_owner}'")

    token, _ = await resolve_github_token(cfg)
    existing_rows = (await db.execute(select(SecurityMonitoredRepo))).scalars().all()
    monitored_keys = {(r.owner.lower(), r.repo.lower()) for r in existing_rows}

    own_client = http_client is None
    client = http_client or httpx.AsyncClient(timeout=20.0, follow_redirects=False)
    try:
        try:
            resp = await client.get(
                f"{GITHUB_API_BASE}/user/repos",
                params={"per_page": 100, "sort": "updated", "affiliation": "owner,organization_member"},
                headers=_github_headers(token),
            )
            if resp.status_code != 200:
                resp = await client.get(
                    f"{GITHUB_API_BASE}/users/{target_owner}/repos",
                    params={"per_page": 100, "sort": "updated"},
                    headers=_github_headers(token),
                )
            if resp.status_code != 200:
                raise RuntimeError(f"GitHub API returned HTTP {resp.status_code} while listing repositories")
            items = resp.json() or []
        except (httpx.HTTPError, ValueError) as exc:
            raise RuntimeError(f"Falha ao listar repositórios no GitHub: {_sanitize_error(exc, token)}") from exc

        discovered: list[dict[str, Any]] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            repo_owner = ((item.get("owner") or {}).get("login") or "").strip()
            repo_name = (item.get("name") or "").strip()
            if not repo_owner or not repo_name:
                continue
            if repo_owner.lower() != target_owner.lower():
                continue
            if repo_name.lower() in EXCLUDED_DISCOVERY_REPOS:
                continue
            if item.get("archived"):
                continue
            fallback_url = f"https://github.com/{repo_owner}/{repo_name}"
            discovered.append(
                {
                    "owner": repo_owner,
                    "repo": repo_name,
                    "full_name": f"{repo_owner}/{repo_name}",
                    "visibility": "private" if item.get("private") else "public",
                    "description": (item.get("description") or "")[:240],
                    "html_url": _safe_github_html_url(item.get("html_url")) or fallback_url,
                    "already_monitored": (repo_owner.lower(), repo_name.lower()) in monitored_keys,
                }
            )
        return discovered
    finally:
        if own_client:
            await client.aclose()


async def sync_repository_alerts(
    db: AsyncSession,
    repo: SecurityMonitoredRepo,
    token: str,
    http_client: httpx.AsyncClient,
) -> RepoSyncOutcome:
    """Sync all Dependabot alerts for a single repository and update counters."""
    now = datetime.now(timezone.utc)
    headers = _github_headers(token)
    alerts_path = f"/repos/{repo.owner}/{repo.repo}/dependabot/alerts"
    base_repo_url = f"{GITHUB_API_BASE}/repos/{repo.owner}/{repo.repo}"

    try:
        # Refresh visibility metadata (best effort).
        meta_resp = await http_client.get(base_repo_url, headers=headers)
        if meta_resp.status_code == 200:
            meta = meta_resp.json() if meta_resp.content else {}
            if isinstance(meta, dict) and "private" in meta:
                repo.visibility = "private" if meta.get("private") else "public"
        elif meta_resp.status_code == 404:
            repo.last_synced_at = now
            repo.last_sync_status = "error"
            repo.last_error = "Repositório não encontrado ou sem permissão no token do ForgeVault (HTTP 404)."
            return RepoSyncOutcome(ok=False, error=repo.last_error)

        # Fetch Dependabot alerts (paginated, bounded to MAX_DEPENDABOT_PAGES).
        raw_alerts: list[dict[str, Any]] = []
        next_url: str | None = f"{GITHUB_API_BASE}{alerts_path}?per_page=100"
        pages = 0
        while next_url and pages < MAX_DEPENDABOT_PAGES:
            resp = await http_client.get(next_url, headers=headers)
            if resp.status_code == 403:
                repo.last_synced_at = now
                repo.last_sync_status = "error"
                repo.last_error = (
                    "Acesso negado ao Dependabot (HTTP 403). Verifique se o Dependabot está habilitado "
                    "e se o PAT no ForgeVault tem permissão 'Dependabot alerts: Read-only'."
                )
                return RepoSyncOutcome(ok=False, error=repo.last_error)
            if resp.status_code == 404:
                repo.last_synced_at = now
                repo.last_sync_status = "error"
                repo.last_error = "Dependabot alerts indisponível para este repositório (HTTP 404)."
                return RepoSyncOutcome(ok=False, error=repo.last_error)
            if resp.status_code >= 400:
                repo.last_synced_at = now
                repo.last_sync_status = "error"
                repo.last_error = f"GitHub API retornou HTTP {resp.status_code} ao consultar Dependabot."
                return RepoSyncOutcome(ok=False, error=repo.last_error)

            batch = resp.json()
            if isinstance(batch, list):
                raw_alerts.extend(batch)
            next_url = _next_link(resp.headers.get("Link"), expected_path=alerts_path)
            pages += 1

        existing_rows = (
            await db.execute(select(SecurityCveAlert).where(SecurityCveAlert.repo_id == repo.id))
        ).scalars().all()
        existing_by_num = {row.github_alert_number: row for row in existing_rows}

        new_open_alerts: list[SecurityCveAlert] = []
        fixed_delta = 0

        for item in raw_alerts:
            if not isinstance(item, dict):
                continue
            num = item.get("number")
            if not isinstance(num, int):
                continue

            state = _normalize_state(item.get("state"))
            vuln = item.get("security_vulnerability") or {}
            advisory = item.get("security_advisory") or {}
            dep = item.get("dependency") or {}
            pkg = dep.get("package") or vuln.get("package") or {}

            severity = _normalize_severity(vuln.get("severity") or advisory.get("severity"))
            cve_id = advisory.get("cve_id")
            ghsa_id = advisory.get("ghsa_id")
            package_name = (pkg.get("name") or "unknown")[:255]
            ecosystem = (pkg.get("ecosystem") or "unknown").lower()[:64]
            manifest_path = (dep.get("manifest_path") or "")[:500] or None
            vulnerable_range = (vuln.get("vulnerable_version_range") or "")[:255] or None
            patched = vuln.get("first_patched_version")
            patched_version = (
                (patched.get("identifier") if isinstance(patched, dict) else str(patched or ""))[:120] or None
            )
            cvss = advisory.get("cvss") or {}
            cvss_score = cvss.get("score")
            if not isinstance(cvss_score, (int, float)):
                cvss_score = None
            summary = (advisory.get("summary") or "")[:2000] or None
            html_url = _safe_github_html_url(item.get("html_url"))
            first_detected_at = _parse_iso_dt(item.get("created_at"))
            fixed_at = _parse_iso_dt(item.get("fixed_at"))
            dismissed_at = _parse_iso_dt(item.get("dismissed_at"))

            row = existing_by_num.get(num)
            if row is None:
                row = SecurityCveAlert(
                    repo_id=repo.id,
                    github_alert_number=num,
                    state=state,
                    severity=severity,
                    cve_id=cve_id,
                    ghsa_id=ghsa_id,
                    package_name=package_name,
                    ecosystem=ecosystem,
                    manifest_path=manifest_path,
                    vulnerable_range=vulnerable_range,
                    patched_version=patched_version,
                    cvss_score=float(cvss_score) if cvss_score is not None else None,
                    summary=summary,
                    html_url=html_url,
                    first_detected_at=first_detected_at,
                    fixed_at=fixed_at,
                    dismissed_at=dismissed_at,
                    last_seen_at=now,
                )
                db.add(row)
                existing_by_num[num] = row
                if state == "open":
                    new_open_alerts.append(row)
            else:
                was_open = row.state == "open"
                row.state = state
                row.severity = severity
                row.cve_id = cve_id
                row.ghsa_id = ghsa_id
                row.package_name = package_name
                row.ecosystem = ecosystem
                row.manifest_path = manifest_path
                row.vulnerable_range = vulnerable_range
                row.patched_version = patched_version
                row.cvss_score = float(cvss_score) if cvss_score is not None else None
                row.summary = summary
                row.html_url = html_url
                row.first_detected_at = first_detected_at or row.first_detected_at
                row.fixed_at = fixed_at
                row.dismissed_at = dismissed_at
                row.last_seen_at = now
                if not was_open and state == "open":
                    new_open_alerts.append(row)
                elif was_open and state == "fixed":
                    fixed_delta += 1

        all_rows = list(existing_by_num.values())
        open_rows = [r for r in all_rows if r.state == "open"]
        repo.open_count = len(open_rows)
        repo.critical_count = sum(1 for r in open_rows if r.severity == "critical")
        repo.high_count = sum(1 for r in open_rows if r.severity == "high")
        repo.medium_count = sum(1 for r in open_rows if r.severity == "medium")
        repo.low_count = sum(1 for r in open_rows if r.severity == "low")
        repo.fixed_count = sum(1 for r in all_rows if r.state == "fixed")
        repo.dismissed_count = sum(1 for r in all_rows if r.state in ("dismissed", "auto_dismissed"))
        repo.last_synced_at = now
        repo.last_sync_status = "ok"
        repo.last_error = None

        return RepoSyncOutcome(
            ok=True,
            open_count=repo.open_count,
            new_open_alerts=new_open_alerts,
            fixed_count_delta=fixed_delta,
        )
    except (httpx.HTTPError, ValueError) as exc:
        repo.last_synced_at = now
        repo.last_sync_status = "error"
        repo.last_error = _sanitize_error(exc, token)
        return RepoSyncOutcome(ok=False, error=repo.last_error)


async def _emit_cve_notifications(
    db: AsyncSession,
    new_high_critical: list[tuple[SecurityMonitoredRepo, SecurityCveAlert]],
    occurred_at: datetime,
) -> int:
    """Create deduped, conflict-safe Notification bell entries for new Critical/High CVEs."""
    created = 0
    for repo, alert in new_high_critical:
        event_key = f"security_cve:{repo.owner}/{repo.repo}:{alert.github_alert_number}"
        existing = (
            await db.execute(select(Notification.id).where(Notification.event_key == event_key))
        ).scalar_one_or_none()
        if existing is not None:
            continue
        code = alert.cve_id or alert.ghsa_id or f"#{alert.github_alert_number}"
        sev_label = "CRÍTICO" if alert.severity == "critical" else "ALTO"
        title = f"[CVE {sev_label}] {repo.display_name}: {alert.package_name} ({code})"[:255]
        msg_parts = [f"Repositório: {repo.owner}/{repo.repo}", f"Pacote: {alert.package_name} ({alert.ecosystem})"]
        if alert.manifest_path:
            msg_parts.append(f"Manifesto: {alert.manifest_path}")
        if alert.patched_version:
            msg_parts.append(f"Versão corrigida: {alert.patched_version}")
        if alert.summary:
            msg_parts.append(alert.summary)
        try:
            async with db.begin_nested():
                db.add(
                    Notification(
                        source="system",
                        severity="error" if alert.severity == "critical" else "warning",
                        title=title,
                        message=" | ".join(msg_parts),
                        summary=alert.html_url,
                        event_key=event_key,
                        occurred_at=occurred_at,
                    )
                )
                await db.flush()
            created += 1
        except IntegrityError:
            pass
    return created


async def run_security_cve_sync(
    db: AsyncSession,
    *,
    trigger: str = "manual",
    triggered_by: str | None = None,
    repo_id: uuid.UUID | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> SecuritySyncRun:
    """Execute a serialized full or single-repository Dependabot sync run."""
    if _SYNC_LOCK.locked():
        raise SyncAlreadyRunningError("Já existe uma sincronização de CVEs em andamento. Aguarde a conclusão.")

    async with _SYNC_LOCK:
        await ensure_default_repos(db)
        cfg = await get_or_create_config(db)
        started_at = datetime.now(timezone.utc)
        t0 = time.monotonic()

        run = SecuritySyncRun(
            trigger=trigger if trigger in ("manual", "scheduled", "repo") else "manual",
            triggered_by=triggered_by,
            status="running",
            started_at=started_at,
        )
        db.add(run)
        await db.flush()

        try:
            token, _source = await resolve_github_token(cfg)
        except (TokenResolutionError, ValueError) as exc:
            finished_at = datetime.now(timezone.utc)
            run.status = "failed"
            run.finished_at = finished_at
            run.duration_ms = int((time.monotonic() - t0) * 1000)
            run.error_summary = _sanitize_error(exc)
            await db.commit()
            return run

        query = select(SecurityMonitoredRepo)
        if repo_id is not None:
            query = query.where(SecurityMonitoredRepo.id == repo_id)
        else:
            query = query.where(SecurityMonitoredRepo.enabled.is_(True))
        repos = list((await db.execute(query.order_by(SecurityMonitoredRepo.display_name.asc()))).scalars().all())

        own_client = http_client is None
        client = http_client or httpx.AsyncClient(timeout=20.0, follow_redirects=False)
        errors: list[str] = []
        new_high_critical: list[tuple[SecurityMonitoredRepo, SecurityCveAlert]] = []
        new_total = 0
        fixed_total = 0
        synced_ok = 0
        failed = 0

        try:
            for repo in repos:
                outcome = await sync_repository_alerts(db, repo, token, client)
                if outcome.ok:
                    synced_ok += 1
                    fixed_total += outcome.fixed_count_delta
                    for alert in outcome.new_open_alerts or []:
                        new_total += 1
                        if alert.severity in ("critical", "high"):
                            new_high_critical.append((repo, alert))
                else:
                    failed += 1
                    if outcome.error:
                        errors.append(f"{repo.owner}/{repo.repo}: {outcome.error}")
        finally:
            if own_client:
                await client.aclose()

        finished_at = datetime.now(timezone.utc)
        if cfg.notify_on_critical_high and new_high_critical:
            await _emit_cve_notifications(db, new_high_critical, finished_at)

        total_open = (
            await db.execute(
                select(func.coalesce(func.sum(SecurityMonitoredRepo.open_count), 0)).where(
                    SecurityMonitoredRepo.enabled.is_(True)
                )
            )
        ).scalar_one()

        run.finished_at = finished_at
        run.duration_ms = int((time.monotonic() - t0) * 1000)
        run.repos_synced = synced_ok
        run.repos_failed = failed
        run.alerts_total_open = int(total_open or 0)
        run.new_alerts_count = new_total
        run.fixed_alerts_count = fixed_total
        run.error_summary = "; ".join(errors)[:2000] if errors else None
        if failed == 0:
            run.status = "completed"
        elif synced_ok > 0:
            run.status = "partial"
        else:
            run.status = "failed"

        cfg.last_sync_at = finished_at
        if trigger == "scheduled":
            cfg.last_auto_sync_at = finished_at

        await db.commit()
        return run


async def run_due_security_cve_sync(
    db: AsyncSession,
    *,
    http_client: httpx.AsyncClient | None = None,
) -> SecuritySyncRun | None:
    """Called periodically by the background worker; runs only when interval elapsed."""
    if _SYNC_LOCK.locked():
        return None
    cfg = await get_or_create_config(db)
    if not cfg.auto_sync_enabled:
        return None
    now = datetime.now(timezone.utc)
    anchor = cfg.last_auto_sync_at or cfg.last_sync_at
    if anchor is not None:
        due_at = anchor + timedelta(hours=max(1, cfg.sync_interval_hours))
        if now < due_at:
            return None
    try:
        return await run_security_cve_sync(
            db,
            trigger="scheduled",
            triggered_by="scheduler",
            http_client=http_client,
        )
    except SyncAlreadyRunningError:
        return None
