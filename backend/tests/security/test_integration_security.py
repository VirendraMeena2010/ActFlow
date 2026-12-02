"""Tests for integration token encryption/decryption."""

import pytest
from cryptography.fernet import Fernet

from app.integrations.security import (
    IntegrationTokenError,
    decrypt_token,
    derive_fernet,
    encrypt_token,
)


def test_derive_fernet_with_valid_key():
    key = Fernet.generate_key().decode()
    fernet = derive_fernet(key)
    assert fernet is not None


def test_derive_fernet_with_empty_key_raises():
    with pytest.raises(ValueError, match="Integration encryption key is required"):
        derive_fernet("")


def test_derive_fernet_with_invalid_key_raises():
    with pytest.raises(ValueError, match="valid Fernet key"):
        derive_fernet("not-a-valid-key")


def test_encrypt_decrypt_round_trip():
    key = Fernet.generate_key().decode()
    fernet = derive_fernet(key)
    plaintext = "my-secret-access-token"
    encrypted = encrypt_token(fernet, plaintext)
    assert encrypted != plaintext
    decrypted = decrypt_token(fernet, encrypted)
    assert decrypted == plaintext


def test_decrypt_invalid_token_raises():
    key = Fernet.generate_key().decode()
    fernet = derive_fernet(key)
    with pytest.raises(IntegrationTokenError, match="cannot be decrypted"):
        decrypt_token(fernet, "invalid-token-data")
