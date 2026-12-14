"""Auth brute-force protection: IP rate limiting, account lockout, and timing-attack mitigation."""
import ipaddress
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request, status

from app.core.security import hash_password, verify_password
from app.db.models.user import User

AUTH_RATE_LIMIT_MAX_REQUESTS = 20
AUTH_RATE_LIMIT_WINDOW_SECONDS = 60
AUTH_RATE_LIMIT_MAX_BUCKETS = 10_000

MAX_FAILED_LOGIN_ATTEMPTS = 5
LOCKOUT_DURATION = timedelta(minutes=15)

# Pre-computed dummy hash used when a username does not exist so response
# latency stays comparable to a real bcrypt verification (timing-attack mitigation).
_DUMMY_BCRYPT_HASH = hash_password("Dummy!TimingMitigation#2026")

_ip_buckets: dict[str, deque[float]] = defaultdict(deque)


def _is_trusted_proxy(host: str) -> bool:
    if not host:
        return False
    if host in {"testclient", "localhost"}:
        return True
    try:
        addr = ipaddress.ip_address(host)
        return addr.is_loopback or addr.is_private
    except ValueError:
        return False


def _client_ip(request: Request) -> str:
    peer = request.client.host if request.client else ""
    if _is_trusted_proxy(peer):
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            # Take the rightmost non-proxy hop (closest to our trusted proxy)
            # so a client-prepended X-Forwarded-For value cannot spoof the key.
            hops = [h.strip() for h in forwarded.split(",") if h.strip()]
            for hop in reversed(hops):
                if not _is_trusted_proxy(hop):
                    return hop
        real_ip = (request.headers.get("x-real-ip") or "").strip()
        if real_ip and not _is_trusted_proxy(real_ip):
            return real_ip
        if forwarded:
            hops = [h.strip() for h in forwarded.split(",") if h.strip()]
            if hops:
                return hops[-1]
        if real_ip:
            return real_ip
    return peer or "unknown"


def _evict_stale_buckets(cutoff: float) -> None:
    stale = [ip for ip, b in _ip_buckets.items() if not b or b[-1] <= cutoff]
    for ip in stale:
        del _ip_buckets[ip]
    if len(_ip_buckets) > AUTH_RATE_LIMIT_MAX_BUCKETS:
        # Drop oldest keys to keep memory bounded under distributed floods.
        excess = len(_ip_buckets) - AUTH_RATE_LIMIT_MAX_BUCKETS
        for ip in list(_ip_buckets.keys())[:excess]:
            del _ip_buckets[ip]


def enforce_auth_rate_limit(
    request: Request,
    *,
    max_requests: int = AUTH_RATE_LIMIT_MAX_REQUESTS,
    window_seconds: int = AUTH_RATE_LIMIT_WINDOW_SECONDS,
) -> None:
    """Sliding-window per-IP rate limiter for /api/v1/auth/* and re-auth endpoints."""
    ip = _client_ip(request)
    now = time.monotonic()
    cutoff = now - window_seconds
    if len(_ip_buckets) > 256:
        _evict_stale_buckets(cutoff)
    bucket = _ip_buckets[ip]
    while bucket and bucket[0] <= cutoff:
        bucket.popleft()
    if len(bucket) >= max_requests:
        retry_after = max(1, int(window_seconds - (now - bucket[0])))
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many authentication attempts. Please try again shortly.",
            headers={"Retry-After": str(retry_after)},
        )
    bucket.append(now)


def reset_auth_rate_limits() -> None:
    """Clear in-memory rate-limit buckets (for unit/integration tests)."""
    _ip_buckets.clear()


def verify_dummy_password(password: str) -> None:
    """Run constant-work bcrypt check when a user record does not exist."""
    verify_password(password, _DUMMY_BCRYPT_HASH)


def record_failed_login(user: User) -> bool:
    """Increment failed attempts; lock account for 15 min on 5th failure.

    If a previous lockout already expired, reset the counter before counting
    the new failure so a single mistake does not immediately re-lock the user.
    Returns True if this failure triggered a new lockout.
    """
    if user.locked_until is not None and not user.is_locked:
        user.failed_login_attempts = 0
        user.locked_until = None
    user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
    if user.failed_login_attempts >= MAX_FAILED_LOGIN_ATTEMPTS:
        user.locked_until = datetime.now(timezone.utc) + LOCKOUT_DURATION
        return True
    return False


def clear_lockout(user: User) -> None:
    """Reset failed attempt counter and clear any active lockout."""
    user.failed_login_attempts = 0
    user.locked_until = None
