"""Remote Support Installer v1.0 endpoints (admin-only).

Serves version metadata, SHA-256 checksums, pure standalone installer and
rollback downloads, and operational documentation from the single-source
`remote-support/` bundle.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas.remote_support import RemoteSupportDocOut, RemoteSupportInfoOut
from app.core.deps import get_current_admin
from app.core.remote_support import (
    RemoteSupportError,
    build_bundle_info,
    read_doc_markdown,
    read_file_bytes,
)
from app.db.base import get_db
from app.db.models.governance import AuditEvent
from app.db.models.user import User

router = APIRouter(prefix="/api/v1/remote-support", tags=["remote-access"])

# Stable namespace UUID for audit events targeting static remote-support assets.
_ASSET_NS = uuid.UUID("72a4a715-0fd2-4c26-99a0-6e3f8102d1c1")


@router.get("/info", response_model=RemoteSupportInfoOut)
async def get_remote_support_info(_admin: User = Depends(get_current_admin)) -> RemoteSupportInfoOut:
    try:
        return RemoteSupportInfoOut(**build_bundle_info())
    except RemoteSupportError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/files/{file_key}")
async def download_remote_support_file(
    file_key: str,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(get_current_admin),
) -> Response:
    try:
        spec, data, digest, valid = read_file_bytes(file_key)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Remote support file not found") from exc
    except RemoteSupportError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if not valid:
        raise HTTPException(status_code=503, detail=f"SHA-256 checksum mismatch for {spec.filename}")

    db.add(
        AuditEvent(
            entity_type="remote_support_file",
            entity_id=uuid.uuid5(_ASSET_NS, spec.key),
            event_type="downloaded",
            actor=admin.username,
            payload={"key": spec.key, "filename": spec.filename, "sha256": digest, "checksum_valid": valid},
        )
    )
    await db.commit()
    return Response(
        content=data,
        media_type=spec.content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{spec.filename}"',
            "X-Content-SHA256": digest,
            "X-Content-Checksum-Valid": "true" if valid else "false",
            "Cache-Control": "no-store",
        },
    )


@router.get("/docs/{doc_key}", response_model=RemoteSupportDocOut)
async def get_remote_support_doc(
    doc_key: str,
    _admin: User = Depends(get_current_admin),
) -> RemoteSupportDocOut:
    try:
        spec, content = read_doc_markdown(doc_key)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Remote support document not found") from exc
    except RemoteSupportError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return RemoteSupportDocOut(key=spec.key, title=spec.title, filename=spec.filename, content=content)
