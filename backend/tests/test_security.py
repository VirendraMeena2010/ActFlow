from app.core.security import (
    build_security_headers,
    generate_csrf_token,
    is_allowed_origin,
    redact_secret,
    validate_csrf_token,
)


def test_production_security_headers_include_hsts() -> None:
    headers = build_security_headers("production")

    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Strict-Transport-Security"]


def test_development_security_headers_omit_hsts() -> None:
    assert "Strict-Transport-Security" not in build_security_headers("development")


def test_wildcard_origins_are_rejected() -> None:
    assert is_allowed_origin("http://localhost:5173", {"*"}) is False
    assert is_allowed_origin("http://localhost:5173", {"http://localhost:5173"}) is True


def test_csrf_tokens_are_validated() -> None:
    token = generate_csrf_token()

    assert validate_csrf_token(token, token)
    assert not validate_csrf_token(token, "different-token")
    assert not validate_csrf_token(token, "")


def test_secret_redaction() -> None:
    assert redact_secret("secret-token") == "[redacted]"
    assert redact_secret(None) == "[redacted]"
