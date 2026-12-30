"""Remote Support Installer v1.0 & hardened Remote Access scripts tests."""
from __future__ import annotations

import hashlib
from unittest.mock import AsyncMock, patch

import pytest
import pytest_asyncio
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select

from app.api.routes import host_script as host_script_routes
from app.api.routes import remote_support as remote_support_routes
from app.core.host_enrollment import enrollment_script, generate_password
from app.core.host_preparation import preparation_script
from app.core.host_scripts import render_script, resolve_values, validate_parameters
from app.core.remote_support import build_bundle_info, load_installer_script, read_file_bytes
from app.core.system_scripts import SYSTEM_SCRIPTS, seed_system_scripts
from app.db.base import AsyncSessionLocal
from app.db.models.governance import AuditEvent
from app.db.models.host_script import HostScript

PUBKEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIMQ97vnwnBBhgd4AiT2WLx7Z5qEVdq6sB3KPgSX3fd7C forgehub@test"


def test_remote_support_bundle_checksums_and_invariants():
    info = build_bundle_info()
    assert info["version"] == "1.0.0"
    assert info["checksums_valid"] is True
    keys = {f["key"] for f in info["files"]}
    assert keys == {"install-windows", "install-linux", "rollback-windows", "rollback-linux"}
    for f in info["files"]:
        assert f["checksum_valid"] is True
        assert len(f["sha256"]) == 64
        _, raw, digest, valid = read_file_bytes(f["key"])
        assert valid is True
        assert digest == hashlib.sha256(raw).hexdigest() == f["sha256"]

    doc_keys = {d["key"] for d in info["docs"]}
    assert doc_keys == {"installation", "security", "troubleshooting", "rollback"}
    assert "1.0.0" in info["changelog"]


def test_windows_installer_satisfies_mission_requirements():
    win = load_installer_script("windows")
    assert win.isascii()
    assert "\r" not in win
    assert "\nparam(" not in win and not win.lstrip().startswith("param(")
    for required in (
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
        assert required in win, f"Missing expected directive in install-windows.ps1: {required}"


def test_linux_installer_satisfies_mission_requirements():
    lin = load_installer_script("linux")
    assert lin.startswith("#!/usr/bin/env bash\n")
    for required in (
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
        "Privilegios.............:",
        "sudo/root",
        "Shell padrao............:",
        "Bash",
        "RESULTADO: INSTALACAO CONCLUIDA",
    ):
        assert required in lin, f"Missing expected directive in install-linux.sh: {required}"
    assert "NOPASSWD:" not in lin
    assert "/etc/sudoers.d/" not in lin


def test_render_script_preserves_linux_shebang():
    lin = load_installer_script("linux")
    rendered = render_script("linux", lin, {"TAILSCALE_AUTHKEY": "tskey-auth-abc12345", "DARCKWARE_PASSWORD": "Str0ng!Pass#2026"})
    lines = rendered.splitlines()
    assert lines[0] == "#!/usr/bin/env bash"
    assert lines[1] == "TAILSCALE_AUTHKEY=tskey-auth-abc12345"
    assert lines[2].startswith("DARCKWARE_PASSWORD=")


def test_remote_support_system_scripts_registered_and_hybrid():
    by_key = {s["system_key"]: s for s in SYSTEM_SCRIPTS}
    for platform in ("windows", "linux"):
        spec = by_key[f"remote_support_installer:{platform}"]
        params = validate_parameters(spec["parameters"])
        assert [p["name"] for p in params] == ["TAILSCALE_AUTHKEY", "DARCKWARE_PASSWORD"]
        assert all(p["secret"] and not p["required"] for p in params)
        # Blank parameters keep interactive mode
        resolved_empty, secrets_empty = resolve_values(params, {})
        assert secrets_empty == []
        rendered_empty = render_script(platform, spec["content"], resolved_empty)
        assert "DARCKWARE - REMOTE SUPPORT" in rendered_empty
        # Filled parameters are masked as secrets
        resolved_filled, secrets_filled = resolve_values(
            params, {"TAILSCALE_AUTHKEY": "tskey-auth-12345678", "DARCKWARE_PASSWORD": "Str0ng!Pass#2026"}
        )
        assert secrets_filled == ["tskey-auth-12345678", "Str0ng!Pass#2026"]
        rendered_filled = render_script(platform, spec["content"], resolved_filled)
        assert "tskey-auth-12345678" in rendered_filled


def test_all_hardened_system_scripts_and_helpers():
    by_key = {s["system_key"]: s for s in SYSTEM_SCRIPTS}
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
    assert "Darckware-SSH-Tailscale" in by_key["ssh_diagnostic:windows"]["content"]
    assert "nft list tables" in by_key["ssh_diagnostic:linux"]["content"]
    assert "iptables -S INPUT" in by_key["ssh_diagnostic:linux"]["content"]

    ew, _ = enrollment_script(
        "windows", name="pc-01", tag="tag:cliente-users", auth_key="tskey-auth-12345678",
        password=generate_password(), public_key=PUBKEY,
    )
    assert "WindowsBuiltInRole]::Administrator" in ew
    assert "Get-AuthenticodeSignature" in ew
    assert "401 Unauthorized" in ew
    assert "OpenSSH.Client~~~~0.0.1.0" in ew
    assert "InterfaceAlias" in ew

    el, _ = enrollment_script(
        "linux", name="srv-01", tag="tag:cliente-srv", auth_key="tskey-auth-12345678",
        password=generate_password(), public_key=PUBKEY,
    )
    for token in ("firewall-cmd", "darckware_remote_support", "iptables", "openssh-client", "yum"):
        assert token in el

    pw, _ = preparation_script("windows", "darckware", PUBKEY)
    assert "WindowsBuiltInRole]::Administrator" in pw
    assert "OpenSSH.Client~~~~0.0.1.0" in pw

    pl, _ = preparation_script("linux", "darckware", PUBKEY)
    for token in ("firewall-cmd", "darckware_remote_support", "iptables", "yum"):
        assert token in pl


@pytest_asyncio.fixture
async def rs_client(admin_headers):
    app = FastAPI()
    app.include_router(remote_support_routes.router)
    app.include_router(host_script_routes.router)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test", headers=admin_headers) as ac:
        yield ac


@pytest_asyncio.fixture
async def rs_user_client(auth_headers):
    app = FastAPI()
    app.include_router(remote_support_routes.router)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test", headers=auth_headers) as ac:
        yield ac


@pytest.mark.asyncio
async def test_remote_support_api_endpoints_and_rbac(rs_client, rs_user_client):
    # Non-admin denied
    assert (await rs_user_client.get("/api/v1/remote-support/info")).status_code == 403
    assert (await rs_user_client.get("/api/v1/remote-support/files/install-windows")).status_code == 403
    assert (await rs_user_client.get("/api/v1/remote-support/docs/security")).status_code == 403

    # Admin info
    info_resp = await rs_client.get("/api/v1/remote-support/info")
    assert info_resp.status_code == 200
    info = info_resp.json()
    assert info["version"] == "1.0.0"
    assert info["checksums_valid"] is True
    assert len(info["files"]) == 4

    # Download file + SHA-256 header
    dl = await rs_client.get("/api/v1/remote-support/files/install-windows")
    assert dl.status_code == 200
    assert 'filename="install-windows.ps1"' in dl.headers["content-disposition"]
    assert dl.headers["x-content-sha256"] == hashlib.sha256(dl.content).hexdigest()
    assert dl.headers["x-content-checksum-valid"] == "true"

    # Unknown / traversal keys rejected with 404
    assert (await rs_client.get("/api/v1/remote-support/files/..%2FVERSION")).status_code == 404
    assert (await rs_client.get("/api/v1/remote-support/docs/unknown")).status_code == 404

    # Doc fetch
    doc = await rs_client.get("/api/v1/remote-support/docs/troubleshooting")
    assert doc.status_code == 200
    assert "401 Unauthorized" in doc.json()["content"]

    # Clean up download audit event
    async with AsyncSessionLocal() as db:
        await db.execute(delete(AuditEvent).where(AuditEvent.entity_type == "remote_support_file"))
        await db.commit()


@pytest.mark.asyncio
async def test_render_endpoint_mints_tailscale_key_and_skips_rustdesk_vault_for_tailscale_only(rs_client):
    await seed_system_scripts()
    async with AsyncSessionLocal() as db:
        ts_win = (
            await db.execute(select(HostScript).where(HostScript.system_key == "tailscale_install:windows"))
        ).scalar_one()
        ra_win = (
            await db.execute(select(HostScript).where(HostScript.system_key == "remote_access_install:windows"))
        ).scalar_one()
        rs_lin = (
            await db.execute(select(HostScript).where(HostScript.system_key == "remote_support_installer:linux"))
        ).scalar_one()

    with patch("app.core.tailscale_api.load_api_key", new=AsyncMock(return_value="tskey-api-test")), \
         patch("app.core.tailscale_api.create_auth_key", new=AsyncMock(return_value="tskey-auth-minted-999")) as mock_create:
        resp = await rs_client.post(
            f"/api/v1/host-scripts/{ts_win.id}:render",
            json={"parameter_values": {"TAILSCALE_TAG": "tag:cliente-users"}},
        )
    assert resp.status_code == 200
    body = resp.json()
    assert "tskey-auth-minted-999" in body["script"]
    mock_create.assert_awaited_once_with("tskey-api-test", "tag:cliente-users", "forgehub render tag:cliente-users", preauthorized=False)

    # remote_access_install with somente_tailscale must NOT call vault_reveal_name for RUSTDESK_SERVER
    with patch("app.api.routes.host_execution.vault_reveal_name", new=AsyncMock(side_effect=AssertionError("vault should not be called"))):
        resp_ts_only = await rs_client.post(
            f"/api/v1/host-scripts/{ra_win.id}:render",
            json={"parameter_values": {"COMPONENTES": "somente_tailscale", "TAILSCALE_AUTHKEY": "tskey-auth-direct123"}},
        )
    assert resp_ts_only.status_code == 200
    assert "tskey-auth-direct123" in resp_ts_only.json()["script"]

    # remote_support_installer:linux renders cleanly with 0 machines and preserves shebang
    resp_rs = await rs_client.post(
        f"/api/v1/host-scripts/{rs_lin.id}:render",
        json={"parameter_values": {"TAILSCALE_AUTHKEY": "tskey-auth-hybrid123", "DARCKWARE_PASSWORD": "Str0ng!Pass#2026"}},
    )
    assert resp_rs.status_code == 200
    assert resp_rs.json()["script"].splitlines()[0] == "#!/usr/bin/env bash"
    assert "tskey-auth-hybrid123" in resp_rs.json()["script"]

    async with AsyncSessionLocal() as db:
        await db.execute(
            delete(AuditEvent).where(
                AuditEvent.entity_id.in_([ts_win.id, ra_win.id, rs_lin.id]),
                AuditEvent.event_type == "rendered_for_copy",
            )
        )
        await db.commit()
