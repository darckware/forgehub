"""Hermes WhatsApp channel status, validation, QR pairing, and gateway restart.

Manages the two external-facing Hermes WhatsApp agents (Maia and Lara):
- Reads live health from each agent's local Baileys bridge (/health)
- Parses session metadata (creds.json) and recent bridge.log diagnostics
- Runs `bridge.js --pair-only --pair-json` in an isolated `session.pairing`
  folder, streams QR and connection events in memory, backs up the old session,
  promotes the new session, restarts `hermes-gateway.service`, and verifies
  the live bridge reconnects.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_NODE_BIN = "/root/.hermes/tools/node-26.7.0-linux-x64/bin/node"
DEFAULT_BRIDGE_SCRIPT = "/usr/local/lib/hermes-agent/scripts/whatsapp-bridge/bridge.js"
DEFAULT_PROFILES_ROOT = Path("/root/.hermes/profiles")
GATEWAY_UNIT = "hermes-gateway.service"
PAIRING_TIMEOUT_SECONDS = 180
VALIDATE_AFTER_RESTART_SECONDS = 25.0


class WhatsAppPairingError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class AgentWhatsAppSpec:
    slug: str
    label: str
    bridge_port: int
    whatsapp_dir: Path

    @property
    def session_dir(self) -> Path:
        return self.whatsapp_dir / "session"

    @property
    def pairing_dir(self) -> Path:
        return self.whatsapp_dir / "session.pairing"

    @property
    def bridge_log(self) -> Path:
        return self.whatsapp_dir / "bridge.log"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _user_systemd_env() -> dict[str, str]:
    env = dict(os.environ)
    uid = os.getuid()
    env.setdefault("XDG_RUNTIME_DIR", f"/run/user/{uid}")
    env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path=/run/user/{uid}/bus")
    return env


def _parse_phone_from_jid(jid: str | None) -> str | None:
    if not jid or not isinstance(jid, str):
        return None
    head = jid.split("@", 1)[0]
    phone = head.split(":", 1)[0].strip()
    return phone or None


def _read_session_account(session_dir: Path) -> tuple[bool, str | None, str | None]:
    creds_path = session_dir / "creds.json"
    if not creds_path.is_file():
        return False, None, None
    try:
        data = json.loads(creds_path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError):
        return True, None, None
    me = data.get("me") if isinstance(data, dict) else None
    if not isinstance(me, dict):
        return True, None, None
    phone = _parse_phone_from_jid(me.get("id"))
    name = me.get("name") or me.get("verifiedName")
    return True, phone, str(name).strip() if name else None


def _tail_log_lines(log_path: Path, max_lines: int = 30, max_bytes: int = 16384) -> list[str]:
    if not log_path.is_file():
        return []
    try:
        size = log_path.stat().st_size
        with log_path.open("rb") as fh:
            if size > max_bytes:
                fh.seek(size - max_bytes)
            chunk = fh.read().decode("utf-8", errors="replace")
    except OSError:
        return []
    lines = [line.strip() for line in chunk.splitlines() if line.strip()]
    return lines[-max_lines:]


def _analyze_bridge_log(lines: list[str]) -> tuple[str | None, str | None, bool]:
    """Return (last_line, last_error, is_logged_out)."""
    if not lines:
        return None, None, False
    last_line = lines[-1]
    # Look at lines since the most recent bridge start or connection open
    recent: list[str] = []
    for line in reversed(lines):
        recent.append(line)
        if "WhatsApp bridge listening on port" in line or "WhatsApp connected!" in line:
            break
    recent.reverse()

    is_logged_out = any("Logged out" in line for line in recent)
    last_error: str | None = None
    for line in reversed(recent):
        if "Logged out" in line or "Connection closed" in line or "Error" in line or "❌" in line:
            last_error = line
            break
    return last_line, last_error, is_logged_out


def _probe_bridge_health(port: int, timeout: float = 2.0) -> dict[str, Any] | None:
    url = f"http://127.0.0.1:{port}/health"
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return None
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
            return payload if isinstance(payload, dict) else None
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        return None


def _is_gateway_active() -> bool:
    try:
        res = subprocess.run(
            ["systemctl", "--user", "is-active", GATEWAY_UNIT],
            capture_output=True,
            text=True,
            timeout=5,
            env=_user_systemd_env(),
        )
        return res.returncode == 0 and res.stdout.strip() == "active"
    except (OSError, subprocess.SubprocessError):
        return False


def _restart_gateway_service() -> tuple[bool, str]:
    try:
        res = subprocess.run(
            ["systemctl", "--user", "restart", GATEWAY_UNIT],
            capture_output=True,
            text=True,
            timeout=30,
            env=_user_systemd_env(),
        )
        if res.returncode != 0:
            err = (res.stderr or res.stdout or f"systemctl exit {res.returncode}").strip()
            return False, err[:400]
        return True, "ok"
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)[:400]


@dataclass
class _PairingJob:
    state: str = "idle"
    qr: str | None = None
    qr_updated_at: str | None = None
    started_at: str | None = None
    finished_at: str | None = None
    paired_user_id: str | None = None
    paired_user_name: str | None = None
    message: str | None = None
    backup_path: str | None = None
    proc: subprocess.Popen[str] | None = None
    cancelled: bool = False
    awaiting_connection: bool = False

    def confirm_connection(self, label: str) -> None:
        self.awaiting_connection = False
        self.state = "connected"
        self.finished_at = _now_iso()
        self.message = f"{label} conectada e validada no WhatsApp."

    def to_dict(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "qr": self.qr,
            "qr_updated_at": self.qr_updated_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "paired_user_id": self.paired_user_id,
            "paired_user_name": self.paired_user_name,
            "message": self.message,
            "backup_path": self.backup_path,
        }


class WhatsAppPairingManager:
    def __init__(
        self,
        profiles_root: Path = DEFAULT_PROFILES_ROOT,
        node_bin: str = DEFAULT_NODE_BIN,
        bridge_script: str = DEFAULT_BRIDGE_SCRIPT,
        probe_health=_probe_bridge_health,
        is_gateway_active=_is_gateway_active,
        restart_gateway=_restart_gateway_service,
        validate_timeout_seconds: float = VALIDATE_AFTER_RESTART_SECONDS,
    ) -> None:
        self.profiles_root = Path(profiles_root)
        self.node_bin = node_bin
        self.bridge_script = bridge_script
        self._probe_health = probe_health
        self._is_gateway_active = is_gateway_active
        self._restart_gateway = restart_gateway
        self._validate_timeout = validate_timeout_seconds
        self._lock = threading.Lock()
        self._specs: dict[str, AgentWhatsAppSpec] = {
            "maia": AgentWhatsAppSpec(
                slug="maia",
                label="Maia",
                bridge_port=30303,
                whatsapp_dir=self.profiles_root / "maia" / "whatsapp",
            ),
            "lara": AgentWhatsAppSpec(
                slug="lara",
                label="Lara",
                bridge_port=3005,
                whatsapp_dir=self.profiles_root / "lara" / "whatsapp",
            ),
        }
        self._jobs: dict[str, _PairingJob] = {slug: _PairingJob() for slug in self._specs}

    def _spec(self, agent: str) -> AgentWhatsAppSpec:
        slug = (agent or "").strip().lower()
        spec = self._specs.get(slug)
        if spec is None:
            raise WhatsAppPairingError(f"Agente WhatsApp desconhecido: {agent!r}", status=404)
        return spec

    def list_statuses(self) -> list[dict[str, Any]]:
        gateway_active = self._is_gateway_active()
        return [self.get_status(slug, gateway_active=gateway_active) for slug in ("maia", "lara")]

    def get_status(self, agent: str, *, gateway_active: bool | None = None) -> dict[str, Any]:
        spec = self._spec(agent)
        with self._lock:
            job = self._jobs[spec.slug]
            pending_confirmation = job.awaiting_connection
        if gateway_active is None:
            gateway_active = self._is_gateway_active()
        health = self._probe_health(spec.bridge_port)
        session_present, phone, name = _read_session_account(spec.session_dir)
        log_lines = _tail_log_lines(spec.bridge_log)
        last_log_line, last_error, is_logged_out = _analyze_bridge_log(log_lines)

        bridge_reachable = health is not None
        raw_status = str(health.get("status") or "").lower() if health else ""
        uptime_seconds = (
            float(health["uptime"])
            if health and isinstance(health.get("uptime"), (int, float))
            else None
        )

        if bridge_reachable and raw_status == "connected":
            connection_state = "connected"
            connected = True
            last_error = None
        elif bridge_reachable and raw_status == "connecting":
            connection_state = "connecting"
            connected = False
        elif is_logged_out:
            connection_state = "logged_out"
            connected = False
        elif bridge_reachable:
            connection_state = "disconnected"
            connected = False
        else:
            connection_state = "bridge_down"
            connected = False

        with self._lock:
            current_job = self._jobs[spec.slug]
            if (
                pending_confirmation and current_job is job and job.awaiting_connection
                and job.state == "failed" and connected
                and health.get("session") == str(spec.session_dir)
                and phone is not None and job.paired_user_id == phone
            ):
                job.confirm_connection(spec.label)
            pairing_snapshot = current_job.to_dict()

        return {
            "agent": spec.slug,
            "label": spec.label,
            "bridge_port": spec.bridge_port,
            "gateway_active": gateway_active,
            "bridge_reachable": bridge_reachable,
            "connection_state": connection_state,
            "connected": connected,
            "uptime_seconds": uptime_seconds,
            "session_present": session_present,
            "account_phone": phone,
            "account_name": name,
            "last_log_line": last_log_line,
            "last_error": last_error,
            "pairing": pairing_snapshot,
            "checked_at": _now_iso(),
        }

    def _terminate_proc(self, proc: subprocess.Popen[str] | None) -> None:
        if proc is None or proc.poll() is not None:
            return
        try:
            proc.terminate()
            proc.wait(timeout=3)
        except (OSError, subprocess.SubprocessError):
            try:
                proc.kill()
            except OSError:
                pass

    def _resolve_node_bin(self) -> str:
        if os.path.isfile(self.node_bin):
            return self.node_bin
        found = shutil.which("node")
        if found:
            return found
        raise WhatsAppPairingError("Binário Node.js do Hermes não encontrado no servidor.", status=500)

    def start_pairing(self, agent: str) -> dict[str, Any]:
        spec = self._spec(agent)
        node_bin = self._resolve_node_bin()
        script_path = Path(self.bridge_script)
        if not script_path.is_file():
            raise WhatsAppPairingError("Script whatsapp-bridge/bridge.js não encontrado no servidor.", status=500)

        with self._lock:
            prev = self._jobs[spec.slug]
            prev.cancelled = True
            self._terminate_proc(prev.proc)

            spec.whatsapp_dir.mkdir(parents=True, exist_ok=True)
            if spec.pairing_dir.exists():
                shutil.rmtree(spec.pairing_dir, ignore_errors=True)
            spec.pairing_dir.mkdir(parents=True, exist_ok=True)

            proc = subprocess.Popen(
                [
                    node_bin,
                    str(script_path),
                    "--pair-only",
                    "--pair-json",
                    "--session",
                    str(spec.pairing_dir),
                ],
                cwd=str(script_path.parent),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )
            job = _PairingJob(
                state="starting",
                started_at=_now_iso(),
                message="Iniciando pareamento e aguardando QR Code...",
                proc=proc,
            )
            self._jobs[spec.slug] = job

        thread = threading.Thread(
            target=self._run_pairing_loop,
            args=(spec, job),
            name=f"wa-pair-{spec.slug}",
            daemon=True,
        )
        thread.start()
        return self.get_status(spec.slug)

    def cancel_pairing(self, agent: str) -> dict[str, Any]:
        spec = self._spec(agent)
        with self._lock:
            job = self._jobs[spec.slug]
            job.cancelled = True
            self._terminate_proc(job.proc)
            job.proc = None
            job.qr = None
            job.state = "cancelled"
            job.finished_at = _now_iso()
            job.message = "Pareamento cancelado."
        if spec.pairing_dir.exists():
            shutil.rmtree(spec.pairing_dir, ignore_errors=True)
        return self.get_status(spec.slug)

    def restart_and_validate(self, agent: str) -> dict[str, Any]:
        spec = self._spec(agent)
        ok, err = self._restart_gateway()
        if not ok:
            raise WhatsAppPairingError(f"Falha ao reiniciar hermes-gateway.service: {err}", status=502)
        self._wait_for_connected(spec.bridge_port, timeout_seconds=self._validate_timeout)
        return self.get_status(spec.slug)

    def _wait_for_connected(self, port: int, timeout_seconds: float) -> bool:
        deadline = time.monotonic() + max(timeout_seconds, 0.0)
        while True:
            health = self._probe_health(port)
            if health and str(health.get("status") or "").lower() == "connected":
                return True
            if time.monotonic() >= deadline:
                return False
            time.sleep(min(1.5, max(0.1, deadline - time.monotonic())))

    def _promote_session(self, spec: AgentWhatsAppSpec) -> str | None:
        creds = spec.pairing_dir / "creds.json"
        if not creds.is_file():
            raise WhatsAppPairingError("Credenciais de pareamento não foram gravadas em session.pairing.", status=500)
        backup_path: str | None = None
        if spec.session_dir.exists():
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
            backup = spec.whatsapp_dir / f"session.bak-{stamp}"
            counter = 1
            while backup.exists():
                backup = spec.whatsapp_dir / f"session.bak-{stamp}-{counter}"
                counter += 1
            spec.session_dir.rename(backup)
            backup_path = str(backup)
        spec.pairing_dir.rename(spec.session_dir)
        return backup_path

    def _run_pairing_loop(self, spec: AgentWhatsAppSpec, job: _PairingJob) -> None:
        proc = job.proc
        if proc is None or proc.stdout is None:
            return
        deadline = time.monotonic() + PAIRING_TIMEOUT_SECONDS
        paired = False

        def _timeout_watcher() -> None:
            while proc.poll() is None and not job.cancelled and not paired:
                if time.monotonic() >= deadline:
                    with self._lock:
                        if not job.cancelled and not paired:
                            job.state = "failed"
                            job.qr = None
                            job.finished_at = _now_iso()
                            job.message = "Tempo esgotado aguardando leitura do QR Code. Tente novamente."
                    self._terminate_proc(proc)
                    return
                time.sleep(1.0)

        watcher = threading.Thread(target=_timeout_watcher, daemon=True)
        watcher.start()

        try:
            for raw_line in proc.stdout:
                if job.cancelled:
                    return
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(event, dict):
                    continue
                kind = event.get("event")
                if kind == "qr" and isinstance(event.get("qr"), str):
                    with self._lock:
                        if not job.cancelled and not paired:
                            job.state = "qr_ready"
                            job.qr = event["qr"]
                            job.qr_updated_at = _now_iso()
                            job.message = "Escaneie o QR Code no WhatsApp do celular (Aparelhos conectados)."
                elif kind == "connected":
                    paired = True
                    user = event.get("user") if isinstance(event.get("user"), dict) else {}
                    with self._lock:
                        job.state = "paired_activating"
                        job.qr = None
                        job.paired_user_id = _parse_phone_from_jid(user.get("id"))
                        job.paired_user_name = user.get("name")
                        job.message = "QR escaneado! Salvando sessão, reiniciando Hermes e validando conexão..."
                    break
                elif kind == "error":
                    err_msg = str(event.get("error") or "Erro durante o pareamento")
                    with self._lock:
                        if not job.cancelled and not paired:
                            job.state = "failed"
                            job.qr = None
                            job.finished_at = _now_iso()
                            job.message = f"Erro no pareamento: {err_msg}"
        finally:
            try:
                proc.wait(timeout=8)
            except subprocess.SubprocessError:
                self._terminate_proc(proc)
            with self._lock:
                job.proc = None

        if job.cancelled:
            return

        if not paired:
            with self._lock:
                if job.state not in ("failed", "cancelled"):
                    job.state = "failed"
                    job.qr = None
                    job.finished_at = _now_iso()
                    job.message = "O processo de pareamento encerrou antes de confirmar a conexão."
            shutil.rmtree(spec.pairing_dir, ignore_errors=True)
            return

        try:
            backup_path = self._promote_session(spec)
        except Exception as exc:
            with self._lock:
                job.state = "failed"
                job.finished_at = _now_iso()
                job.message = f"Pareamento concluído, mas falhou ao ativar a sessão: {exc}"
            return

        ok, err = self._restart_gateway()
        if not ok:
            with self._lock:
                job.backup_path = backup_path
                job.state = "failed"
                job.finished_at = _now_iso()
                job.message = f"Nova sessão salva, mas falhou ao reiniciar hermes-gateway.service: {err}"
            return

        connected = self._wait_for_connected(spec.bridge_port, timeout_seconds=self._validate_timeout)
        with self._lock:
            job.backup_path = backup_path
            if connected:
                job.confirm_connection(spec.label)
            else:
                job.state = "failed"
                job.finished_at = _now_iso()
                job.awaiting_connection = True
                job.message = (
                    f"Nova sessão de {spec.label} salva e gateway reiniciado, mas a conexão ainda não confirmou. "
                    "Clique em Validar conexão em alguns segundos."
                )


default_manager = WhatsAppPairingManager()
