"""Per-user connection policy validation and enforcement (public IP/CIDR, concurrency, timeout)."""
from __future__ import annotations

import ipaddress
import re
from typing import Any

from fastapi import HTTPException, Request, status

from app.core.auth_rate_limit import _client_ip

ALLOWED_CONCURRENCIES = ("single", "multiple")
ALLOWED_TIMEOUT_HOURS = (1, 8, 24, 72)


def default_connection_policy() -> dict[str, Any]:
    return {
        "concurrency": "multiple",
        "timeout_hours": 8,
        "revoke_existing_on_reset": True,
        "allowed_ip_ranges": [],
        "blocked_ip_ranges": [],
    }


def parse_allowed_ip_ranges(raw: list[str] | str | None) -> list[str]:
    """Validate and normalize IPv4/IPv6 addresses or CIDR blocks (rejects /0)."""
    if raw is None:
        return []
    tokens: list[str] = []
    if isinstance(raw, str):
        tokens = [t.strip() for t in re.split(r"[\s,;]+", raw) if t.strip()]
    else:
        for item in raw:
            tokens.extend([t.strip() for t in re.split(r"[\s,;]+", str(item)) if t.strip()])

    normalized: list[str] = []
    seen: set[str] = set()
    for token in tokens:
        try:
            if "/" in token:
                net = ipaddress.ip_network(token, strict=False)
                if net.prefixlen == 0:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Invalid CIDR '{token}': /0 is not allowed (leave empty for any IP)",
                    )
                canonical = str(net)
            else:
                addr = ipaddress.ip_address(token)
                canonical = str(addr)
        except HTTPException:
            raise
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid public IP or CIDR: '{token}'",
            ) from None
        if canonical not in seen:
            seen.add(canonical)
            normalized.append(canonical)
    return normalized


def normalize_connection_policy(raw: dict[str, Any] | None) -> dict[str, Any]:
    base = default_connection_policy()
    if not raw or not isinstance(raw, dict):
        return base
    concurrency = raw.get("concurrency", base["concurrency"])
    if concurrency not in ALLOWED_CONCURRENCIES:
        raise HTTPException(status_code=400, detail=f"concurrency must be one of {ALLOWED_CONCURRENCIES}")
    timeout_hours = raw.get("timeout_hours", base["timeout_hours"])
    if isinstance(timeout_hours, bool) or not isinstance(timeout_hours, int) or timeout_hours not in ALLOWED_TIMEOUT_HOURS:
        raise HTTPException(status_code=400, detail=f"timeout_hours must be one of {ALLOWED_TIMEOUT_HOURS}")
    revoke_existing = bool(raw.get("revoke_existing_on_reset", True))
    allowed_ips = parse_allowed_ip_ranges(raw.get("allowed_ip_ranges"))
    blocked_ips = parse_allowed_ip_ranges(raw.get("blocked_ip_ranges"))
    return {
        "concurrency": concurrency,
        "timeout_hours": timeout_hours,
        "revoke_existing_on_reset": revoke_existing,
        "allowed_ip_ranges": allowed_ips,
        "blocked_ip_ranges": blocked_ips,
    }


def _unwrap_ip(ip_str: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        addr = ipaddress.ip_address(ip_str.strip())
    except ValueError:
        return None
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        return addr.ipv4_mapped
    return addr


def _ip_matches_any(addr: ipaddress.IPv4Address | ipaddress.IPv6Address, ranges: list[str]) -> bool:
    for entry in ranges:
        try:
            if "/" in entry:
                net = ipaddress.ip_network(entry, strict=False)
                if addr.version == net.version and addr in net:
                    return True
            else:
                target = _unwrap_ip(entry)
                if target is not None and addr == target:
                    return True
        except ValueError:
            continue
    return False


def is_ip_allowed_for_policy(client_ip: str, policy: dict[str, Any] | None) -> bool:
    """Return True if `client_ip` is not in `blocked_ip_ranges` and satisfies `allowed_ip_ranges`."""
    if not policy or not isinstance(policy, dict):
        return True
    blocked = policy.get("blocked_ip_ranges") or []
    allowed = policy.get("allowed_ip_ranges") or []
    if not blocked and not allowed:
        return True
    addr = _unwrap_ip(client_ip)
    if addr is None:
        return False
    if blocked and _ip_matches_any(addr, blocked):
        return False
    if allowed:
        return _ip_matches_any(addr, allowed)
    return True


def client_public_ip(request: Request) -> str:
    return _client_ip(request)
