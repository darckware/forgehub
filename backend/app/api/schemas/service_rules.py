"""Agent customer-service rules & SemVer version control (Pessoal -> Regras de atendimento)."""
from datetime import datetime
from typing import Literal
import uuid

from pydantic import BaseModel, Field

FileState = Literal["in_sync", "missing", "differs", "unknown"]
BumpType = Literal["patch", "minor", "major"]
RevisionBumpType = Literal["baseline", "major", "minor", "patch", "rollback"]
DiffLineKind = Literal["hunk", "context", "added", "removed"]


class ServiceRuleOut(BaseModel):
    agent: str
    channel: str
    file_name: str
    file_path: str
    content: str
    content_hash: str | None
    current_version: str | None = None
    last_change_summary: str | None = None
    revisions_count: int = 0
    chars: int
    max_chars: int
    updated_at: datetime | None
    updated_by: str | None
    file_state: FileState


class ServiceRuleUpdate(BaseModel):
    content: str = Field(max_length=40000)
    expected_hash: str | None = Field(default=None, max_length=64)
    bump_type: BumpType = "patch"
    change_summary: str | None = Field(default=None, max_length=500)


class ServiceRuleRollback(BaseModel):
    target_revision_id: uuid.UUID
    expected_hash: str | None = Field(default=None, max_length=64)
    change_summary: str | None = Field(default=None, max_length=500)


class ServiceRuleImport(BaseModel):
    change_summary: str | None = Field(default=None, max_length=500)


class ServiceRuleRevisionOut(BaseModel):
    id: uuid.UUID
    agent: str
    channel: str
    version: str
    bump_type: RevisionBumpType
    content_hash: str
    previous_version: str | None
    previous_hash: str | None
    change_summary: str | None
    rolled_back_from_version: str | None
    actor: str
    chars: int
    created_at: datetime


class ServiceRuleDiffLineOut(BaseModel):
    kind: DiffLineKind
    text: str
    old_line: int | None
    new_line: int | None


class ServiceRuleDiffOut(BaseModel):
    from_label: str
    to_label: str
    added_lines: int
    removed_lines: int
    lines: list[ServiceRuleDiffLineOut]


class ServiceRuleHistoryOut(BaseModel):
    at: datetime
    actor: str
    content_hash: str
    previous_hash: str | None
    chars: int
    version: str | None = None
    previous_version: str | None = None
    bump_type: str | None = None
    change_summary: str | None = None
    rolled_back_from_version: str | None = None
