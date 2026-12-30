"""Offline unit & FastAPI route tests for Remote Support Installer v1.0 and
all hardened Remote Access scripts (runs without a live database)."""
from __future__ import annotations

import hashlib
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient

from app.api.routes import host_script as host_script_routes
from app.api.routes import remote_support as remote_support_routes
from app.core.deps import get_current_admin
from app.core.host_enrollment import enrollment_script, generate_password
from app.core.host_preparation import preparation_script
from app.core.host_scripts import render_script, resolve_values, validate_parameters
from app.core.remote_support import build_bundle_info, load_installer_script, read_file_bytes
from app.core.system_scripts import SYSTEM_SCRIPTS
from app.db.base import get_db

PUBKEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIMQ97vnwnBBhgd4AiT2WLx7Z5qEVdq6sB3KPgSX3fd7C forgehub@test"


class _FakeDb:
    def __init__(self, scripts_by_id: dict | None = None):
        self.scripts = scripts_by_id or {}
        self.added: list = []
        self.committed = False

    async def get(self, _model, obj_id):
        return self.scripts.get(obj_id)

    def add(self, obj):
        self.added.append(obj)

    async def commit(self):
        self.committed = True


def _fake_admin():
    return SimpleNamespace(id=uuid.uuid4(), username="marcelo", is_admin=True)


def _deny_non_admin():
    raise HTTPException(status_code=403, detail="Admin access required")


def test_remote_support_bundle_checksums_and_invariants():
    info = build_bundle_info()
    assert info["version"] == "1.0.0"
    assert info["checksums_valid"] is True
    assert {f["key"] for f in info["files"]} == {
        "install-windows",
        "install-linux",
        "rollback-windows",
        "rollback-linux",
    }
    for f in info["files"]:
        assert f["checksum_valid"] is True
        _, raw, digest, valid = read_file_bytes(f["key"])
        assert valid is True
        assert digest == hashlib.sha256(raw).hexdigest() == f["sha256"]
    assert {d["key"] for d in info["docs"]} == {"installation", "security", "troubleshooting", "rollback"}
    assert "1.0.0" in info["changelog"]


def test_windows_and_linux_installers_meet_mission_spec():
    win = load_installer_script("windows")
    assert win.isascii()
    assert "\r" not in win
    assert "\nparam(" not in win and not win.lstrip().startswith("param(")
    for token in (
        "WindowsBuiltInRole]::Administrator",
        "pkgs.tailscale.com/stable/tailscale-setup-latest-",
        "Get-AuthenticodeSignature",
        "Tailscale Inc",
        "--unattended=true",
        "401 Unauthorized",
        "tailscale-ipn",
        "Test-SessionDependsOnTailscale",
        "OpenSSH.Server~~~~0.0.1.0",
        "OpenSSH.Client~~~~0.0.1.0",
        "S-1-5-32-544",
        r"HKLM:\SOFTWARE\OpenSSH",
        "DefaultShell",
        r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
        "Darckware-SSH-Tailscale",
        "100.64.0.0/10",
        "OpenSSH-Server-In-TCP",
        "Read-Host -Prompt",
        "-AsSecureString",
        "ja existia (senha preservada)",
        "RESULTADO: INSTALACAO CONCLUIDA",
    ):
        assert token in win, f"Missing in install-windows.ps1: {token}"

    lin = load_installer_script("linux")
    assert lin.startswith("#!/usr/bin/env bash\n")
    for token in (
        'exec bash "$0" "$@"',
        "https://tailscale.com/install.sh",
        "tailscaled",
        "openssh-server",
        "openssh-client",
        "openssh-clients",
        'ADMIN_GROUP="sudo"',
        'ADMIN_GROUP="wheel"',
        "chpasswd",
        "tailscale0",
        "100.64.0.0/10",
        "ufw allow in on tailscale0",
        "firewall-cmd",
        "darckware_remote_support",
        "iptables",
        "read -r -s",
        "sudo/root",
        "Bash",
        "RESULTADO: INSTALACAO CONCLUIDA",
    ):
        assert token in lin, f"Missing in install-linux.sh: {token}"
    assert "NOPASSWD:" not in lin
    assert "/etc/sudoers.d/" not in lin


def test_render_script_preserves_linux_shebang_and_quotes_safely():
    lin = load_installer_script("linux")
    rendered = render_script(
        "linux",
        lin,
        {"TAILSCALE_AUTHKEY": "tskey-auth-abc12345", "DARCKWARE_PASSWORD": "Str0ng!Pass'2026"},
    )
    lines = rendered.splitlines()
    assert lines[0] == "#!/usr/bin/env bash"
    assert lines[1] == "TAILSCALE_AUTHKEY=tskey-auth-abc12345"
    assert lines[2].startswith("DARCKWARE_PASSWORD=")

    win = load_installer_script("windows")
    win_rendered = render_script(
        "windows",
        win,
        {"TAILSCALE_AUTHKEY": "tskey-auth-abc12345", "DARCKWARE_PASSWORD": "Str0ng!Pass'2026\u2019;calc"},
    )
    assert win_rendered.startswith(
        "$TAILSCALE_AUTHKEY = 'tskey-auth-abc12345'\n$DARCKWARE_PASSWORD = 'Str0ng!Pass''2026\u2019\u2019;calc'\n"
    )


@pytest.mark.parametrize("spec", SYSTEM_SCRIPTS, ids=lambda s: s["system_key"])
def test_every_system_script_renders_without_control_chars(spec):
    params = validate_parameters(spec["parameters"])
    samples = {"ALVO_HOST": "srv.example.test", "ALVO_PORTA": "22"}
    values = {p["name"]: samples.get(p["name"], "x'; evil") for p in params if p["required"] and not p["default"]}
    resolved, _ = resolve_values(params, values)
    text = render_script(spec["platform"], spec["content"], resolved)
    assert not [c for c in text if ord(c) < 32 and c not in "\n\t"]


def test_all_hardened_scripts_and_helpers():
    by_key = {s["system_key"]: s for s in SYSTEM_SCRIPTS}

    # New Remote Support first-access scripts
    for platform in ("windows", "linux"):
        spec = by_key[f"remote_support_installer:{platform}"]
        params = validate_parameters(spec["parameters"])
        assert [p["name"] for p in params] == ["TAILSCALE_AUTHKEY", "DARCKWARE_PASSWORD"]
        assert all(p["secret"] and not p["required"] for p in params)

    # Admin check on all mutating Windows scripts
    for key in (
        "user_password:windows",
        "tailscale_install:windows",
        "tailscale_unattended:windows",
        "rustdesk_firewall:windows",
        "rustdesk_password:windows",
        "remote_access_install:windows",
    ):
        assert "WindowsBuiltInRole]::Administrator" in by_key[key]["content"], f"{key} missing admin check"

    assert "Get-AuthenticodeSignature" in by_key["tailscale_install:windows"]["content"]
    assert "401 Unauthorized" in by_key["tailscale_install:windows"]["content"]
    assert "Get-FileHash -LiteralPath $setup -Algorithm SHA256" in by_key["rustdesk_install:windows"]["content"]
    assert "PURSLANE" in by_key["rustdesk_install:windows"]["content"]
    assert "Set-RustDeskRouterRoute" in by_key["remote_access_install:windows"]["content"]
    for spec in SYSTEM_SCRIPTS:
        assert "github.com/darckware/darckware-remote" not in spec["content"], f"{spec['system_key']} still fetches darckware-remote"
        assert "darckware-remote" not in (spec.get("description") or ""), f"{spec['system_key']} description still mentions darckware-remote"
    assert "Darckware-SSH-Tailscale" in by_key["ssh_diagnostic:windows"]["content"]
    assert "nft list tables" in by_key["ssh_diagnostic:linux"]["content"]
    assert "iptables -S INPUT" in by_key["ssh_diagnostic:linux"]["content"]

    ew, _ = enrollment_script(
        "windows",
        name="pc-01",
        tag="tag:cliente-users",
        auth_key="tskey-auth-12345678",
        password=generate_password(),
        public_key=PUBKEY,
    )
    for token in (
        "WindowsBuiltInRole]::Administrator",
        "Get-AuthenticodeSignature",
        "401 Unauthorized",
        "OpenSSH.Client~~~~0.0.1.0",
        "InterfaceAlias",
    ):
        assert token in ew

    el, _ = enrollment_script(
        "linux",
        name="srv-01",
        tag="tag:cliente-srv",
        auth_key="tskey-auth-12345678",
        password=generate_password(),
        public_key=PUBKEY,
    )
    for token in ("firewall-cmd", "darckware_remote_support", "iptables", "openssh-client", "yum", "tailscaled"):
        assert token in el

    pw, _ = preparation_script("windows", "darckware", PUBKEY)
    assert "WindowsBuiltInRole]::Administrator" in pw
    assert "OpenSSH.Client~~~~0.0.1.0" in pw

    pl, _ = preparation_script("linux", "darckware", PUBKEY)
    for token in ("firewall-cmd", "darckware_remote_support", "iptables", "yum"):
        assert token in pl


@pytest.mark.asyncio
async def test_remote_support_http_routes_and_rbac():
    fake_db = _FakeDb()

    app = FastAPI()
    app.include_router(remote_support_routes.router)
    app.dependency_overrides[get_current_admin] = _fake_admin
    app.dependency_overrides[get_db] = lambda: fake_db

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        info = await client.get("/api/v1/remote-support/info")
        assert info.status_code == 200
        body = info.json()
        assert body["version"] == "1.0.0"
        assert body["checksums_valid"] is True
        assert len(body["files"]) == 4

        dl = await client.get("/api/v1/remote-support/files/install-windows")
        assert dl.status_code == 200
        assert 'filename="install-windows.ps1"' in dl.headers["content-disposition"]
        assert dl.headers["x-content-sha256"] == hashlib.sha256(dl.content).hexdigest()
        assert dl.headers["x-content-checksum-valid"] == "true"
        assert fake_db.committed and len(fake_db.added) == 1

        doc = await client.get("/api/v1/remote-support/docs/troubleshooting")
        assert doc.status_code == 200
        assert "401 Unauthorized" in doc.json()["content"]

        assert (await client.get("/api/v1/remote-support/files/..%2FVERSION")).status_code == 404
        assert (await client.get("/api/v1/remote-support/docs/nonexistent")).status_code == 404

        # Fail-closed when SHA-256 verification fails
        with patch(
            "app.api.routes.remote_support.read_file_bytes",
            return_value=(SimpleNamespace(key="install-windows", filename="install-windows.ps1", content_type="text/plain"), b"tampered", "0" * 64, False),
        ):
            assert (await client.get("/api/v1/remote-support/files/install-windows")).status_code == 503

    app.dependency_overrides[get_current_admin] = _deny_non_admin
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/api/v1/remote-support/info")).status_code == 403
        assert (await client.get("/api/v1/remote-support/files/install-windows")).status_code == 403
        assert (await client.get("/api/v1/remote-support/docs/security")).status_code == 403


@pytest.mark.asyncio
async def test_render_route_mints_tailscale_key_and_skips_rustdesk_vault_for_tailscale_only():
    by_key = {s["system_key"]: s for s in SYSTEM_SCRIPTS}
    ts_id, ra_id, rs_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

    def _row(sid, spec):
        return SimpleNamespace(
            id=sid,
            system_key=spec["system_key"],
            platform=spec["platform"],
            parameters=validate_parameters(spec["parameters"]),
            content=spec["content"],
            current_version=1,
            archived=False,
        )

    fake_db = _FakeDb(
        {
            ts_id: _row(ts_id, by_key["tailscale_install:windows"]),
            ra_id: _row(ra_id, by_key["remote_access_install:windows"]),
            rs_id: _row(rs_id, by_key["remote_support_installer:linux"]),
        }
    )

    app = FastAPI()
    app.include_router(host_script_routes.router)
    app.dependency_overrides[get_current_admin] = _fake_admin
    app.dependency_overrides[get_db] = lambda: fake_db

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        with patch("app.core.tailscale_api.load_api_key", new=AsyncMock(return_value="tskey-api-test")), \
             patch("app.core.tailscale_api.create_auth_key", new=AsyncMock(return_value="tskey-auth-minted-777")) as mock_mint:
            r1 = await client.post(
                f"/api/v1/host-scripts/{ts_id}:render",
                json={"parameter_values": {"TAILSCALE_TAG": "tag:cliente-users"}},
            )
        assert r1.status_code == 200
        assert "tskey-auth-minted-777" in r1.json()["script"]
        mock_mint.assert_awaited_once_with("tskey-api-test", "tag:cliente-users", "forgehub render tag:cliente-users", preauthorized=False)

        with patch("app.api.routes.host_execution.vault_reveal_name", new=AsyncMock(side_effect=AssertionError("vault should not be called"))):
            r2 = await client.post(
                f"/api/v1/host-scripts/{ra_id}:render",
                json={"parameter_values": {"COMPONENTES": "somente_tailscale", "TAILSCALE_AUTHKEY": "tskey-auth-direct123"}},
            )
        assert r2.status_code == 200
        assert "tskey-auth-direct123" in r2.json()["script"]

        r3 = await client.post(
            f"/api/v1/host-scripts/{rs_id}:render",
            json={"parameter_values": {"TAILSCALE_AUTHKEY": "tskey-auth-hybrid123", "DARCKWARE_PASSWORD": "Str0ng!Pass#2026"}},
        )
        assert r3.status_code == 200
        assert r3.headers.get("cache-control") == "no-store"
        assert r3.json()["script"].splitlines()[0] == "#!/usr/bin/env bash"
        assert "tskey-auth-hybrid123" in r3.json()["script"]

        # Archived script must fail 409 BEFORE minting a Tailscale auth key
        archived_id = uuid.uuid4()
        archived_row = _row(archived_id, by_key["tailscale_install:windows"])
        archived_row.archived = True
        fake_db.scripts[archived_id] = archived_row
        with patch("app.core.tailscale_api.create_auth_key", new=AsyncMock(side_effect=AssertionError("must not mint"))) as _:
            r4 = await client.post(
                f"/api/v1/host-scripts/{archived_id}:render",
                json={"parameter_values": {"TAILSCALE_TAG": "tag:cliente-users"}},
            )
        assert r4.status_code == 409
