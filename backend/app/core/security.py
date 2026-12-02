"""Provider-neutral security helpers for the ActFlow backend.

Authentication and session validation remain dependent on the identity provider
selected for the application. This module contains security primitives that are
safe to use independently of that decision.
"""

import hashlib
import hmac
import secrets


def build_security_headers(environment: str) -> dict[str, str]:
    """Return response headers that reduce common browser attack surfaces."""
    headers = {
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "strict-origin-when-cross-origin",
        "Content-Security-Policy": (
            "default-src 'self'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'"
        ),
    }

    if environment == "production":
        headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

    return headers


def is_allowed_origin(origin: str, allowed_origins: set[str]) -> bool:
    """Check an origin against an explicit allow-list.

    Wildcard origins are intentionally not accepted because ActFlow uses
    credentialed browser requests.
    """
    return origin != "*" and origin in allowed_origins and "*" not in allowed_origins


def generate_csrf_token() -> str:
    """Generate a high-entropy token for cookie-authenticated browser flows."""
    return secrets.token_urlsafe(32)


def validate_csrf_token(expected: str, supplied: str) -> bool:
    """Compare CSRF tokens without leaking timing information."""
    if not expected or not supplied:
        return False

    expected_digest = hashlib.sha256(expected.encode("utf-8")).digest()
    supplied_digest = hashlib.sha256(supplied.encode("utf-8")).digest()
    return hmac.compare_digest(expected_digest, supplied_digest)


def redact_secret(value: str | None) -> str:
    """Return a fully redacted representation for logs and diagnostics."""
    return "[redacted]"
