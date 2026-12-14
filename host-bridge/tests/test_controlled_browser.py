import asyncio
import json
import socket
import sys
from pathlib import Path

import pytest
from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from controlled_browser import (
    ControlledBrowserBroker,
    check_controlled_url,
    normalize_allowed_hosts,
    parse_forgevault_capture_url,
)


def fake_resolve(host, _port=None):
    if host in ("127.1", "localhost", "internal.local", "127.0.0.1.nip.io"):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))]
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]


def test_allowlist_and_ssrf_guards():
    allowed = normalize_allowed_hosts(["https://console.groq.com/keys", "openrouter.ai"])
    assert allowed == frozenset({"console.groq.com", "openrouter.ai"})

    assert check_controlled_url("https://console.groq.com/keys", allowed, resolve=fake_resolve) == "console.groq.com"

    # Empty allowlist fails closed
    with pytest.raises(HTTPException) as exc:
        check_controlled_url("https://console.groq.com/keys", frozenset(), resolve=fake_resolve)
    assert exc.value.status_code == 403

    # Non-allowlisted domain refused
    with pytest.raises(HTTPException) as exc:
        check_controlled_url("https://evil.example.com/", allowed, resolve=fake_resolve)
    assert exc.value.status_code == 403

    # Non-HTTPS refused
    with pytest.raises(HTTPException) as exc:
        check_controlled_url("http://console.groq.com/keys", allowed, resolve=fake_resolve)
    assert exc.value.status_code == 422

    # Even if an attacker somehow listed a private-resolving host, SSRF guard blocks it
    with pytest.raises(HTTPException) as exc:
        check_controlled_url("https://127.0.0.1.nip.io/", frozenset({"127.0.0.1.nip.io"}), resolve=fake_resolve)
    assert exc.value.status_code == 403

    # Blocklist mode: allows public HTTPS research, blocks blocklisted domains + subdomains + *.darckware.net + SSRF
    blocked = frozenset({"bank.example.com"})
    assert check_controlled_url("https://openrouter.ai/models", frozenset(), resolve=fake_resolve, policy_mode="blocklist", blocked_hosts=blocked) == "openrouter.ai"
    for refused in (
        "https://bank.example.com/login",
        "https://app.bank.example.com/login",
        "https://forgevault.darckware.net/login",
        "https://127.0.0.1.nip.io/",
    ):
        with pytest.raises(HTTPException) as exc:
            check_controlled_url(refused, frozenset(), resolve=fake_resolve, policy_mode="blocklist", blocked_hosts=blocked)
        assert exc.value.status_code == 403


def test_parse_forgevault_capture_url_strict():
    good = "https://forgevault.darckware.net/capture/fv_cap_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    submit_url, prefix = parse_forgevault_capture_url(good)
    assert submit_url.startswith("https://forgevault.darckware.net/api/v1/capture-links/fv_cap_")
    assert submit_url.endswith("/submit")
    assert prefix.endswith("****")

    # Wrong origin blocked
    with pytest.raises(HTTPException) as exc:
        parse_forgevault_capture_url("https://evil.example/capture/fv_cap_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA")
    assert exc.value.status_code == 403

    # Wrong path blocked
    with pytest.raises(HTTPException) as exc:
        parse_forgevault_capture_url("https://forgevault.darckware.net/api/v1/secrets")
    assert exc.value.status_code == 422


def test_controlled_broker_flow_and_capture_to_vault(tmp_path):
    state = {"url": "about:blank", "clipboard": "gsk_secret_from_groq_12345", "captured": None}

    async def fake_cdp(target_id, method, params=None):
        params = params or {}
        if method == "Target.createBrowserContext":
            return {"browserContextId": "ctx-1"}
        if method == "Target.createTarget":
            return {"targetId": "tgt-1"}
        if method == "Page.navigate":
            state["url"] = params["url"]
            return {"frameId": "f-1"}
        if method == "Browser.grantPermissions":
            return {}
        if method == "Target.disposeBrowserContext":
            return {}
        if method == "Runtime.evaluate":
            expr = params.get("expression", "")
            if expr == "location.href":
                return {"result": {"value": state["url"]}}
            if "document.title" in expr:
                return {"result": {"value": json.dumps({"url": state["url"], "title": "Groq", "text": "API Keys"})}}
            if expr == "navigator.clipboard.readText()":
                return {"result": {"value": state["clipboard"]}}
            if expr == "navigator.clipboard.writeText('')":
                state["clipboard"] = ""
                return {"result": {"value": None}}
            return {"result": {"value": {"applied": True}}}
        raise AssertionError(f"Unexpected CDP method: {method}")

    async def fake_post(url, body):
        state["captured"] = (url, body)
        return 200, {"status": "completed", "secretId": "11111111-2222-3333-4444-555555555555", "secretName": "GROQ_KEY", "version": 1}

    broker = ControlledBrowserBroker(tmp_path / "controlled.sqlite", fake_cdp, resolve=fake_resolve, http_post=fake_post)
    allowed = ["console.groq.com"]

    res_open = asyncio.run(broker.act(scope="muse:1", agent_name="Muse", action="open", allowed_hosts=allowed))
    assert res_open["isolated"] is True

    res_nav = asyncio.run(broker.act(scope="muse:1", agent_name="Muse", action="navigate", allowed_hosts=allowed, url="https://console.groq.com/keys"))
    assert res_nav["status"] == "completed"

    # Capture from clipboard -> submits to ForgeVault, scrubs clipboard, never returns secret value
    cap_url = "https://forgevault.darckware.net/capture/fv_cap_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    res_cap = asyncio.run(broker.act(scope="muse:1", agent_name="Muse", action="capture_to_vault", allowed_hosts=allowed, capture_url=cap_url))
    assert res_cap["status"] == "completed"
    assert res_cap["secretId"] == "11111111-2222-3333-4444-555555555555"
    assert "gsk_secret_from_groq_12345" not in str(res_cap)
    assert state["captured"][1] == {"value": "gsk_secret_from_groq_12345"}
    assert state["clipboard"] == ""

    # Redirect outside allowlist blocks subsequent read/capture
    state["url"] = "https://evil.example.com/phish"
    with pytest.raises(HTTPException) as exc:
        asyncio.run(broker.act(scope="muse:1", agent_name="Muse", action="read", allowed_hosts=allowed))
    assert exc.value.status_code == 403

    res_close = asyncio.run(broker.act(scope="muse:1", agent_name="Muse", action="close", allowed_hosts=allowed))
    assert res_close["closed"] is True
    assert broker.list_sessions() == []


def test_blocklist_snapshot_blocks_domains_subdomains_and_resolved_ip_cidrs():
    from controlled_browser import BlocklistSnapshot, check_controlled_url

    snap = BlocklistSnapshot.from_raw(
        domains=["malware.example.com"],
        ip_cidrs=["198.51.100.77", "203.0.113.0/24"],
    )

    def _public_resolve(ip: str):
        return lambda host, port, *a, **kw: [(2, 1, 6, "", (ip, 443))]

    # Clean domain resolving to clean public IP is allowed in blocklist mode
    assert check_controlled_url(
        "https://docs.python.org/3/",
        allowed_hosts=frozenset(),
        resolve=_public_resolve("1.1.1.1"),
        policy_mode="blocklist",
        snapshot=snap,
    ) == "docs.python.org"

    # Subdomain of blocked domain is rejected
    with pytest.raises(HTTPException) as exc1:
        check_controlled_url(
            "https://cdn.malware.example.com/payload",
            allowed_hosts=frozenset(),
            resolve=_public_resolve("1.1.1.1"),
            policy_mode="blocklist",
            snapshot=snap,
        )
    assert exc1.value.status_code == 403

    # Clean domain resolving to blocked single IP is rejected
    with pytest.raises(HTTPException) as exc2:
        check_controlled_url(
            "https://innocent-looking.org/",
            allowed_hosts=frozenset(),
            resolve=_public_resolve("198.51.100.77"),
            policy_mode="blocklist",
            snapshot=snap,
        )
    assert exc2.value.status_code == 403

    # Clean domain resolving to IP inside blocked CIDR is rejected
    with pytest.raises(HTTPException) as exc3:
        check_controlled_url(
            "https://another-domain.org/",
            allowed_hosts=frozenset(),
            resolve=_public_resolve("203.0.113.42"),
            policy_mode="blocklist",
            snapshot=snap,
        )
    assert exc3.value.status_code == 403
