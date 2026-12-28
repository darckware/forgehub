"""Customer-service rules and SOUL.md version control per external agent (Lara & Maia).

Marcelo, 2026-11-14: the rules of the agents that serve people outside the ecosystem (Lara: WhatsApp,
site, e-mail; Maia: WhatsApp) live in one standard-named file per channel, ``ATENDIMENTO_<CANAL>.md``.
Marcelo, 2026-12-27: extended with SemVer versioning, immutable snapshots (``agent_rule_revisions``),
line-by-line diff, 1-click rollback, and ``SOUL.md`` coverage under ForgeHub control.

ForgeHub's ``agent_service_rules`` row is the source. A save writes the file first (atomically) and
commits afterwards, so an unwritable profile aborts the save instead of leaving the agent on old rules
while the screen shows new ones.
"""
from __future__ import annotations

import difflib
import hashlib
import os
import re
import tempfile
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func, select, text as sql_text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models.governance import AuditEvent
from app.db.models.notification import Notification
from app.db.models.personal import AgentRuleRevision, AgentServiceRule

# Which agent owns which governed markdown documents.
SERVICE_RULE_PAIRS: dict[str, tuple[str, ...]] = {
    "lara": ("soul", "whatsapp", "site", "email"),
    "maia": ("soul", "whatsapp"),
}
# Hermes spills a hook's context above 10,000 characters to a file and shows the agent only its head
# and tail (tools/hook_output_spill.py); channel rules plus their header must stay under that.
SERVICE_RULE_MAX_CHARS = 9000
# SOUL.md is loaded directly by Hermes from HERMES_HOME without the 10k hook spill limit,
# aligned with ECO-068's 24,000-byte PROFILE_FILE_LIMITS["SOUL.md"].
SOUL_MAX_CHARS = 24000
CHANGE_SUMMARY_MAX_CHARS = 500
VALID_BUMP_TYPES = ("patch", "minor", "major")
_SEMVER_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")

AUDIT_ENTITY = "agent_service_rule"
OWNER = "marcelo"
_NAMESPACE = uuid.UUID("6f1d8a2e-3c55-4b7e-9a0d-2b7f4e1c9a51")

# What the host calls the profiles directory the backend sees at settings.SERVICE_RULES_PROFILES_ROOT.
HOST_PROFILES_ROOT = "/root/.hermes/profiles"


class ServiceRuleError(ValueError):
    """Invalid pair, bump type, or content (the route maps it to 404/422)."""


class ServiceRuleNotFound(LookupError):
    """Target revision not found for the given agent/channel pair (HTTP 404)."""


class ServiceRuleConflict(Exception):
    """The caller edited an older version than the one stored."""

    def __init__(self, current_hash: str | None):
        super().__init__("Service rules changed since they were loaded")
        self.current_hash = current_hash


class ServiceRuleFileError(Exception):
    """The profile file could not be written or read; nothing was saved."""


class ServiceRuleFileNotFound(ServiceRuleFileError):
    """The profile file does not exist on disk (HTTP 404 on import)."""


@dataclass(frozen=True)
class RuleFile:
    container_path: Path
    host_path: str
    name: str


@dataclass(frozen=True)
class DiffLine:
    kind: str  # "hunk" | "context" | "added" | "removed"
    text: str
    old_line: int | None
    new_line: int | None


@dataclass(frozen=True)
class DiffResult:
    from_label: str
    to_label: str
    added_lines: int
    removed_lines: int
    lines: list[DiffLine]


def file_name(channel: str) -> str:
    if channel == "soul":
        return "SOUL.md"
    return f"ATENDIMENTO_{channel.upper()}.md"


def max_chars_for(channel: str) -> int:
    return SOUL_MAX_CHARS if channel == "soul" else SERVICE_RULE_MAX_CHARS


def check_pair(agent: str, channel: str) -> None:
    if channel not in SERVICE_RULE_PAIRS.get(agent, ()):
        raise ServiceRuleError(f"{agent}/{channel} is not a service-rule pair")


def rule_file(agent: str, channel: str) -> RuleFile:
    check_pair(agent, channel)
    name = file_name(channel)
    return RuleFile(
        Path(settings.SERVICE_RULES_PROFILES_ROOT) / agent / name,
        f"{HOST_PROFILES_ROOT}/{agent}/{name}",
        name,
    )


def content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def entity_id(agent: str, channel: str) -> uuid.UUID:
    return uuid.uuid5(_NAMESPACE, f"{agent}:{channel}")


def parse_semver(version: str) -> tuple[int, int, int]:
    match = _SEMVER_RE.match((version or "").strip())
    if not match:
        raise ServiceRuleError(f"Invalid semantic version: {version!r}")
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def next_version(current_version: str | None, bump_type: str = "patch") -> str:
    if bump_type not in VALID_BUMP_TYPES:
        raise ServiceRuleError(f"Invalid bump_type: {bump_type!r}; expected one of {VALID_BUMP_TYPES}")
    if not current_version:
        return "1.0.0"
    major, minor, patch = parse_semver(current_version)
    if bump_type == "major":
        return f"{major + 1}.0.0"
    if bump_type == "minor":
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


def normalize(content: str, channel: str = "whatsapp") -> str:
    text = (content or "").replace("\r\n", "\n").strip()
    if not text:
        raise ServiceRuleError("Service rules cannot be empty")
    limit = max_chars_for(channel)
    if len(text) > limit:
        raise ServiceRuleError(f"Service rules exceed {limit} characters ({len(text)})")
    return text + "\n"


def normalize_summary(summary: str | None) -> str | None:
    if summary is None:
        return None
    cleaned = summary.replace("\r\n", "\n").strip()
    if not cleaned:
        return None
    if len(cleaned) > CHANGE_SUMMARY_MAX_CHARS:
        raise ServiceRuleError(
            f"Change summary exceeds {CHANGE_SUMMARY_MAX_CHARS} characters ({len(cleaned)})"
        )
    return cleaned


def _max_file_bytes(channel: str) -> int:
    # Up to 4 UTF-8 bytes per character plus generous margin for CRLF/whitespace before normalize().
    return max_chars_for(channel) * 4 + 65536


def _read_profile_file_checked(agent: str, channel: str) -> str:
    """Read an existing profile file with size bound and explicit error classification."""
    rf = rule_file(agent, channel)
    path = rf.container_path
    try:
        st = path.stat()
    except FileNotFoundError as exc:
        raise ServiceRuleFileNotFound(f"Profile file {rf.name} not found on disk") from exc
    except OSError as exc:
        raise ServiceRuleFileError(f"Could not stat {rf.name}: {type(exc).__name__}") from exc

    max_bytes = _max_file_bytes(channel)
    if st.st_size > max_bytes:
        raise ServiceRuleError(
            f"Profile file {rf.name} exceeds maximum readable size ({st.st_size} bytes > {max_bytes} bytes)"
        )
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ServiceRuleFileNotFound(f"Profile file {rf.name} not found on disk") from exc
    except UnicodeDecodeError as exc:
        raise ServiceRuleError(f"Profile file {rf.name} is not valid UTF-8") from exc
    except OSError as exc:
        raise ServiceRuleFileError(f"Could not read {rf.name}: {type(exc).__name__}") from exc


def file_state(agent: str, channel: str, row: AgentServiceRule | None) -> str:
    """in_sync | missing | differs | unknown (the profile isn't reachable or unreadable)."""
    path = rule_file(agent, channel).container_path
    if not path.parent.is_dir():
        return "unknown"
    try:
        if path.stat().st_size > _max_file_bytes(channel):
            return "differs"
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return "missing"
    except (OSError, UnicodeDecodeError):
        return "unknown"
    if row is None:
        return "differs"
    if content_hash(text) == row.content_hash:
        return "in_sync"
    canonical = text.replace("\r\n", "\n").strip()
    if canonical and content_hash(canonical + "\n") == row.content_hash:
        return "in_sync"
    return "differs"


def write_file(agent: str, channel: str, content: str) -> None:
    """Atomic replace (temp file + rename in the same directory), mode 0644."""
    path = rule_file(agent, channel).container_path
    if not path.parent.is_dir():
        raise ServiceRuleFileError(f"Profile directory {path.parent} not found")
    try:
        fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(content)
            os.chmod(tmp, 0o644)
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
    except OSError as exc:
        raise ServiceRuleFileError(f"Could not write {path}: {type(exc).__name__}") from exc


async def get_rule(db: AsyncSession, agent: str, channel: str, *, lock: bool = False) -> AgentServiceRule | None:
    query = select(AgentServiceRule).where(
        AgentServiceRule.agent_slug == agent,
        AgentServiceRule.channel == channel,
    )
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    return (await db.execute(query)).scalars().first()


async def list_rules(db: AsyncSession) -> list[tuple[str, str, AgentServiceRule | None]]:
    rows = {(r.agent_slug, r.channel): r for r in (await db.execute(select(AgentServiceRule))).scalars()}
    return [
        (agent, channel, rows.get((agent, channel)))
        for agent, channels in SERVICE_RULE_PAIRS.items()
        for channel in channels
    ]


async def count_revisions_map(db: AsyncSession) -> dict[tuple[str, str], int]:
    stmt = select(
        AgentRuleRevision.agent_slug,
        AgentRuleRevision.channel,
        func.count(AgentRuleRevision.id),
    ).group_by(AgentRuleRevision.agent_slug, AgentRuleRevision.channel)
    return {(slug, ch): int(cnt) for slug, ch, cnt in (await db.execute(stmt)).all()}


async def count_revisions(db: AsyncSession, agent: str, channel: str) -> int:
    stmt = select(func.count(AgentRuleRevision.id)).where(
        AgentRuleRevision.agent_slug == agent,
        AgentRuleRevision.channel == channel,
    )
    return int((await db.execute(stmt)).scalar_one() or 0)


@dataclass
class SaveResult:
    row: AgentServiceRule
    revision: AgentRuleRevision | None
    previous_content: str | None  # what the file held before, to restore it if the commit fails


async def save_rule(
    db: AsyncSession,
    agent: str,
    channel: str,
    content: str,
    actor: str,
    *,
    expected_hash: str | None = None,
    check_expected: bool = True,
    bump_type: str = "patch",
    change_summary: str | None = None,
    rolled_back_from_version: str | None = None,
    is_rollback: bool = False,
    write_disk: bool = True,
) -> SaveResult:
    """Validate, write the profile file, then stage the row, immutable revision, and audit event.

    Caller commits and, if the commit fails, calls ``restore_file`` with ``previous_content``.
    """
    check_pair(agent, channel)
    if bump_type not in VALID_BUMP_TYPES:
        raise ServiceRuleError(f"Invalid bump_type: {bump_type!r}")
    text = normalize(content, channel=channel)
    summary = normalize_summary(change_summary)

    # One writer per pair, also for the first save, when FOR UPDATE has no row to lock.
    await db.execute(
        sql_text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
        {"key": f"service_rule:{agent}:{channel}"},
    )
    row = await get_rule(db, agent, channel, lock=True)
    current = row.content_hash if row else None
    previous_version = row.current_version if row else None
    if check_expected and expected_hash != current:
        raise ServiceRuleConflict(current)

    new_hash = content_hash(text)
    if is_rollback and new_hash == current:
        label = f"v{rolled_back_from_version}" if rolled_back_from_version else "selecionada"
        raise ServiceRuleError(f"O conteúdo atual já é idêntico à versão {label}.")

    previous_content = _read_current_file(agent, channel)
    if write_disk:
        write_file(agent, channel, text)

    revision: AgentRuleRevision | None = None
    if row is None:
        assigned_version = "1.0.0"
        assigned_bump = "baseline"
        row = AgentServiceRule(
            agent_slug=agent,
            channel=channel,
            content=text,
            content_hash=new_hash,
            current_version=assigned_version,
            last_change_summary=summary,
            updated_by=actor,
        )
        db.add(row)
        revision = AgentRuleRevision(
            agent_slug=agent,
            channel=channel,
            version=assigned_version,
            bump_type=assigned_bump,
            content=text,
            content_hash=new_hash,
            previous_version=None,
            previous_hash=None,
            change_summary=summary,
            rolled_back_from_version=None,
            actor=actor,
        )
        db.add(revision)
    elif new_hash != current:
        assigned_version = next_version(row.current_version, "patch" if is_rollback else bump_type)
        assigned_bump = "rollback" if is_rollback else bump_type
        row.content = text
        row.content_hash = new_hash
        row.current_version = assigned_version
        row.last_change_summary = summary
        row.updated_by = actor
        revision = AgentRuleRevision(
            agent_slug=agent,
            channel=channel,
            version=assigned_version,
            bump_type=assigned_bump,
            content=text,
            content_hash=new_hash,
            previous_version=previous_version,
            previous_hash=current,
            change_summary=summary,
            rolled_back_from_version=rolled_back_from_version,
            actor=actor,
        )
        db.add(revision)

    if new_hash != current:
        event_type = "rolled_back" if is_rollback else "updated"
        db.add(
            AuditEvent(
                entity_type=AUDIT_ENTITY,
                entity_id=entity_id(agent, channel),
                event_type=event_type,
                actor=actor,
                payload={
                    "agent": agent,
                    "channel": channel,
                    "version": row.current_version,
                    "previous_version": previous_version,
                    "bump_type": revision.bump_type if revision else bump_type,
                    "change_summary": summary,
                    "rolled_back_from_version": rolled_back_from_version,
                    "content_hash": new_hash,
                    "previous_hash": current,
                    "chars": len(text.strip()),
                },
            )
        )
        if actor != OWNER:
            now = datetime.now(timezone.utc)
            db.add(
                Notification(
                    source="system",
                    severity="warning",
                    title=f"Regras de atendimento alteradas por {actor}: {agent} · {channel}"[:255],
                    message=(
                        "Um agente alterou regras de atendimento. Confira em Pessoal → Regras de atendimento "
                        "(Histórico) e faça rollback se não foi um pedido seu."
                    ),
                    event_key=f"service-rule:{agent}:{channel}:{new_hash}:{now.timestamp()}",
                    occurred_at=now,
                )
            )
    try:
        await db.flush()
    except BaseException:
        if write_disk:
            restore_file(agent, channel, previous_content)
        raise
    return SaveResult(row, revision, previous_content)


async def import_from_disk(
    db: AsyncSession,
    agent: str,
    channel: str,
    actor: str,
    *,
    change_summary: str | None = None,
) -> SaveResult:
    """Import an existing profile file from disk into ForgeHub as baseline/new revision without rewriting disk."""
    check_pair(agent, channel)
    raw = _read_profile_file_checked(agent, channel)
    summary = change_summary or f"Importado do arquivo atual do perfil ({file_name(channel)})"
    return await save_rule(
        db,
        agent,
        channel,
        raw,
        actor,
        check_expected=False,
        bump_type="patch",
        change_summary=summary,
        write_disk=False,
    )


async def rollback_rule(
    db: AsyncSession,
    agent: str,
    channel: str,
    target_revision_id: uuid.UUID,
    actor: str,
    *,
    expected_hash: str | None = None,
    change_summary: str | None = None,
) -> SaveResult:
    """Restore an immutable historical revision by creating a new rollback revision (never deletes history)."""
    check_pair(agent, channel)
    target = await get_revision(db, agent, channel, target_revision_id)
    if target is None:
        raise ServiceRuleNotFound(f"Revision {target_revision_id} not found for {agent}/{channel}")

    effective_summary = normalize_summary(change_summary) or f"Rollback para v{target.version}"
    return await save_rule(
        db,
        agent,
        channel,
        target.content,
        actor,
        expected_hash=expected_hash,
        check_expected=True,
        bump_type="patch",
        change_summary=effective_summary,
        rolled_back_from_version=target.version,
        is_rollback=True,
        write_disk=True,
    )


async def list_revisions(
    db: AsyncSession, agent: str, channel: str, limit: int = 50
) -> list[AgentRuleRevision]:
    check_pair(agent, channel)
    query = (
        select(AgentRuleRevision)
        .where(
            AgentRuleRevision.agent_slug == agent,
            AgentRuleRevision.channel == channel,
        )
        .order_by(AgentRuleRevision.created_at.desc(), AgentRuleRevision.id.desc())
        .limit(limit)
    )
    return list((await db.execute(query)).scalars())


async def get_revision(
    db: AsyncSession, agent: str, channel: str, revision_id: uuid.UUID
) -> AgentRuleRevision | None:
    check_pair(agent, channel)
    query = select(AgentRuleRevision).where(
        AgentRuleRevision.id == revision_id,
        AgentRuleRevision.agent_slug == agent,
        AgentRuleRevision.channel == channel,
    )
    return (await db.execute(query)).scalars().first()


def build_diff(old_text: str, new_text: str, from_label: str, to_label: str) -> DiffResult:
    """Compute a structured line-by-line unified diff between two snapshots."""
    old_lines = old_text.splitlines()
    new_lines = new_text.splitlines()
    raw = list(
        difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile=from_label,
            tofile=to_label,
            lineterm="",
            n=3,
        )
    )

    hunk_re = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")
    lines: list[DiffLine] = []
    added = 0
    removed = 0
    old_ln: int | None = None
    new_ln: int | None = None

    for entry in raw:
        if entry.startswith("---") or entry.startswith("+++"):
            continue
        if entry.startswith("@@"):
            m = hunk_re.match(entry)
            if m:
                old_ln = int(m.group(1))
                new_ln = int(m.group(2))
            lines.append(DiffLine(kind="hunk", text=entry, old_line=None, new_line=None))
            continue
        if entry.startswith("+"):
            added += 1
            lines.append(DiffLine(kind="added", text=entry[1:], old_line=None, new_line=new_ln))
            if new_ln is not None:
                new_ln += 1
        elif entry.startswith("-"):
            removed += 1
            lines.append(DiffLine(kind="removed", text=entry[1:], old_line=old_ln, new_line=None))
            if old_ln is not None:
                old_ln += 1
        elif entry.startswith(" "):
            lines.append(DiffLine(kind="context", text=entry[1:], old_line=old_ln, new_line=new_ln))
            if old_ln is not None:
                old_ln += 1
            if new_ln is not None:
                new_ln += 1

    return DiffResult(
        from_label=from_label,
        to_label=to_label,
        added_lines=added,
        removed_lines=removed,
        lines=lines,
    )


async def get_revision_diff(
    db: AsyncSession,
    agent: str,
    channel: str,
    revision_id: uuid.UUID,
    *,
    compare_to: str = "previous",
) -> DiffResult:
    check_pair(agent, channel)
    if compare_to not in ("previous", "current"):
        raise ServiceRuleError("compare_to must be 'previous' or 'current'")

    target = await get_revision(db, agent, channel, revision_id)
    if target is None:
        raise ServiceRuleNotFound(f"Revision {revision_id} not found for {agent}/{channel}")

    if compare_to == "current":
        current_row = await get_rule(db, agent, channel)
        if current_row is None:
            raise ServiceRuleNotFound(f"Active rule not found for {agent}/{channel}")
        return build_diff(
            target.content,
            current_row.content,
            from_label=f"v{target.version}",
            to_label=f"v{current_row.current_version} (atual)",
        )

    # compare_to == "previous"
    prev_text = ""
    prev_label = "(inicial)"
    if target.previous_version:
        prev_rev = (
            await db.execute(
                select(AgentRuleRevision).where(
                    AgentRuleRevision.agent_slug == agent,
                    AgentRuleRevision.channel == channel,
                    AgentRuleRevision.version == target.previous_version,
                )
            )
        ).scalars().first()
        if prev_rev is not None:
            prev_text = prev_rev.content
            prev_label = f"v{prev_rev.version}"
    return build_diff(prev_text, target.content, from_label=prev_label, to_label=f"v{target.version}")


def _read_current_file(agent: str, channel: str) -> str | None:
    try:
        path = rule_file(agent, channel).container_path
        if path.stat().st_size > _max_file_bytes(channel):
            return None
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def restore_file(agent: str, channel: str, previous_content: str | None) -> None:
    """Best-effort undo of a write whose commit failed: the file must not run ahead of ForgeHub."""
    path = rule_file(agent, channel).container_path
    try:
        if previous_content is None:
            path.unlink(missing_ok=True)
        else:
            write_file(agent, channel, previous_content)
    except (OSError, ServiceRuleFileError):
        pass


async def history(db: AsyncSession, agent: str, channel: str, limit: int = 50) -> list[AuditEvent]:
    check_pair(agent, channel)
    query = (
        select(AuditEvent)
        .where(AuditEvent.entity_type == AUDIT_ENTITY, AuditEvent.entity_id == entity_id(agent, channel))
        .order_by(AuditEvent.created_at.desc())
        .limit(limit)
    )
    return list((await db.execute(query)).scalars())
