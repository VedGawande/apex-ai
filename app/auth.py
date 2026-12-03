"""Signed session cookie authentication for the admin dashboard."""

import hmac
from fastapi import HTTPException, Request, status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.config import Settings

SESSION_COOKIE_NAME = "admin_session"
SESSION_MAX_AGE_SECONDS = 60 * 60 * 12  # 12 hours


def _get_serializer(secret_key: str) -> URLSafeTimedSerializer:
    """Create a timed serializer bound to the application secret key."""
    return URLSafeTimedSerializer(secret_key, salt="admin-dashboard-auth")


def create_session_token(secret_key: str) -> str:
    """Sign an authenticated admin session payload."""
    serializer = _get_serializer(secret_key)
    return serializer.dumps({"role": "admin"})


def verify_session_token(token: str, secret_key: str) -> bool:
    """Verify signature and expiration of an admin session cookie."""
    if not token:
        return False
    serializer = _get_serializer(secret_key)
    try:
        payload = serializer.loads(token, max_age=SESSION_MAX_AGE_SECONDS)
    except (BadSignature, SignatureExpired):
        return False
    return isinstance(payload, dict) and payload.get("role") == "admin"


def verify_admin_password(candidate: str, expected: str) -> bool:
    """Compare supplied password against ADMIN_PASSWORD in constant time."""
    if not expected:
        return False
    return hmac.compare_digest(candidate.encode("utf-8"), expected.encode("utf-8"))


def is_admin_authenticated(request: Request, settings: Settings) -> bool:
    """Return True when the incoming request carries a valid admin cookie."""
    token = request.cookies.get(SESSION_COOKIE_NAME, "")
    return verify_session_token(token, settings.secret_key)


def require_admin_api(request: Request) -> None:
    """FastAPI dependency protecting all /api/admin/* endpoints."""
    settings: Settings = request.app.state.settings
    if not is_admin_authenticated(request, settings):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Admin authentication required.",
        )
