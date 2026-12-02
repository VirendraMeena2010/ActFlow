"""Google OAuth 2.0 authorization flow for Gmail and Calendar integration.

Generates authorization URLs, validates state parameters, and exchanges
authorization codes for access/refresh tokens.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC
from secrets import token_urlsafe

from google_auth_oauthlib.flow import Flow
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.infrastructure.redis import RedisClient

# Read scopes power email/calendar intelligence and are always requested.
# Write scopes are requested only when GOOGLE_WRITE_SCOPES_ENABLED is on, and
# even then they are exercised only after an explicit, parameter-bound user
# approval through the controlled action lifecycle. An account that granted
# only read scopes still works for reads; any write attempt fails closed with
# ``reauthorization_required`` or ``insufficient_permission``.
GMAIL_READ_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
CALENDAR_READ_SCOPE = "https://www.googleapis.com/auth/calendar.readonly"

GOOGLE_READ_SCOPES: list[str] = [
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    GMAIL_READ_SCOPE,
    CALENDAR_READ_SCOPE,
]

GOOGLE_WRITE_SCOPES: list[str] = [
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/calendar.events",
]

# Every scope ActFlow understands. Used to validate scopes granted by Google;
# it is not necessarily the set requested during consent.
GOOGLE_SCOPES: list[str] = [*GOOGLE_READ_SCOPES, *GOOGLE_WRITE_SCOPES]


def requested_scopes(*, include_write: bool) -> list[str]:
    """Return the consent scopes for the current deployment policy."""
    if include_write:
        return [*GOOGLE_READ_SCOPES, *GOOGLE_WRITE_SCOPES]
    return list(GOOGLE_READ_SCOPES)

# OAuth state TTL: 10 minutes.
OAUTH_STATE_TTL_SECONDS = 600


class OAuthAuthorizeUrl(BaseModel):
    authorization_url: str = Field(..., description="Google OAuth consent URL")
    state: str = Field(..., description="Opaque CSRF protection token")


class OAuthCallbackResult(BaseModel):
    code: str
    state: str


def generate_oauth_state() -> str:
    """Generate a cryptographically random OAuth state token for CSRF protection."""
    return token_urlsafe(32)


def build_authorization_url(
    redirect_uri: str, *, state: str, access_type: str = "offline", prompt: str = "consent"
) -> OAuthAuthorizeUrl:
    """Build a Google OAuth authorization URL with CSRF state validation."""
    settings = get_settings()
    if not settings.google_client_id or not settings.google_client_secret:
        raise ValueError(
            "Google OAuth client ID and secret are required. Set GOOGLE_CLIENT_ID and "
            "GOOGLE_CLIENT_SECRET environment variables."
        )

    flow = Flow.from_client_config(
        {
            "web": {
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "auth_uri": "https://accounts.google.com/o/oauth2/v2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "redirect_uris": [redirect_uri],
            }
        },
        scopes=requested_scopes(include_write=bool(settings.google_write_scopes_enabled)),
        redirect_uri=redirect_uri,
    )
    auth_url, _ = flow.authorization_url(
        access_type=access_type,
        include_granted_scopes="false",
        state=state,
        prompt=prompt,
    )
    return OAuthAuthorizeUrl(authorization_url=auth_url, state=state)


def exchange_code_for_tokens(code: str, redirect_uri: str, *, state: str) -> dict[str, object]:
    """Exchange an authorization code for Google OAuth tokens.

    Returns a dict with access_token, refresh_token (optional), expires_at,
    scope, and token_type.

    Note: State validation is performed by the caller (service layer) before
    this function is invoked, to ensure CSRF protection and replay prevention.
    """
    settings = get_settings()
    if not settings.google_client_id or not settings.google_client_secret:
        raise ValueError(
            "Google OAuth client ID and secret are required. Set GOOGLE_CLIENT_ID and "
            "GOOGLE_CLIENT_SECRET environment variables."
        )

    flow = Flow.from_client_config(
        {
            "web": {
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "auth_uri": "https://accounts.google.com/o/oauth2/v2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "redirect_uris": [redirect_uri],
            }
        },
        scopes=requested_scopes(include_write=bool(settings.google_write_scopes_enabled)),
        redirect_uri=redirect_uri,
        state=state,
    )
    flow.fetch_token(code=code, timeout=15)
    credentials = flow.credentials
    expiry = credentials.expiry
    if expiry is not None:
        expiry = expiry.replace(tzinfo=UTC) if expiry.tzinfo is None else expiry.astimezone(UTC)
    granted = credentials.granted_scopes
    if granted is None:
        scope = flow.oauth2session.token.get("scope", "")
        granted = scope.split() if isinstance(scope, str) else list(scope or [])
    return {
        "access_token": credentials.token,
        "refresh_token": credentials.refresh_token,
        "expires_at": expiry,
        "scope": list(granted),
        "token_type": "Bearer",
    }


def _state_binding(user_id: str, organization_id: str, redirect_uri: str) -> str:
    return json.dumps(
        {"user_id": user_id, "organization_id": organization_id, "redirect_uri": redirect_uri},
        sort_keys=True,
        separators=(",", ":"),
    )


def _state_key(user_id: str, organization_id: str, state: str) -> str:
    return f"oauth_state:{user_id}:{organization_id}:{hashlib.sha256(state.encode()).hexdigest()}"


async def store_oauth_state(
    redis: RedisClient, user_id: str, state: str, *, organization_id: str, redirect_uri: str
) -> None:
    """Store an OAuth state token in Redis with TTL for CSRF validation.

    The state is namespaced per user and expires after OAUTH_STATE_TTL_SECONDS.
    """
    key = _state_key(user_id, organization_id, state)
    await redis.set(
        "infrastructure",
        key,
        _state_binding(user_id, organization_id, redirect_uri),
        ttl=OAUTH_STATE_TTL_SECONDS,
        serialize=False,
    )


async def consume_oauth_state(
    redis: RedisClient, user_id: str, state: str, *, organization_id: str, redirect_uri: str
) -> bool:
    """Verify and consume an OAuth state token atomically.

    Returns True if the state matched and was consumed (deleted).
    Returns False if the state did not match or was already consumed (replay protection).

    Uses a Redis Lua script so check+delete is atomic under concurrent callbacks.
    """
    key = _state_key(user_id, organization_id, state)
    full_key = redis._make_key("infrastructure", key)
    # Atomic compare-and-delete: only the matching state is removed.
    script = (
        "local v = redis.call('GET', KEYS[1]); "
        "if v == ARGV[1] then redis.call('DEL', KEYS[1]); return 1 end; "
        "return 0"
    )
    try:
        result = await redis.client.execute_command(  # type: ignore[no-untyped-call]
            "EVAL", script, 1, full_key, _state_binding(user_id, organization_id, redirect_uri)
        )
    except Exception:
        return False
    return type(result) is int and int(result) == 1
