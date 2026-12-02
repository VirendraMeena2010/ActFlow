"""Tests for Google OAuth flow."""

import pytest
from cryptography.fernet import Fernet

from app.core.config import get_settings
from app.integrations.google_oauth import build_authorization_url, exchange_code_for_tokens

# Test-only Fernet key: Google OAuth configuration is rejected unless token
# encryption is configured, because tokens must never be stored in plaintext.
TEST_FERNET_KEY = Fernet.generate_key().decode()


@pytest.fixture(autouse=True)
def _reset_settings_cache():
    """Keep monkeypatched provider settings from leaking between tests."""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_build_authorization_url_requires_client_creds(monkeypatch):
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET", raising=False)
    from app.core.config import get_settings

    get_settings.cache_clear()
    with pytest.raises(ValueError, match="Google OAuth client ID and secret are required"):
        build_authorization_url("https://example.com/callback", state="test-state")


def test_build_authorization_url_returns_valid_url(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-client-id.apps.googleusercontent.com")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "test-client-secret")
    monkeypatch.setenv("INTEGRATION_ENCRYPTION_KEY", TEST_FERNET_KEY)
    get_settings.cache_clear()
    result = build_authorization_url("https://example.com/callback", state="test-state-123")
    assert result.state == "test-state-123"
    assert "accounts.google.com" in result.authorization_url
    assert "test-client-id" in result.authorization_url
    assert "test-state-123" in result.authorization_url
    assert "gmail.readonly" in result.authorization_url
    assert "calendar.readonly" in result.authorization_url


def test_exchange_code_requires_client_creds(monkeypatch):
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET", raising=False)
    from app.core.config import get_settings

    get_settings.cache_clear()
    with pytest.raises(ValueError, match="Google OAuth client ID and secret are required"):
        exchange_code_for_tokens("test-code", "https://example.com/callback", state="test-state")
