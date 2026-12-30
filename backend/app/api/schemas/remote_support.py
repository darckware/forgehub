from __future__ import annotations

from pydantic import BaseModel


class RemoteSupportFileOut(BaseModel):
    key: str
    filename: str
    relative_path: str
    platform: str
    kind: str
    title: str
    description: str
    size_bytes: int
    sha256: str
    checksum_valid: bool


class RemoteSupportDocSummaryOut(BaseModel):
    key: str
    title: str
    filename: str


class RemoteSupportInfoOut(BaseModel):
    version: str
    checksums_valid: bool
    files: list[RemoteSupportFileOut]
    docs: list[RemoteSupportDocSummaryOut]
    changelog: str


class RemoteSupportDocOut(BaseModel):
    key: str
    title: str
    filename: str
    content: str
