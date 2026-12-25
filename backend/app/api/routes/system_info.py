"""Read-only identity of the ForgeHub build currently serving requests."""

import os
from pathlib import Path
import re
from typing import Any

from alembic.script import ScriptDirectory
from fastapi import APIRouter
from sqlalchemy import text

from app.db.base import AsyncSessionLocal


router = APIRouter(prefix="/api/v1/system", tags=["system"])

FORGEHUB_GITHUB_REPO = "https://github.com/marcelodarckferreira/forgehub"
_BACKEND_ROOT = Path(__file__).resolve().parents[3]
_REPO_ROOT = _BACKEND_ROOT.parent
_RELEASE_HEADER_RE = re.compile(
    r"^##\s+\[?v?([0-9]+\.[0-9]+\.[0-9]+[^\]]*)\]?(?:\s*-\s*([0-9]{4}-[0-9]{2}-[0-9]{2}))?\s*$"
)
_SECTION_HEADER_RE = re.compile(r"^###\s+(.+?)\s*$")


def _resolve_app_version() -> str:
    env_val = os.environ.get("FORGEHUB_VERSION", "").strip()
    if env_val and env_val.lower() != "unknown":
        return env_val
    for candidate in (_REPO_ROOT / "VERSION", _BACKEND_ROOT / "VERSION", Path("VERSION")):
        try:
            if candidate.exists():
                val = candidate.read_text(encoding="utf-8").strip()
                if val:
                    return val
        except Exception:
            continue
    return "unknown"


def _parse_changelog(limit: int = 20) -> list[dict[str, Any]]:
    path = None
    for candidate in (
        _REPO_ROOT / "docs" / "releases" / "CHANGELOG.md",
        _REPO_ROOT / "CHANGELOG.md",
        _BACKEND_ROOT / "CHANGELOG.md",
    ):
        if candidate.exists():
            path = candidate
            break
    if path is None:
        return []
    try:
        raw = path.read_text(encoding="utf-8")
    except Exception:
        return []

    releases: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None

    for raw_line in raw.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        rel_match = _RELEASE_HEADER_RE.match(line)
        if rel_match:
            if current is not None:
                releases.append(current)
                if len(releases) >= limit:
                    current = None
                    break
            current = {
                "version": rel_match.group(1).strip(),
                "date": rel_match.group(2).strip() if rel_match.group(2) else None,
                "sections": [],
            }
            continue
        if line.startswith("## "):
            # Non-semver heading like "## Não publicado" — stop capturing versioned releases
            if current is not None:
                releases.append(current)
                current = None
            continue
        if current is None:
            continue
        sec_match = _SECTION_HEADER_RE.match(line)
        if sec_match:
            current["sections"].append({"title": sec_match.group(1).strip(), "items": []})
            continue
        if line.startswith(("- ", "* ")):
            item = line[2:].strip()
            if not item:
                continue
            if not current["sections"]:
                current["sections"].append({"title": "Alterações", "items": []})
            current["sections"][-1]["items"].append(item)

    if current is not None and len(releases) < limit:
        releases.append(current)
    return releases


async def _get_postgres_version() -> str:
    async with AsyncSessionLocal() as session:
        return str((await session.execute(text("SELECT version()"))).scalar_one())


def _latest_bundled_migration() -> str | None:
    try:
        scripts = ScriptDirectory(str(_BACKEND_ROOT / "alembic"))
        head_files = sorted(
            Path(scripts.get_revision(revision).path).name
            for revision in scripts.get_heads()
        )
    except Exception:
        return None
    return ", ".join(head_files) if head_files else None


async def _get_current_db_migration() -> str | None:
    async with AsyncSessionLocal() as session:
        for schema in ("company", "public"):
            try:
                res = await session.execute(text(f"SELECT version_num FROM {schema}.alembic_version LIMIT 1"))
                row = res.scalar_one_or_none()
                if row:
                    return str(row)
            except Exception:
                continue
    return None


@router.get("/version")
async def system_version() -> dict[str, Any]:
    app_version = _resolve_app_version()
    git_sha = os.environ.get("FORGEHUB_GIT_SHA", "unknown")
    try:
        postgres_version = await _get_postgres_version()
    except Exception:
        postgres_version = None
    try:
        current_db_migration = await _get_current_db_migration()
    except Exception:
        current_db_migration = None
    changelog = _parse_changelog()
    current_rel = next((r for r in changelog if r["version"] == app_version), None)
    release_date = current_rel["date"] if current_rel else (changelog[0]["date"] if changelog else None)
    return {
        "app_version": app_version,
        "git_sha": git_sha,
        "git_commit_url": (
            f"{FORGEHUB_GITHUB_REPO}/commit/{git_sha}"
            if git_sha != "unknown"
            else None
        ),
        "build_date": os.environ.get("FORGEHUB_BUILD_DATE", "unknown"),
        "postgres_version": postgres_version,
        "latest_migration_bundled": _latest_bundled_migration(),
        "current_db_migration": current_db_migration,
        "github_repo_url": FORGEHUB_GITHUB_REPO,
        "release_date": release_date,
        "changelog": changelog,
    }
