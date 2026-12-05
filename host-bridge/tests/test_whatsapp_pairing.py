"""Unit tests for host-bridge Hermes WhatsApp pairing and status management."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from whatsapp_pairing import WhatsAppPairingError, WhatsAppPairingManager


def _seed_profile(root: Path, agent: str, *, phone: str, name: str, log_text: str) -> None:
    wa = root / agent / "whatsapp"
    session = wa / "session"
    session.mkdir(parents=True, exist_ok=True)
    (session / "creds.json").write_text(
        json.dumps({"me": {"id": f"{phone}:9@s.whatsapp.net", "name": name}}),
        encoding="utf-8",
    )
    (wa / "bridge.log").write_text(log_text, encoding="utf-8")


def test_list_statuses_reports_connected_and_logged_out(tmp_path: Path) -> None:
    _seed_profile(
        tmp_path,
        "maia",
        phone="5521964988986",
        name="Marcelo",
        log_text="2026-12-05 19:00:00 WhatsApp connected!\n",
    )
    _seed_profile(
        tmp_path,
        "lara",
        phone="5521998481032",
        name="Darckware",
        log_text=(
            "2026-12-05 19:27:10 WhatsApp bridge listening on port 3005 (mode: bot)\n"
            "2026-12-05 19:27:14 ❌ Logged out. Delete session and restart to re-authenticate.\n"
        ),
    )

    def probe(port: int):
        if port == 30303:
            return {"status": "connected", "uptime": 120.5}
        return None

    mgr = WhatsAppPairingManager(
        profiles_root=tmp_path,
        probe_health=probe,
        is_gateway_active=lambda: True,
        restart_gateway=lambda: (True, "ok"),
    )

    items = mgr.list_statuses()
    assert [item["agent"] for item in items] == ["maia", "lara"]

    maia, lara = items
    assert maia["connected"] is True
    assert maia["connection_state"] == "connected"
    assert maia["account_phone"] == "5521964988986"
    assert maia["account_name"] == "Marcelo"
    assert maia["last_error"] is None

    assert lara["connected"] is False
    assert lara["connection_state"] == "logged_out"
    assert lara["bridge_reachable"] is False
    assert lara["account_phone"] == "5521998481032"
    assert "Logged out" in (lara["last_error"] or "")


def test_pairing_flow_promotes_session_backs_up_old_and_validates(tmp_path: Path) -> None:
    _seed_profile(
        tmp_path,
        "lara",
        phone="5521000000000",
        name="Old",
        log_text="Logged out.\n",
    )
    fake_bridge = tmp_path / "fake_bridge.py"
    fake_bridge.write_text(
        """
import json, pathlib, sys, time
session_idx = sys.argv.index("--session") + 1
session_dir = pathlib.Path(sys.argv[session_idx])
print(json.dumps({"event": "started", "session": str(session_dir)}), flush=True)
print(json.dumps({"event": "qr", "qr": "FAKE-QR-PAYLOAD-123"}), flush=True)
time.sleep(0.15)
(session_dir / "creds.json").write_text(
    json.dumps({"me": {"id": "5521998481032:12@s.whatsapp.net", "name": "Darckware"}}),
    encoding="utf-8",
)
print(json.dumps({"event": "connected", "user": {"id": "5521998481032:12@s.whatsapp.net", "name": "Darckware"}}), flush=True)
""",
        encoding="utf-8",
    )

    restarted = []
    connected_flag = {"lara": False}

    def restart():
        restarted.append(True)
        connected_flag["lara"] = True
        return True, "ok"

    def probe(port: int):
        if port == 3005 and connected_flag["lara"]:
            return {"status": "connected", "uptime": 3.0}
        return None

    mgr = WhatsAppPairingManager(
        profiles_root=tmp_path,
        node_bin=sys.executable,
        bridge_script=str(fake_bridge),
        probe_health=probe,
        is_gateway_active=lambda: True,
        restart_gateway=restart,
        validate_timeout_seconds=3.0,
    )

    initial = mgr.start_pairing("lara")
    assert initial["pairing"]["state"] in ("starting", "qr_ready", "paired_activating", "connected")

    deadline = time.monotonic() + 5.0
    final = initial
    while time.monotonic() < deadline:
        final = mgr.get_status("lara")
        if final["pairing"]["state"] in ("connected", "failed"):
            break
        time.sleep(0.05)

    assert final["pairing"]["state"] == "connected"
    assert final["connected"] is True
    assert final["account_phone"] == "5521998481032"
    assert final["account_name"] == "Darckware"
    assert final["pairing"]["backup_path"] is not None
    assert Path(final["pairing"]["backup_path"]).is_dir()
    assert restarted == [True]


def test_cancel_pairing_stops_process_and_cleans_dir(tmp_path: Path) -> None:
    _seed_profile(tmp_path, "maia", phone="5521964988986", name="Marcelo", log_text="")
    fake_bridge = tmp_path / "slow_bridge.py"
    fake_bridge.write_text(
        """
import json, time
print(json.dumps({"event": "qr", "qr": "QR-WAIT"}), flush=True)
time.sleep(30)
""",
        encoding="utf-8",
    )
    mgr = WhatsAppPairingManager(
        profiles_root=tmp_path,
        node_bin=sys.executable,
        bridge_script=str(fake_bridge),
        probe_health=lambda _p: None,
        is_gateway_active=lambda: True,
        restart_gateway=lambda: (True, "ok"),
    )
    mgr.start_pairing("maia")
    time.sleep(0.1)
    cancelled = mgr.cancel_pairing("maia")
    assert cancelled["pairing"]["state"] == "cancelled"
    assert cancelled["pairing"]["qr"] is None
    assert not (tmp_path / "maia" / "whatsapp" / "session.pairing").exists()


def test_unknown_agent_raises_404(tmp_path: Path) -> None:
    mgr = WhatsAppPairingManager(profiles_root=tmp_path)
    with pytest.raises(WhatsAppPairingError) as exc:
        mgr.get_status("unknown")
    assert exc.value.status == 404
