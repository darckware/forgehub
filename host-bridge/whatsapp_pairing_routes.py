"""Authenticated host routes for Hermes WhatsApp channel status, pairing, and restart."""
from __future__ import annotations

import asyncio
from fastapi import APIRouter, Header, HTTPException

from whatsapp_pairing import WhatsAppPairingError, WhatsAppPairingManager, default_manager


def make_whatsapp_pairing_router(check_token, manager: WhatsAppPairingManager | None = None):
    mgr = manager or default_manager
    router = APIRouter(prefix="/v1/whatsapp")

    async def _run(fn, token, *args):
        check_token(token)
        try:
            return await asyncio.to_thread(fn, *args)
        except WhatsAppPairingError as exc:
            raise HTTPException(exc.status, str(exc)) from exc

    @router.get("/agents")
    async def list_whatsapp_agents(x_bridge_token: str | None = Header(default=None)):
        return await _run(mgr.list_statuses, x_bridge_token)

    @router.get("/agents/{agent}/status")
    async def get_whatsapp_agent_status(agent: str, x_bridge_token: str | None = Header(default=None)):
        return await _run(mgr.get_status, x_bridge_token, agent)

    @router.post("/agents/{agent}/pair/start")
    async def start_whatsapp_pairing(agent: str, x_bridge_token: str | None = Header(default=None)):
        return await _run(mgr.start_pairing, x_bridge_token, agent)

    @router.post("/agents/{agent}/pair/cancel")
    async def cancel_whatsapp_pairing(agent: str, x_bridge_token: str | None = Header(default=None)):
        return await _run(mgr.cancel_pairing, x_bridge_token, agent)

    @router.post("/agents/{agent}/restart")
    async def restart_whatsapp_agent(agent: str, x_bridge_token: str | None = Header(default=None)):
        return await _run(mgr.restart_and_validate, x_bridge_token, agent)

    return router
