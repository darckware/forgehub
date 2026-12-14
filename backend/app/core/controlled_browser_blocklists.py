"""Public threat-intelligence blocklist feeds, .txt parser, auto-updater, and bridge snapshot sync."""
from __future__ import annotations

import asyncio
import ipaddress
import logging
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models.controlled_browser import ControlledBrowserBlocklist, ControlledBrowserPolicy

logger = logging.getLogger(__name__)

MAX_FEED_BYTES = 15 * 1024 * 1024  # 15 MB safety cap per feed/upload
_HOSTS_LOOPBACK = {"0.0.0.0", "127.0.0.1", "::1", "::", "localhost"}
_DOMAIN_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$")

DEFAULT_BLOCKLIST_FEEDS: tuple[dict[str, str], ...] = (
    {
        "slug": "urlhaus-domains",
        "name": "URLhaus Malware Domains (abuse.ch)",
        "category": "domains",
        "source_url": "https://malware-filter.gitlab.io/malware-filter/urlhaus-filter-domains.txt",
    },
    {
        "slug": "phishing-army",
        "name": "Phishing Army",
        "category": "domains",
        "source_url": "https://phishing.army/download/phishing_army_blocklist.txt",
    },
    {
        "slug": "openphish",
        "name": "OpenPhish Feed",
        "category": "domains",
        "source_url": "https://openphish.com/feed.txt",
    },
    {
        "slug": "feodo-tracker-ips",
        "name": "Feodo Tracker C2 IPs (abuse.ch)",
        "category": "ips",
        "source_url": "https://feodotracker.abuse.ch/downloads/ipblocklist.txt",
    },
    {
        "slug": "spamhaus-drop",
        "name": "Spamhaus DROP CIDRs",
        "category": "ips",
        "source_url": "https://www.spamhaus.org/drop/drop.txt",
    },
    {
        "slug": "firehol-level1",
        "name": "FireHOL Level 1 (IPs & CIDRs)",
        "category": "ips",
        "source_url": "https://raw.githubusercontent.com/firehol/blocklist-ipsets/master/firehol_level1.netset",
    },
    {
        "slug": "blocklist-de-all",
        "name": "Blocklist.de Active Attacks",
        "category": "ips",
        "source_url": "https://lists.blocklist.de/lists/all.txt",
    },
    {
        "slug": "ipsum-level3",
        "name": "IPsum Level 3 (Threat IPs)",
        "category": "ips",
        "source_url": "https://raw.githubusercontent.com/stamparm/ipsum/master/levels/3.txt",
    },
)


def _strip_inline_comment(line: str) -> str:
    for marker in ("#", ";", "!"):
        idx = line.find(marker)
        if idx != -1:
            line = line[:idx]
    return line.strip()


def parse_blocklist_entry(raw: str) -> tuple[str | None, str | None]:
    """Parse a single non-empty line into (domain, ip_or_cidr). At most one is non-None."""
    cleaned = _strip_inline_comment(raw)
    if not cleaned:
        return None, None

    parts = cleaned.split()
    if len(parts) >= 2 and parts[0] in _HOSTS_LOOPBACK:
        token = parts[1]
    else:
        token = parts[0]

    token = token.strip().lower()
    if not token or token in _HOSTS_LOOPBACK:
        return None, None

    # Full URL (e.g. OpenPhish feed) -> extract hostname
    if token.startswith(("http://", "https://")):
        try:
            host = (urlsplit(token).hostname or "").strip().lower().rstrip(".")
        except ValueError:
            return None, None
        token = host
        if not token or token in _HOSTS_LOOPBACK:
            return None, None

    # Try IP address or CIDR network first
    if "/" in token:
        try:
            net = ipaddress.ip_network(token, strict=False)
            if net.prefixlen == 0:
                return None, None
            return None, str(net)
        except ValueError:
            # Could be domain/path without scheme
            token = token.split("/", 1)[0]
    else:
        try:
            ip = ipaddress.ip_address(token)
            return None, str(ip)
        except ValueError:
            pass

    # Strip leading wildcard prefix like *. or .
    if token.startswith("*."):
        token = token[2:]
    token = token.lstrip(".").rstrip(".")

    if _DOMAIN_RE.match(token) and token not in _HOSTS_LOOPBACK:
        return token, None
    return None, None


def parse_blocklist_text(raw_text: str) -> tuple[list[str], list[str]]:
    """Parse multi-line .txt or threat feed into sorted deduplicated (domains, ip_cidrs)."""
    domains: set[str] = set()
    ip_cidrs: set[str] = set()
    for line in raw_text.splitlines():
        dom, ip_val = parse_blocklist_entry(line)
        if dom:
            domains.add(dom)
        elif ip_val:
            ip_cidrs.add(ip_val)
    return sorted(domains), sorted(ip_cidrs)


async def seed_default_blocklists(db: AsyncSession) -> list[ControlledBrowserBlocklist]:
    """Ensure all curated public threat feeds exist in company.controlled_browser_blocklists."""
    existing = (await db.execute(select(ControlledBrowserBlocklist))).scalars().all()
    existing_slugs = {item.slug for item in existing}
    added = False
    for feed in DEFAULT_BLOCKLIST_FEEDS:
        if feed["slug"] not in existing_slugs:
            db.add(
                ControlledBrowserBlocklist(
                    slug=feed["slug"],
                    name=feed["name"],
                    category=feed["category"],
                    source_type="feed",
                    source_url=feed["source_url"],
                    enabled=True,
                    domains=[],
                    ip_cidrs=[],
                    domains_count=0,
                    ips_count=0,
                )
            )
            added = True
    if added:
        await db.commit()
    rows = (
        await db.execute(
            select(ControlledBrowserBlocklist).order_by(
                ControlledBrowserBlocklist.source_type.asc(),
                ControlledBrowserBlocklist.name.asc(),
            )
        )
    ).scalars().all()
    return list(rows)


async def sync_blocklist_feed(db: AsyncSession, blocklist: ControlledBrowserBlocklist) -> ControlledBrowserBlocklist:
    """Download and parse a single public blocklist feed."""
    if blocklist.source_type not in ("feed", "custom_feed") or not blocklist.source_url:
        return blocklist
    try:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
            async with client.stream("GET", blocklist.source_url, headers={"User-Agent": "ForgeHub-BlocklistSync/1.0"}) as resp:
                resp.raise_for_status()
                chunks: list[bytes] = []
                total = 0
                async for chunk in resp.aiter_bytes(65536):
                    total += len(chunk)
                    if total > MAX_FEED_BYTES:
                        raise ValueError("Feed exceeded 15 MB safety limit")
                    chunks.append(chunk)
        raw_text = b"".join(chunks).decode("utf-8", errors="replace")
        domains, ip_cidrs = await asyncio.to_thread(parse_blocklist_text, raw_text)
        blocklist.domains = domains
        blocklist.ip_cidrs = ip_cidrs
        blocklist.domains_count = len(domains)
        blocklist.ips_count = len(ip_cidrs)
        blocklist.last_synced_at = datetime.now(timezone.utc)
        blocklist.last_error = None
    except Exception as exc:
        blocklist.last_error = str(exc)[:400]
        logger.warning("Blocklist sync failed for %s: %s", blocklist.slug, exc)
    await db.commit()
    await db.refresh(blocklist)
    return blocklist


async def push_blocklist_snapshot_to_bridge(db: AsyncSession) -> dict[str, int | bool]:
    """Compile all enabled blocklists + policy manual entries and sync snapshot to host-bridge."""
    rows = (
        await db.execute(
            select(ControlledBrowserBlocklist).where(ControlledBrowserBlocklist.enabled == True)  # noqa: E712
        )
    ).scalars().all()
    domains: set[str] = set()
    ip_cidrs: set[str] = set()
    for row in rows:
        domains.update(row.domains or [])
        ip_cidrs.update(row.ip_cidrs or [])

    policy = await db.get(ControlledBrowserPolicy, 1)
    if policy and policy.blocked_domains:
        for entry in policy.blocked_domains:
            dom, ip_val = parse_blocklist_entry(str(entry))
            if dom:
                domains.add(dom)
            elif ip_val:
                ip_cidrs.add(ip_val)

    payload = {
        "domains": sorted(domains),
        "ip_cidrs": sorted(ip_cidrs),
    }
    synced = False
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"{settings.CHAT_BRIDGE_URL}/v1/controlled-browser/blocklists/sync",
                headers={"X-Bridge-Token": settings.CHAT_BRIDGE_TOKEN},
                json=payload,
            )
            synced = resp.status_code == 200
    except Exception as exc:
        logger.warning("Could not push blocklist snapshot to host-bridge: %s", exc)
    return {
        "synced": synced,
        "domains_count": len(payload["domains"]),
        "ips_count": len(payload["ip_cidrs"]),
    }


async def run_due_blocklist_updates(db: AsyncSession) -> int:
    """Sync any enabled public feed whose last_synced_at is missing or older than the configured interval."""
    policy = await db.get(ControlledBrowserPolicy, 1)
    if policy is not None and not policy.blocklist_auto_update:
        return 0
    interval_hours = max(1, int(policy.blocklist_update_interval_hours if policy else 12))
    cutoff = datetime.now(timezone.utc) - timedelta(hours=interval_hours)

    feeds = await seed_default_blocklists(db)
    updated_count = 0
    for item in feeds:
        if item.source_type not in ("feed", "custom_feed") or not item.enabled:
            continue
        if item.last_synced_at is None or item.last_synced_at < cutoff:
            await sync_blocklist_feed(db, item)
            updated_count += 1
    if updated_count > 0:
        await push_blocklist_snapshot_to_bridge(db)
    return updated_count
