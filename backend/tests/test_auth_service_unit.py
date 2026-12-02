import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from secrets import token_urlsafe
from threading import get_ident
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import jwt
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes import auth as auth_routes
from app.core import config
from app.core.config import Settings
from app.db.models import User
from app.schemas.auth import LoginRequest, RegisterRequest
from app.services import auth


@pytest.fixture
def token_settings(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    settings = SimpleNamespace(
        jwt_secret_key=token_urlsafe(48), jwt_algorithm="HS256", access_token_expire_minutes=60
    )
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    return settings


@pytest.fixture
def session() -> AsyncMock:
    session = AsyncMock(spec=AsyncSession)
    session.execute.return_value = Mock(scalar_one_or_none=Mock(return_value=None))
    return session


def active_user(**values: object) -> User:
    return User(
        **{
            "id": uuid4(),
            "email": "person@example.com",
            "display_name": "Person",
            "password_hash": "opaque",
            "token_version": 7,
            "status": "active",
            "deleted_at": None,
            **values,
        }
    )


@pytest.mark.parametrize(
    "password", ["x" * 11, "x" * 73, " " * 12, chr(233) * 37, chr(0xD800) * 12]
)
def test_registration_password_bounds_fail_safely(password: str) -> None:
    with pytest.raises(ValidationError):
        RegisterRequest(email="person@example.com", password=password, display_name="Person")


@pytest.mark.parametrize("password", ["", "x" * 73, chr(233) * 37, chr(0xD800)])
def test_login_password_bounds_fail_safely(password: str) -> None:
    with pytest.raises(ValidationError):
        LoginRequest(email="person@example.com", password=password)


def test_login_preserves_short_legacy_passwords_and_passwords_are_not_in_repr() -> None:
    request = LoginRequest(email="person@example.com", password="x")
    assert "password=" not in repr(request)
    registered = RegisterRequest(
        email="person@example.com", password="x" * 12, display_name="  Person  "
    )
    assert registered.display_name == "Person"
    assert "password=" not in repr(registered)


@pytest.mark.parametrize("display_name", [" ", "x" * 256])
def test_registration_display_name_is_bounded(display_name: str) -> None:
    with pytest.raises(ValidationError):
        RegisterRequest(email="person@example.com", password="x" * 12, display_name=display_name)


@pytest.mark.parametrize("request_type", [LoginRequest, RegisterRequest])
def test_credentials_reject_authority_fields(
    request_type: type[LoginRequest] | type[RegisterRequest],
) -> None:
    values = {"email": "person@example.com", "password": "x" * 12, "token_version": 100}
    if request_type is RegisterRequest:
        values["display_name"] = "Person"
    with pytest.raises(ValidationError):
        request_type.model_validate(values)


@pytest.mark.parametrize("password", ["x" * 72, chr(233) * 36])
def test_bcrypt_accepts_exact_byte_bound_without_truncation(password: str) -> None:
    hashed = auth.hash_password(password)
    assert auth.verify_password(password, hashed)
    assert not auth.verify_password(password + "x", hashed)


@pytest.mark.parametrize("password", ["", "x" * 73, chr(233) * 37, chr(0xD800)])
def test_bcrypt_invalid_inputs_do_not_escape(password: str) -> None:
    with pytest.raises(auth.AuthError):
        auth.hash_password(password)
    assert not auth.verify_password(password, "opaque")


@pytest.mark.parametrize("hashed", ["opaque", "", chr(233), None])
def test_corrupt_bcrypt_hashes_fail_authentication(hashed: str | None) -> None:
    assert not auth.verify_password("x" * 12, hashed)


def test_access_token_claims_and_compatibility_user_id(token_settings: SimpleNamespace) -> None:
    user_id = str(uuid4())
    token = auth.create_access_token(user_id, token_version=7)
    claims = auth.decode_access_token_claims(token)
    assert claims is not None
    assert claims["sub"] == user_id
    assert claims["token_version"] == 7
    assert claims["exp"] > claims["iat"]
    assert auth.decode_access_token(token) == user_id
    default_claims = auth.decode_access_token_claims(auth.create_access_token(user_id))
    assert default_claims is not None
    assert default_claims["token_version"] == 0


@pytest.mark.parametrize("missing", ["sub", "exp", "iat", "token_version"])
def test_tokens_require_every_security_claim(token_settings: SimpleNamespace, missing: str) -> None:
    now = int(datetime.now(UTC).timestamp())
    payload = {"sub": str(uuid4()), "exp": now + 600, "iat": now, "token_version": 0}
    del payload[missing]
    token = jwt.encode(payload, token_settings.jwt_secret_key, algorithm="HS256")
    claims = auth.decode_access_token_claims(token)
    assert claims is None


@pytest.mark.parametrize(
    "changes",
    [
        {"sub": "invalid"},
        {"sub": 1},
        {"sub": uuid4().hex},
        {"exp": True},
        {"exp": "invalid"},
        {"iat": True},
        {"iat": -1},
        {"token_version": True},
        {"token_version": -1},
        {"token_version": "0"},
        {"token_version": 1.5},
        {"token_version": 2**31},
    ],
)
def test_invalid_claim_types_and_identifiers_are_rejected(
    token_settings: SimpleNamespace, changes: dict[str, object]
) -> None:
    now = int(datetime.now(UTC).timestamp())
    payload = {"sub": str(uuid4()), "exp": now + 600, "iat": now, "token_version": 0, **changes}
    token = jwt.encode(payload, token_settings.jwt_secret_key, algorithm="HS256")
    claims = auth.decode_access_token_claims(token)
    assert claims is None


@pytest.mark.parametrize("kind", ["expired", "future", "reversed", "signature", "algorithm"])
def test_expiry_issuance_signature_and_algorithm_are_validated(
    token_settings: SimpleNamespace, kind: str
) -> None:
    now = int(datetime.now(UTC).timestamp())
    payload = {"sub": str(uuid4()), "exp": now + 600, "iat": now - 60, "token_version": 0}
    key, algorithm = token_settings.jwt_secret_key, "HS256"
    if kind == "expired":
        payload["exp"] = now - 1
    elif kind == "future":
        payload["iat"] = now + 60
    elif kind == "reversed":
        payload["exp"], payload["iat"] = now + 60, now + 120
    elif kind == "signature":
        key = token_urlsafe(48)
    else:
        algorithm = "HS384"
    token = jwt.encode(payload, key, algorithm=algorithm)
    claims = auth.decode_access_token_claims(token)
    assert claims is None


@pytest.mark.parametrize("token", ["", "invalid", "x" * 4097])
def test_malformed_or_oversized_tokens_fail_closed(
    token_settings: SimpleNamespace, token: str
) -> None:
    claims = auth.decode_access_token_claims(token)
    assert claims is None


@pytest.mark.parametrize("version", [-1, True, "0", 2**31])
def test_token_creation_rejects_invalid_versions(version: object) -> None:
    with pytest.raises(auth.AuthError):
        auth.create_access_token(str(uuid4()), token_version=version)


def test_token_creation_rejects_invalid_subject() -> None:
    with pytest.raises(auth.AuthError):
        auth.create_access_token("invalid")


def test_registration_hashing_is_offloaded_and_persisted_version_is_used(
    monkeypatch: pytest.MonkeyPatch, session: AsyncMock
) -> None:
    threads = []

    def hash_on_worker(password: str) -> str:
        threads.append(get_ident())
        return "opaque"

    monkeypatch.setattr(auth, "hash_password", hash_on_worker)
    user = asyncio.run(auth.register_user(session, "person@example.com", "x" * 12, "Person"))
    assert threads and all(thread != get_ident() for thread in threads)
    assert user.token_version == 0
    session.commit.assert_awaited_once()
    session.refresh.assert_awaited_once_with(user)


def test_concurrent_registration_integrity_conflict_rolls_back(
    monkeypatch: pytest.MonkeyPatch, session: AsyncMock
) -> None:
    monkeypatch.setattr(auth, "hash_password", lambda password: "opaque")
    session.commit.side_effect = IntegrityError(None, None, Exception("duplicate"))
    with pytest.raises(auth.AuthError) as raised:
        asyncio.run(auth.register_user(session, "person@example.com", "x" * 12, "Person"))
    assert raised.value.status_code == 409
    assert str(raised.value) == "email already registered"
    session.rollback.assert_awaited_once()
    session.refresh.assert_not_awaited()


def test_registration_precheck_conflict_does_not_hash(
    monkeypatch: pytest.MonkeyPatch, session: AsyncMock
) -> None:
    hashed = Mock()
    monkeypatch.setattr(auth, "hash_password", hashed)
    session.execute.return_value.scalar_one_or_none.return_value = active_user()
    with pytest.raises(auth.AuthError) as raised:
        asyncio.run(auth.register_user(session, "person@example.com", "x" * 12, "Person"))
    assert raised.value.status_code == 409
    hashed.assert_not_called()
    session.rollback.assert_awaited_once()


def test_direct_registration_validation_does_not_expose_inputs(session: AsyncMock) -> None:
    with pytest.raises(auth.AuthError) as raised:
        asyncio.run(auth.register_user(session, "person@example.com", "x", "Person"))
    assert str(raised.value) == "Invalid registration details."
    session.execute.assert_not_awaited()


@pytest.mark.parametrize("operation", ["register", "authenticate", "revoke"])
def test_auth_database_failures_are_normalized_and_rolled_back(
    session: AsyncMock, operation: str
) -> None:
    session.execute.side_effect = SQLAlchemyError("unavailable")
    session.scalar.side_effect = SQLAlchemyError("unavailable")
    with pytest.raises(auth.AuthError) as raised:
        if operation == "register":
            asyncio.run(auth.register_user(session, "person@example.com", "x" * 12, "Person"))
        elif operation == "authenticate":
            asyncio.run(auth.authenticate_user(session, "person@example.com", "x" * 12))
        else:
            asyncio.run(auth.revoke_access_tokens(session, uuid4()))
    assert raised.value.status_code == 503
    assert str(raised.value) == "Authentication is temporarily unavailable."
    session.rollback.assert_awaited_once()


@pytest.mark.parametrize(
    "status,deleted", [("active", False), ("inactive", False), ("active", True)]
)
def test_authentication_verification_is_offloaded_and_checks_user_lifecycle(
    monkeypatch: pytest.MonkeyPatch, session: AsyncMock, status: str, deleted: bool
) -> None:
    threads = []

    def verify_on_worker(password: str, hashed: str) -> bool:
        threads.append(get_ident())
        return True

    monkeypatch.setattr(auth, "verify_password", verify_on_worker)
    user = active_user(status=status, deleted_at=datetime.now(UTC) if deleted else None)
    session.execute.return_value.scalar_one_or_none.return_value = user
    result = asyncio.run(auth.authenticate_user(session, "person@example.com", "x" * 12))
    assert (result is user) == (status == "active" and not deleted)
    assert threads and all(thread != get_ident() for thread in threads)


def test_unknown_user_still_performs_offloaded_password_work(
    monkeypatch: pytest.MonkeyPatch, session: AsyncMock
) -> None:
    threads = []

    def dummy_on_worker() -> str:
        threads.append(get_ident())
        return "opaque"

    def verify_on_worker(password: str, hashed: str) -> bool:
        threads.append(get_ident())
        return False

    monkeypatch.setattr(auth, "_dummy_password_hash", dummy_on_worker)
    monkeypatch.setattr(auth, "verify_password", verify_on_worker)
    result = asyncio.run(auth.authenticate_user(session, "person@example.com", "x" * 12))
    assert result is None
    assert len(threads) == 2 and all(thread != get_ident() for thread in threads)


def test_logout_locks_and_refreshes_version_before_durable_increment(session: AsyncMock) -> None:
    user = active_user(token_version=7)
    session.scalar.return_value = user
    asyncio.run(auth.revoke_access_tokens(session, user.id))
    assert user.token_version == 8
    statement = session.scalar.call_args.args[0]
    assert "FOR UPDATE" in str(statement.compile(dialect=postgresql.dialect()))
    assert statement.get_execution_options()["populate_existing"] is True
    session.commit.assert_awaited_once()
    session.rollback.assert_not_awaited()


@pytest.mark.parametrize(
    "user", [None, active_user(status="inactive"), active_user(deleted_at=datetime.now(UTC))]
)
def test_logout_rejects_missing_or_inactive_identity(session: AsyncMock, user: User | None) -> None:
    session.scalar.return_value = user
    with pytest.raises(auth.AuthError) as raised:
        asyncio.run(auth.revoke_access_tokens(session, uuid4()))
    assert raised.value.status_code == 401
    session.commit.assert_not_awaited()
    session.rollback.assert_awaited_once()


@pytest.mark.parametrize("operation,limit", [("login", 10), ("register", 5)])
@pytest.mark.parametrize("rotate", ["client", "email"])
def test_auth_throttling_limits_both_identity_and_client(
    monkeypatch: pytest.MonkeyPatch, operation: str, limit: int, rotate: str
) -> None:
    monkeypatch.setattr(auth, "monotonic", lambda: 100.0)
    limiter = auth.AuthRateLimiter()
    for index in range(limit):
        client = str(index) if rotate == "client" else "client"
        email = f"person{index}@example.com" if rotate == "email" else "person@example.com"
        assert limiter.check(operation, client, email) is None
    assert limiter.check(operation, "client", "person@example.com") == 60


def test_auth_throttling_is_bounded_fails_closed_and_expires(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = [100.0]
    monkeypatch.setattr(auth, "monotonic", lambda: clock[0])
    limiter = auth.AuthRateLimiter(max_keys=4)
    assert limiter.check("login", "a", "a@example.com") is None
    assert limiter.check("login", "b", "b@example.com") is None
    assert limiter.check("login", "c", "c@example.com") == 60
    assert len(limiter._buckets) == 4
    clock[0] = 161.0
    assert limiter.check("login", "c", "c@example.com") is None
    assert len(limiter._buckets) == 2


def test_auth_throttling_serializes_concurrent_attempts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(auth, "monotonic", lambda: 100.0)
    limiter = auth.AuthRateLimiter()
    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(
            executor.map(
                lambda _: limiter.check("login", "client", "person@example.com"), range(20)
            )
        )
    assert results.count(None) == 10
    assert results.count(60) == 10


def auth_client(monkeypatch: pytest.MonkeyPatch, session: AsyncMock) -> TestClient:
    application = FastAPI()
    application.include_router(auth_routes.router)

    async def db_session():
        yield session

    application.dependency_overrides[auth_routes.get_db_session] = db_session
    monkeypatch.setattr(auth_routes, "auth_rate_limiter", auth.AuthRateLimiter())
    return TestClient(application)


@pytest.mark.parametrize("endpoint", ["login", "register"])
def test_login_and_register_issue_persisted_token_version(
    monkeypatch: pytest.MonkeyPatch,
    session: AsyncMock,
    token_settings: SimpleNamespace,
    endpoint: str,
) -> None:
    user = active_user(token_version=9)
    monkeypatch.setattr(auth_routes, "authenticate_user", AsyncMock(return_value=user))
    monkeypatch.setattr(auth_routes, "register_user", AsyncMock(return_value=user))
    with auth_client(monkeypatch, session) as client:
        payload = {"email": user.email, "password": "x" * 12}
        if endpoint == "register":
            payload["display_name"] = user.display_name
        response = client.post(f"/auth/{endpoint}", json=payload)
    assert response.status_code == (201 if endpoint == "register" else 200)
    claims = auth.decode_access_token_claims(response.json()["access_token"])
    assert claims is not None and claims["token_version"] == 9


def test_logout_endpoint_requires_authentication(
    monkeypatch: pytest.MonkeyPatch, session: AsyncMock
) -> None:
    with auth_client(monkeypatch, session) as client:
        response = client.post("/auth/logout")
    assert response.status_code == 401
    session.scalar.assert_not_awaited()
    session.execute.assert_not_awaited()


def test_logout_endpoint_revokes_the_locked_user_version(
    monkeypatch: pytest.MonkeyPatch, session: AsyncMock
) -> None:
    current = active_user(token_version=1)
    locked = active_user(id=current.id, token_version=7)
    session.scalar.return_value = locked
    client = auth_client(monkeypatch, session)
    client.app.dependency_overrides[auth_routes.get_current_user] = lambda: current
    with client:
        response = client.post("/auth/logout")
    assert response.status_code == 204
    assert locked.token_version == 8


def test_logout_revokes_existing_bearer_tokens_on_protected_requests(
    monkeypatch: pytest.MonkeyPatch, session: AsyncMock, token_settings: SimpleNamespace
) -> None:
    user = active_user(token_version=2)
    session.execute.return_value.scalar_one_or_none.return_value = user
    session.scalar.return_value = user
    token = auth.create_access_token(str(user.id), token_version=2)
    headers = {"Authorization": f"Bearer {token}"}
    with auth_client(monkeypatch, session) as client:
        response = client.get("/auth/me", headers=headers)
        assert response.status_code == 200
        response = client.post("/auth/logout", headers=headers)
        assert response.status_code == 204
        response = client.get("/auth/me", headers=headers)
        assert response.status_code == 401
        replacement = auth.create_access_token(str(user.id), token_version=user.token_version)
        response = client.get("/auth/me", headers={"Authorization": f"Bearer {replacement}"})
        assert response.status_code == 200
    assert user.token_version == 3


def test_auth_endpoint_throttling_returns_retry_after(
    monkeypatch: pytest.MonkeyPatch, session: AsyncMock
) -> None:
    monkeypatch.setattr(auth_routes, "authenticate_user", AsyncMock(return_value=None))
    with auth_client(monkeypatch, session) as client:
        for _ in range(10):
            response = client.post(
                "/auth/login", json={"email": "person@example.com", "password": "x"}
            )
            assert response.status_code == 401
        response = client.post("/auth/login", json={"email": "person@example.com", "password": "x"})
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) >= 1


def test_configuration_defaults_do_not_contain_deployed_credentials() -> None:
    for field in (
        "llm_openai_api_key",
        "llm_openai_base_url",
        "google_client_secret",
        "integration_encryption_key",
    ):
        assert Settings.model_fields[field].default is None
        assert Settings.model_fields[field].repr is False
    for field in ("database_url", "redis_url", "jwt_secret_key"):
        assert Settings.model_fields[field].repr is False
    assert Settings.model_fields["redis_url"].default == ""


def test_disabled_redis_is_optional_and_enabled_redis_requires_configuration() -> None:
    values = {
        "_env_file": None,
        "database_url": "postgresql+asyncpg://localhost/offline",
        "jwt_secret_key": token_urlsafe(48),
        "redis_url": "",
        "redis_enabled": False,
    }
    assert Settings(**values).redis_url == ""
    with pytest.raises(ValidationError):
        Settings(**{**values, "redis_enabled": True})


def test_disabled_dotenv_switch_reaches_settings_without_file_access(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    constructor = Mock(return_value=object())
    monkeypatch.setenv("ACTFLOW_ENV_FILE_DISABLED", "1")
    monkeypatch.setattr(config, "Settings", constructor)
    config.get_settings.cache_clear()
    try:
        config.get_settings()
        constructor.assert_called_once_with(_env_file=None)
    finally:
        config.get_settings.cache_clear()
