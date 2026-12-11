"""
app/core/security.py — Authentication, rate limiting, and AI output phone-number allowlist filtering.
"""

from collections import defaultdict, deque
import hashlib
import hmac
import re
import secrets
import threading
import time
from fastapi import HTTPException, Request, status

from app.config import get_settings, get_verified_phone_numbers


# ---------------------------------------------------------------------------
# Device Token & API Key Authentication
# ---------------------------------------------------------------------------

def issue_device_token(ttl_seconds: int = 86400) -> str:
    """Issue a short-lived HMAC-signed device token for web/mobile clients."""
    settings = get_settings()
    expires_at = int(time.time()) + ttl_seconds
    nonce = secrets.token_hex(8)
    payload = f"{expires_at}.{nonce}"
    sig = hmac.new(
        settings.DEVICE_TOKEN_SECRET.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{payload}.{sig}"


def verify_device_token(token: str | None) -> bool:
    """Validate an HMAC-signed device token issued by the server."""
    if not token or token.count(".") != 2:
        return False
    try:
        expires_s, nonce, sig = token.split(".", 2)
        expires_at = int(expires_s)
        if time.time() > expires_at:
            return False
        settings = get_settings()
        payload = f"{expires_s}.{nonce}"
        expected = hmac.new(
            settings.DEVICE_TOKEN_SECRET.encode("utf-8"),
            payload.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return hmac.compare_digest(sig, expected)
    except Exception:
        return False


async def require_app_auth(request: Request) -> None:
    """
    Require either X-App-Key or a valid X-Device-Token on all AI, voice, and speech endpoints.
    """
    settings = get_settings()
    app_key = (request.headers.get("X-App-Key") or "").strip()
    device_token = (request.headers.get("X-Device-Token") or "").strip()

    if device_token and verify_device_token(device_token):
        return

    if app_key:
        if settings.APP_API_KEY:
            if hmac.compare_digest(app_key, settings.APP_API_KEY):
                return
        elif not settings.is_production and settings.DEV_APP_KEY:
            if hmac.compare_digest(app_key, settings.DEV_APP_KEY):
                return

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing or invalid X-App-Key or X-Device-Token.",
        headers={"WWW-Authenticate": "X-App-Key"},
    )


async def require_admin_auth(request: Request) -> None:
    """
    Lock administrative endpoints (such as /api/v1/cfa-chat) behind server-side authentication.
    Fails closed when ADMIN_API_TOKEN is not configured.
    """
    settings = get_settings()
    admin_token = (request.headers.get("X-Admin-Token") or "").strip()
    if not settings.ADMIN_API_TOKEN or not admin_token:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrative authentication required.",
        )
    if not hmac.compare_digest(admin_token, settings.ADMIN_API_TOKEN):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid administrative credentials.",
        )


# ---------------------------------------------------------------------------
# In-Memory Sliding-Window Rate Limiter
# ---------------------------------------------------------------------------

class SlidingWindowRateLimiter:
    """Thread-safe per-client sliding-window rate limiter."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window_seconds: int = 60) -> tuple[bool, int]:
        now = time.time()
        cutoff = now - window_seconds
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= limit:
                retry_after = max(1, int(window_seconds - (now - q[0])))
                return False, retry_after
            q.append(now)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


_rate_limiter = SlidingWindowRateLimiter()


def get_rate_limiter() -> SlidingWindowRateLimiter:
    return _rate_limiter


async def rate_limit_ai(request: Request) -> None:
    """FastAPI dependency enforcing rate limits on all AI, voice, and speech routes."""
    settings = get_settings()
    limit = max(1, settings.RATE_LIMIT_REQUESTS_PER_MINUTE)
    client_ip = request.client.host if request.client else "unknown"
    bucket = f"{client_ip}:ai_voice"
    allowed, retry_after = _rate_limiter.check(bucket, limit=limit, window_seconds=60)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Please wait before sending more requests.",
            headers={"Retry-After": str(retry_after)},
        )


# ---------------------------------------------------------------------------
# Phone Number Allowlist Post-Processing Filter
# ---------------------------------------------------------------------------

# Match international/local phone numbers (+251..., 09..., 07..., 011...) and shortcodes in phone contexts
_LONG_PHONE_RE = re.compile(
    r"(?<!\d)"
    r"(?:"
    r"\+\d{1,3}[\s.-]?\(?\d{1,4}\)?(?:[\s.-]?\d{2,4}){2,4}"
    r"|0(?:9|7|11)\d(?:[\s.-]?\d{2,4}){2,3}"
    r"|\b\d{3}[\s.-]\d{3}[\s.-]\d{4}\b"
    r")"
    r"(?!\d)"
)
_SHORTCODE_CONTEXT_RE = re.compile(
    r"(?i)"
    r"((?:call|dial|phone|hotline|helpline|short\s*code|tel|telephone|ስልክ|መስመር|ይደውሉ|ደውል)[:\s#-]*)"
    r"(\b\d{3,5}\b)"
)
_KNOWN_UNVERIFIED_SHORTCODES_RE = re.compile(r"(?<!\d)(6922|8221)(?!\d)")


def filter_unverified_phone_numbers(text: str) -> str:
    """
    Strip or redact any phone numbers in an AI response that are NOT in
    the server-side verified contact allowlist (config.VERIFIED_CONTACTS).
    Preserves proclamation numbers (1156/2019), article numbers, and verified emergency lines (991).
    """
    if not text:
        return ""

    allowed_digits = get_verified_phone_numbers()

    def _replace_long(match: re.Match) -> str:
        raw = match.group(0)
        digits = "".join(ch for ch in raw if ch.isdigit())
        if digits in allowed_digits or raw.strip() in allowed_digits:
            return raw
        return "[UNVERIFIED_NUMBER_REMOVED]"

    def _replace_shortcode_ctx(match: re.Match) -> str:
        prefix, num = match.group(1), match.group(2)
        if num in allowed_digits:
            return match.group(0)
        return f"{prefix}[UNVERIFIED_NUMBER_REMOVED]"

    cleaned = _LONG_PHONE_RE.sub(_replace_long, text)
    cleaned = _SHORTCODE_CONTEXT_RE.sub(_replace_shortcode_ctx, cleaned)
    cleaned = _KNOWN_UNVERIFIED_SHORTCODES_RE.sub(
        lambda m: m.group(0) if m.group(0) in allowed_digits else "[UNVERIFIED_NUMBER_REMOVED]",
        cleaned,
    )
    return cleaned
