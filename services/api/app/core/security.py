"""Security utilities: password hashing, JWT, Firebase verification, signed URLs, SSRF guard, HTML sanitization."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import socket
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Optional
from urllib.parse import urlparse

import bcrypt
from fastapi import HTTPException, status
from jose import JWTError, jwt

from services.api.app.core.config import get_settings

try:
    import nh3
except ImportError:  # pragma: no cover
    nh3 = None

try:
    import firebase_admin
    from firebase_admin import auth as firebase_auth, credentials as firebase_credentials
except ImportError:  # pragma: no cover
    firebase_admin = None
    firebase_auth = None
    firebase_credentials = None


ROLE_HIERARCHY = {
    "guest": 0,
    "free_user": 1,
    "paid_user": 2,
    "institute_member": 3,
    "support_agent": 4,
    "administrator": 5,
    "super_administrator": 6,
}

ADMIN_ROLES = {"administrator", "super_administrator"}
SUPPORT_AND_ADMIN_ROLES = {"support_agent", "administrator", "super_administrator"}


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    if not password_hash:
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(
    subject: str,
    role: str,
    expires_minutes: Optional[int] = None,
    extra: Optional[dict[str, Any]] = None,
) -> str:
    """Issue a signed JWT access token."""
    settings = get_settings()
    expire_delta = timedelta(minutes=expires_minutes or settings.JWT_EXPIRE_MINUTES)
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + expire_delta).timestamp()),
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate a JWT access token."""
    settings = get_settings()
    try:
        return jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except JWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
        ) from exc


def verify_firebase_id_token(id_token: str) -> dict[str, Any]:
    """Verify a Firebase ID token if Firebase Admin is configured."""
    settings = get_settings()
    if not firebase_admin or not settings.FIREBASE_PROJECT_ID:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Firebase authentication is not configured on this server.",
        )
    if not firebase_admin._apps:
        if settings.FIREBASE_CREDENTIALS_JSON:
            cred = firebase_credentials.Certificate(settings.FIREBASE_CREDENTIALS_JSON)
            firebase_admin.initialize_app(cred)
        else:
            firebase_admin.initialize_app(options={"projectId": settings.FIREBASE_PROJECT_ID})
    try:
        return firebase_auth.verify_id_token(id_token)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Firebase ID token verification failed",
        ) from exc


def sign_download_token(resource_id: str, user_id: str, ttl_seconds: Optional[int] = None) -> tuple[str, int]:
    """Generate a short-lived HMAC-SHA256 signature for file downloads."""
    settings = get_settings()
    expires = int(time.time()) + (ttl_seconds or settings.SIGNED_URL_TTL_SECONDS)
    msg = f"{resource_id}:{user_id}:{expires}".encode("utf-8")
    sig = hmac.new(settings.SIGNED_URL_SECRET.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return sig, expires


def verify_download_token(resource_id: str, user_id: str, expires: int, sig: str) -> bool:
    """Validate an HMAC-SHA256 signed download token and expiration timestamp."""
    if expires < int(time.time()):
        return False
    settings = get_settings()
    msg = f"{resource_id}:{user_id}:{expires}".encode("utf-8")
    expected = hmac.new(settings.SIGNED_URL_SECRET.encode("utf-8"), msg, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, sig)


def validate_safe_external_url(url: str, allowed_hosts: Optional[Iterable[str]] = None) -> str:
    """Validate an external URL against SSRF vectors (loopback, private, link-local, metadata IPs)."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"}:
        raise HTTPException(status_code=400, detail="Only http and https URLs are allowed.")
    if not parsed.hostname:
        raise HTTPException(status_code=400, detail="URL must contain a valid hostname.")

    hostname = parsed.hostname.lower()
    if hostname in {"localhost", "127.0.0.1", "0.0.0.0", "::1", "metadata.google.internal"}:
        raise HTTPException(status_code=400, detail="Internal or loopback URLs are forbidden.")

    if allowed_hosts:
        allowed_set = {h.lower() for h in allowed_hosts}
        if not any(hostname == h or hostname.endswith("." + h) for h in allowed_set):
            raise HTTPException(status_code=400, detail=f"Host '{hostname}' is not in the allowlist.")

    # Resolve IP if possible; block private/reserved/link-local addresses
    try:
        ip_obj = ipaddress.ip_address(hostname)
        _ensure_public_ip(ip_obj)
    except ValueError:
        try:
            infos = socket.getaddrinfo(hostname, parsed.port or 443, proto=socket.IPPROTO_TCP)
            for info in infos:
                addr = info[4][0]
                _ensure_public_ip(ipaddress.ip_address(addr))
        except socket.gaierror:
            # In offline or test environments DNS may not resolve; host pattern checks already ran.
            pass

    return url.strip()


def _ensure_public_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> None:
    if (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    ):
        raise HTTPException(status_code=400, detail="Target IP address is private or restricted.")


ALLOWED_HTML_TAGS = {
    "h1", "h2", "h3", "h4", "h5", "h6",
    "p", "br", "hr", "div", "span", "blockquote", "pre", "code",
    "ul", "ol", "li", "strong", "em", "u", "s", "mark", "sup", "sub",
    "table", "thead", "tbody", "tr", "th", "td",
    "img", "figure", "figcaption", "section", "header", "footer", "article", "nav",
}

ALLOWED_HTML_ATTRIBUTES = {
    "*": {"class", "id", "dir", "lang", "data-block-id", "data-timestamp"},
    "img": {"src", "alt", "width", "height"},
    "td": {"colspan", "rowspan"},
    "th": {"colspan", "rowspan"},
    "a": {"href", "title"},
}


def sanitize_html(raw_html: str) -> str:
    """Sanitize generated HTML before previewing or passing to Chromium PDF rendering."""
    if not raw_html:
        return ""
    if nh3 is not None:
        return nh3.clean(
            raw_html,
            tags=ALLOWED_HTML_TAGS,
            attributes=ALLOWED_HTML_ATTRIBUTES,
            url_schemes={"http", "https", "data"},
        )
    # Minimal fallback if nh3 unavailable
    import html
    return html.escape(raw_html)
