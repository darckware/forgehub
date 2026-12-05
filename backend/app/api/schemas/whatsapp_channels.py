"""Pydantic schemas for Hermes WhatsApp agent channel status & QR pairing."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

WhatsAppAgentSlug = Literal["maia", "lara"]
WhatsAppConnectionState = Literal[
    "connected",
    "connecting",
    "disconnected",
    "logged_out",
    "bridge_down",
]
WhatsAppPairingState = Literal[
    "idle",
    "starting",
    "qr_ready",
    "paired_activating",
    "connected",
    "failed",
    "cancelled",
]


class WhatsAppPairingStatusOut(BaseModel):
    state: WhatsAppPairingState = "idle"
    qr: str | None = None
    qr_updated_at: str | None = None
    started_at: str | None = None
    finished_at: str | None = None
    paired_user_id: str | None = None
    paired_user_name: str | None = None
    message: str | None = None
    backup_path: str | None = None


class WhatsAppAgentStatusOut(BaseModel):
    agent: WhatsAppAgentSlug
    label: str
    bridge_port: int
    gateway_active: bool
    bridge_reachable: bool
    connection_state: WhatsAppConnectionState
    connected: bool
    uptime_seconds: float | None = None
    session_present: bool
    account_phone: str | None = None
    account_name: str | None = None
    last_log_line: str | None = None
    last_error: str | None = None
    pairing: WhatsAppPairingStatusOut
    checked_at: str
