import asyncio
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from hashlib import sha256
from math import ceil
from secrets import token_urlsafe
from threading import Lock
from time import monotonic
from typing import TypedDict
from uuid import UUID

import bcrypt
import jwt
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import User
from app.schemas.auth import RegisterRequest


class AuthError(ValueError):
    def __init__(self, message: str, *, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


class AccessTokenClaims(TypedDict):
    sub: str
    exp: int
    iat: int
    token_version: int


def hash_password(password: str) -> str:
    try:
        encoded = password.encode("utf-8")
    except (AttributeError, UnicodeError):
        raise AuthError("Password must be valid UTF-8.") from None
    if not 1 <= len(encoded) <= 72:
        raise AuthError("Password must contain between 1 and 72 UTF-8 bytes.")
    return bcrypt.hashpw(encoded, bcrypt.gensalt()).decode("ascii")


def verify_password(password: str, hashed: str) -> bool:
    try:
        encoded = password.encode("utf-8")
        if not 1 <= len(encoded) <= 72:
            return False
        return bcrypt.checkpw(encoded, hashed.encode("ascii"))
    except (AttributeError, TypeError, ValueError, UnicodeError):
        return False


@lru_cache(maxsize=1)
def _dummy_password_hash() -> str:
    return hash_password(token_urlsafe(32))


def create_access_token(user_id: str, *, token_version: int = 0) -> str:
    try:
        subject = str(UUID(user_id))
    except (AttributeError, TypeError, ValueError):
        raise AuthError("Token subject must be a valid user identifier.") from None
    if type(token_version) is not int or not 0 <= token_version <= 2**31 - 1:
        raise AuthError("Token version must be a nonnegative integer.")
    settings = get_settings()
    issued_at = datetime.now(UTC)
    payload: AccessTokenClaims = {
        "sub": subject,
        "iat": int(issued_at.timestamp()),
        "exp": int(
            (issued_at + timedelta(minutes=settings.access_token_expire_minutes)).timestamp()
        ),
        "token_version": token_version,
    }
    return jwt.encode(dict(payload), settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token_claims(token: str) -> AccessTokenClaims | None:
    if not isinstance(token, str) or not token or len(token) > 4096:
        return None
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["exp", "iat", "sub", "token_version"]},
        )
        subject = payload["sub"]
        if not isinstance(subject, str) or str(UUID(subject)) != subject:
            return None
        if any(type(payload[key]) is not int for key in ("exp", "iat", "token_version")):
            return None
        if payload["iat"] < 0 or payload["exp"] <= payload["iat"]:
            return None
        if not 0 <= payload["token_version"] <= 2**31 - 1:
            return None
        return {
            "sub": subject,
            "exp": payload["exp"],
            "iat": payload["iat"],
            "token_version": payload["token_version"],
        }
    except (jwt.PyJWTError, TypeError, ValueError, OverflowError):
        return None


def decode_access_token(token: str) -> str | None:
    claims = decode_access_token_claims(token)
    return claims["sub"] if claims is not None else None


async def register_user(
    session: AsyncSession, email: str, password: str, display_name: str
) -> User:
    try:
        request = RegisterRequest(email=email, password=password, display_name=display_name)
    except ValidationError:
        raise AuthError("Invalid registration details.") from None
    try:
        existing = await session.execute(select(User).where(User.email == request.email))
        if existing.scalar_one_or_none() is not None:
            raise AuthError("email already registered", status_code=409)
        user = User(
            email=str(request.email),
            password_hash=await asyncio.to_thread(hash_password, request.password),
            display_name=request.display_name,
            token_version=0,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)
        return user
    except IntegrityError:
        await session.rollback()
        raise AuthError("email already registered", status_code=409) from None
    except SQLAlchemyError:
        await session.rollback()
        raise AuthError("Authentication is temporarily unavailable.", status_code=503) from None
    except BaseException:
        await session.rollback()
        raise


async def authenticate_user(session: AsyncSession, email: str, password: str) -> User | None:
    try:
        result = await session.execute(select(User).where(User.email == email))
        user = result.scalar_one_or_none()
    except SQLAlchemyError:
        await session.rollback()
        raise AuthError("Authentication is temporarily unavailable.", status_code=503) from None
    hashed = (
        user.password_hash if user is not None else await asyncio.to_thread(_dummy_password_hash)
    )
    verified = await asyncio.to_thread(verify_password, password, hashed)
    if user is None or not verified or user.status != "active" or user.deleted_at is not None:
        return None
    return user


async def revoke_access_tokens(session: AsyncSession, user_id: UUID) -> None:
    try:
        user = await session.scalar(
            select(User)
            .where(User.id == user_id, User.status == "active", User.deleted_at.is_(None))
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if user is None or user.status != "active" or user.deleted_at is not None:
            raise AuthError("invalid credentials", status_code=401)
        if type(user.token_version) is not int or not 0 <= user.token_version < 2**31 - 1:
            raise AuthError("Authentication is temporarily unavailable.", status_code=503)
        user.token_version += 1
        await session.commit()
    except SQLAlchemyError:
        await session.rollback()
        raise AuthError("Authentication is temporarily unavailable.", status_code=503) from None
    except BaseException:
        await session.rollback()
        raise


async def change_password(
    session: AsyncSession, user_id: UUID, current_password: str, new_password: str
) -> User:
    try:
        user = await session.scalar(
            select(User)
            .where(User.id == user_id, User.status == "active", User.deleted_at.is_(None))
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if user is None:
            raise AuthError("invalid credentials", status_code=401)
        verified = await asyncio.to_thread(verify_password, current_password, user.password_hash)
        if not verified:
            raise AuthError("current password is incorrect", status_code=400)
        try:
            encoded_new = new_password.encode("utf-8")
        except (AttributeError, UnicodeError):
            raise AuthError("Password must be valid UTF-8.") from None
        if not 1 <= len(encoded_new) <= 72:
            raise AuthError("Password must contain between 1 and 72 UTF-8 bytes.")
        if not new_password.strip():
            raise AuthError("Password must not be blank.")
        user.password_hash = await asyncio.to_thread(hash_password, new_password)
        user.must_change_password = False
        if type(user.token_version) is not int or not 0 <= user.token_version < 2**31 - 1:
            raise AuthError("Authentication is temporarily unavailable.", status_code=503)
        user.token_version += 1
        await session.commit()
        await session.refresh(user)
        return user
    except SQLAlchemyError:
        await session.rollback()
        raise AuthError("Authentication is temporarily unavailable.", status_code=503) from None
    except BaseException:
        await session.rollback()
        raise


class AuthRateLimiter:
    """Bounded per-process protection; multi-worker deployments need a shared edge limit."""

    def __init__(self, *, max_keys: int = 4096):
        self.max_keys = max_keys
        self._buckets: dict[tuple[str, str], tuple[float, int]] = {}
        self._lock = Lock()

    def check(self, operation: str, client_host: str, email: str) -> int | None:
        now = monotonic()
        limit = 5 if operation == "register" else 10
        keys = [
            ("client", sha256(client_host.encode("utf-8")).hexdigest()),
            ("email", sha256(email.casefold().encode("utf-8")).hexdigest()),
        ]
        keys = [(f"{operation}:{kind}", digest) for kind, digest in keys]
        with self._lock:
            blocked_until = now
            for key in keys:
                expires, count = self._buckets.get(key, (now, 0))
                if expires > now and count >= limit:
                    blocked_until = max(blocked_until, expires)
            if blocked_until > now:
                return max(1, ceil(blocked_until - now))
            missing = sum(key not in self._buckets for key in keys)
            if len(self._buckets) + missing > self.max_keys:
                self._buckets = {
                    key: bucket for key, bucket in self._buckets.items() if bucket[0] > now
                }
                missing = sum(key not in self._buckets for key in keys)
                if len(self._buckets) + missing > self.max_keys:
                    return 60
            for key in keys:
                expires, count = self._buckets.get(key, (now + 60, 0))
                if expires <= now:
                    expires, count = now + 60, 0
                self._buckets[key] = (expires, count + 1)
        return None
