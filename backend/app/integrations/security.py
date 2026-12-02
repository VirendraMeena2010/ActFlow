"""Encryption helpers for integration OAuth tokens.

Uses Fernet symmetric encryption (AES-128 in CBC mode with HMAC-SHA256)
from the cryptography library to encrypt access and refresh tokens at rest.
The encryption key must be 32 url-safe base64-encoded bytes.
"""

from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken


def derive_fernet(key: str) -> Fernet:
    """Build a Fernet instance from a base64-encoded 32-byte key.

    Raises ValueError if the key is missing or invalid.
    """
    if not key:
        raise ValueError("Integration encryption key is required for token storage.")
    try:
        return Fernet(key.encode("utf-8"))
    except (ValueError, TypeError) as exc:
        raise ValueError("Integration encryption key must be a valid Fernet key.") from exc


def encrypt_token(f: Fernet, plaintext: str) -> str:
    """Encrypt a token string and return the base64-encoded ciphertext."""
    return f.encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_token(f: Fernet, ciphertext: str) -> str:
    """Decrypt a base64-encoded ciphertext back to the plaintext token.

    Raises IntegrationTokenError if the ciphertext cannot be decrypted.
    """
    try:
        return f.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        raise IntegrationTokenError("Stored token cannot be decrypted.") from exc


class IntegrationTokenError(RuntimeError):
    """Raised when an integration token cannot be encrypted or decrypted."""
