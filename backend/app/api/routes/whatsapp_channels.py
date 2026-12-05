"""Pessoal -> Atendimento: Hermes WhatsApp status, validation, QR pairing, and restart.

Proxies authenticated owner requests (Marcelo only) to the host-bridge because
`hermes-gateway.service` and the Baileys WhatsApp bridges run on the host.
"""
from __future__ import annotations

from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, status

from app.api.routes.personal import OWNER, personal_actor
from app.api.schemas.whatsapp_channels import WhatsAppAgentStatusOut
from app.core.config import settings

router = APIRouter(prefix="/api/v1/personal/whatsapp-channels", tags=["personal"])

ALLOWED_AGENTS = frozenset({"maia", "lara"})


def _owner(actor: str = Depends(personal_actor)) -> str:
    if actor != OWNER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="WhatsApp channels are managed by Marcelo",
        )
    return actor


def _validate_agent(agent: str) -> str:
    slug = (agent or "").strip().lower()
    if slug not in ALLOWED_AGENTS:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown WhatsApp agent: {agent}",
        )
    return slug


async def _call_bridge(method: str, path: str, *, timeout: float = 20.0) -> Any:
    url = f"{settings.CHAT_BRIDGE_URL}{path}"
    headers = {"X-Bridge-Token": settings.CHAT_BRIDGE_TOKEN}
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.request(method, url, headers=headers)
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Host-bridge unavailable: {exc}",
        ) from exc

    if resp.status_code == status.HTTP_404_NOT_FOUND:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=resp.text[:300])
    if resp.status_code != status.HTTP_200_OK:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Host-bridge error ({resp.status_code}): {resp.text[:400]}",
        )
    return resp.json()


@router.get("", response_model=list[WhatsAppAgentStatusOut])
async def list_whatsapp_channels(
    _actor: str = Depends(_owner),
) -> list[WhatsAppAgentStatusOut]:
    data = await _call_bridge("GET", "/v1/whatsapp/agents", timeout=15.0)
    return [WhatsAppAgentStatusOut.model_validate(item) for item in data]


@router.get("/{agent}", response_model=WhatsAppAgentStatusOut)
async def get_whatsapp_channel_status(
    agent: str,
    _actor: str = Depends(_owner),
) -> WhatsAppAgentStatusOut:
    slug = _validate_agent(agent)
    data = await _call_bridge("GET", f"/v1/whatsapp/agents/{slug}/status", timeout=15.0)
    return WhatsAppAgentStatusOut.model_validate(data)


@router.post("/{agent}/pair/start", response_model=WhatsAppAgentStatusOut)
async def start_whatsapp_channel_pairing(
    agent: str,
    _actor: str = Depends(_owner),
) -> WhatsAppAgentStatusOut:
    slug = _validate_agent(agent)
    data = await _call_bridge("POST", f"/v1/whatsapp/agents/{slug}/pair/start", timeout=20.0)
    return WhatsAppAgentStatusOut.model_validate(data)


@router.post("/{agent}/pair/cancel", response_model=WhatsAppAgentStatusOut)
async def cancel_whatsapp_channel_pairing(
    agent: str,
    _actor: str = Depends(_owner),
) -> WhatsAppAgentStatusOut:
    slug = _validate_agent(agent)
    data = await _call_bridge("POST", f"/v1/whatsapp/agents/{slug}/pair/cancel", timeout=15.0)
    return WhatsAppAgentStatusOut.model_validate(data)


@router.post("/{agent}/restart", response_model=WhatsAppAgentStatusOut)
async def restart_whatsapp_channel(
    agent: str,
    _actor: str = Depends(_owner),
) -> WhatsAppAgentStatusOut:
    slug = _validate_agent(agent)
    data = await _call_bridge("POST", f"/v1/whatsapp/agents/{slug}/restart", timeout=60.0)
    return WhatsAppAgentStatusOut.model_validate(data)
