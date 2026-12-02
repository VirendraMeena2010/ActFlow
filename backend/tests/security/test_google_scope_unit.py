"""Google contract tests with fake nonce storage, sessions and SDK transport only."""

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient
from google.auth.exceptions import RefreshError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes.integrations import integration_service, router
from app.core.config import get_settings
from app.db.models import CalendarSyncState, GoogleIntegration, Organization, OrganizationMembership
from app.db.models.audit_event import AuditEvent
from app.integrations import google_oauth
from app.integrations import service as module
from app.integrations.google_oauth import (
    consume_oauth_state,
    generate_oauth_state,
    store_oauth_state,
)
from app.integrations.security import decrypt_token, encrypt_token
from app.integrations.service import IntegrationError, IntegrationService

# Test-only Fernet key. Google OAuth configuration is rejected unless token
# encryption is configured, so these contract tests must supply a valid key.
TEST_FERNET_KEY = Fernet.generate_key().decode()

REDIRECT = "http://localhost:5173/integrations/google/callback"


@pytest.fixture(autouse=True)
def _reset_settings_cache():
    """Keep monkeypatched provider settings from leaking between tests."""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def scalar(value):
    result = MagicMock()
    result.scalar_one_or_none.return_value = value
    return result


class NonceStore:
    def __init__(self):
        self.values = {}
        self.ttls = []
        self.lock = asyncio.Lock()
        self.client = SimpleNamespace(execute_command=self.execute)

    def _make_key(self, namespace, key):
        return namespace + ":" + key

    async def set(self, namespace, key, value, *, ttl, serialize):
        self.values[self._make_key(namespace, key)] = value
        self.ttls.append(ttl)

    async def execute(self, command, script, count, key, expected):
        assert command == "EVAL" and count == 1
        async with self.lock:
            if self.values.get(key) == expected:
                del self.values[key]
                return 1
        return 0


def setup(connected=True):
    org, user = uuid4(), uuid4()
    organization = Organization(
        id=org, name="Organization", slug="organization", status="active", deleted_at=None
    )
    member = OrganizationMembership(
        id=uuid4(),
        organization_id=org,
        user_id=user,
        role="admin",
        status="active",
        deleted_at=None,
    )
    authorization = MagicMock()
    authorization.one_or_none.return_value = (organization, member)
    session = MagicMock(spec=AsyncSession)
    session.commit, session.flush, session.rollback, session.refresh = (
        AsyncMock() for _ in range(4)
    )
    service = IntegrationService(session, user, redis=NonceStore())
    service._fernet = Fernet(Fernet.generate_key())
    integration = None
    if connected:
        integration = GoogleIntegration(
            id=uuid4(),
            organization_id=org,
            user_id=user,
            google_subject="subject",
            google_email="person@example.com",
            access_token_encrypted=encrypt_token(service.fernet, "isolated-access"),
            refresh_token_encrypted=encrypt_token(service.fernet, "isolated-refresh"),
            token_expires_at=datetime.now(UTC) + timedelta(hours=1),
            scopes=list(google_oauth.GOOGLE_SCOPES),
            status="active",
            deleted_at=None,
            connected_at=datetime.now(UTC),
            last_synced_at=None,
        )
    session.execute = AsyncMock(side_effect=[authorization, scalar(integration)])
    return service, session, org, user, authorization, integration


def configure_google(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "isolated-client-id")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "isolated-client-secret")
    monkeypatch.setenv("INTEGRATION_ENCRYPTION_KEY", TEST_FERNET_KEY)
    get_settings.cache_clear()


def test_state_is_bound_to_user_org_redirect_and_single_use():
    async def run():
        redis = NonceStore()
        user, org, other = str(uuid4()), str(uuid4()), str(uuid4())
        state = generate_oauth_state()
        await store_oauth_state(redis, user, state, organization_id=org, redirect_uri=REDIRECT)
        assert redis.ttls == [600]
        assert not await consume_oauth_state(
            redis, user, state, organization_id=other, redirect_uri=REDIRECT
        )
        assert not await consume_oauth_state(
            redis, user, state, organization_id=org, redirect_uri=REDIRECT + "/changed"
        )
        assert not await consume_oauth_state(
            redis, other, state, organization_id=org, redirect_uri=REDIRECT
        )
        results = await asyncio.gather(
            *(
                consume_oauth_state(redis, user, state, organization_id=org, redirect_uri=REDIRECT)
                for _ in range(3)
            )
        )
        assert results.count(True) == 1 and results.count(False) == 2

    asyncio.run(run())


def test_missing_org_fails_before_any_session_or_provider_use():
    service, session, *_ = setup()
    with pytest.raises(IntegrationError) as error:
        asyncio.run(service.get_integration())
    assert error.value.code == "organization_required"
    session.execute.assert_not_awaited()


def test_lookup_is_scoped_to_both_user_and_org_with_fresh_authority():
    service, session, org, user, _, integration = setup()
    assert asyncio.run(service.get_integration(org)) is integration
    statement = session.execute.call_args.args[0].compile()
    assert org in statement.params.values() and user in statement.params.values()
    assert "google_integrations.organization_id" in str(statement)
    assert "google_integrations.deleted_at IS NULL" in str(statement)


def test_connection_in_one_org_does_not_fill_another_orgs_status():
    service, session, _, user, _, integration = setup()
    org_b = uuid4()
    organization = Organization(id=org_b, name="Other", slug="other", status="active")
    member = OrganizationMembership(
        id=uuid4(), organization_id=org_b, user_id=user, role="admin", status="active"
    )
    authorization = MagicMock()
    authorization.one_or_none.return_value = (organization, member)
    session.execute = AsyncMock(side_effect=[authorization, scalar(None)])
    status = asyncio.run(service.get_connection_status(org_b))
    assert status["connected"] is False and "google_email" not in status
    assert integration.organization_id != org_b


def test_state_storage_cannot_be_bypassed_when_redis_absent(monkeypatch):
    configure_google(monkeypatch)
    service, session, org, _, authorization, _ = setup()
    service.redis = None
    session.execute = AsyncMock(return_value=authorization)
    exchange = Mock()
    monkeypatch.setattr(module, "exchange_code_for_tokens", exchange)
    with pytest.raises(IntegrationError) as error:
        asyncio.run(service.handle_oauth_callback("isolated-code", "isolated-state", REDIRECT, org))
    assert error.value.status_code == 503 and error.value.code == "oauth_state_unavailable"
    exchange.assert_not_called()


@pytest.mark.parametrize(
    "redirect",
    ["https://other.example.com/callback", REDIRECT + "?code=changed", REDIRECT + "/other"],
)
def test_redirect_changes_are_rejected_before_nonce_or_exchange(monkeypatch, redirect):
    configure_google(monkeypatch)
    service, session, org, _, authorization, _ = setup()
    session.execute = AsyncMock(return_value=authorization)
    with pytest.raises(IntegrationError) as error:
        asyncio.run(service.get_authorization_url(redirect, org))
    assert error.value.code == "invalid_redirect_uri" and service.redis.values == {}


def test_strict_sdk_credentials_use_absolute_expiry_and_actual_grant(monkeypatch):
    configure_google(monkeypatch)
    expiry = datetime(2030, 1, 1)
    credentials = SimpleNamespace(
        token="isolated-access",
        refresh_token="isolated-refresh",
        expiry=expiry,
        granted_scopes=["openid", "https://www.googleapis.com/auth/userinfo.email"],
    )
    flow = SimpleNamespace(
        credentials=credentials, fetch_token=Mock(), oauth2session=SimpleNamespace(token={})
    )
    factory = Mock(return_value=flow)
    monkeypatch.setattr(google_oauth.Flow, "from_client_config", factory)
    tokens = google_oauth.exchange_code_for_tokens(
        "isolated-code", REDIRECT, state="isolated-state"
    )
    assert not hasattr(credentials, "token_type")
    assert tokens["expires_at"] == expiry.replace(tzinfo=UTC) and "expires_in" not in tokens
    assert tokens["scope"] == credentials.granted_scopes and tokens["token_type"] == "Bearer"
    flow.fetch_token.assert_called_once_with(code="isolated-code", timeout=15)
    assert factory.call_args.kwargs["state"] == "isolated-state"


def test_callback_persists_exact_org_expiry_and_audit_atomically(monkeypatch):
    configure_google(monkeypatch)
    service, session, org, user, authorization, _ = setup(False)
    state = generate_oauth_state()
    expires = datetime.now(UTC) + timedelta(hours=1)
    monkeypatch.setattr(
        module,
        "exchange_code_for_tokens",
        lambda *args, **kwargs: {
            "access_token": "isolated-access",
            "refresh_token": "isolated-refresh",
            "expires_at": expires,
            "scope": list(google_oauth.GOOGLE_SCOPES),
        },
    )
    monkeypatch.setattr(
        module,
        "_userinfo",
        lambda credentials: {"id": "google-subject", "email": "person@example.com"},
    )
    session.execute = AsyncMock(
        side_effect=[authorization, scalar(None), scalar(None), scalar(None)]
    )

    async def run():
        await store_oauth_state(
            service.redis, str(user), state, organization_id=str(org), redirect_uri=REDIRECT
        )
        return await service.handle_oauth_callback("isolated-code", state, REDIRECT, org)

    result = asyncio.run(run())
    assert (
        result.organization_id == org
        and result.user_id == user
        and result.token_expires_at == expires
    )
    assert decrypt_token(service.fernet, result.access_token_encrypted) == "isolated-access"
    events = [
        call.args[0] for call in session.add.call_args_list if isinstance(call.args[0], AuditEvent)
    ]
    assert len(events) == 1 and events[0].target_id == str(result.id)
    assert events[0].details is None
    assert [call[0] for call in session.method_calls].index("add") < [
        call[0] for call in session.method_calls
    ].index("commit")
    session.commit.assert_awaited_once()


def test_invalid_state_never_exchanges_code(monkeypatch):
    configure_google(monkeypatch)
    service, session, org, _, authorization, _ = setup()
    session.execute = AsyncMock(return_value=authorization)
    exchange = Mock()
    monkeypatch.setattr(module, "exchange_code_for_tokens", exchange)
    with pytest.raises(IntegrationError) as error:
        asyncio.run(
            service.handle_oauth_callback("isolated-code", generate_oauth_state(), REDIRECT, org)
        )
    assert error.value.code == "invalid_oauth_state"
    exchange.assert_not_called()
    session.commit.assert_not_awaited()


def test_refresh_has_full_sdk_fields_and_persists_before_return(monkeypatch):
    configure_google(monkeypatch)
    service, session, org, _, _, integration = setup()
    integration.token_expires_at = datetime.now(UTC) - timedelta(minutes=1)
    seen = []

    def refresh(credentials):
        seen.append((credentials.client_id, credentials.client_secret, credentials.expiry))
        credentials.token, credentials.expiry = "isolated-refreshed", datetime(2030, 1, 1)

    monkeypatch.setattr(module, "refresh_credentials", refresh)
    credentials = asyncio.run(service.get_credentials(org))
    assert credentials.token == "isolated-refreshed" and seen[0][:2] == (
        "isolated-client-id",
        "isolated-client-secret",
    )
    assert seen[0][2].tzinfo is None
    assert decrypt_token(service.fernet, integration.access_token_encrypted) == credentials.token
    assert integration.token_expires_at == datetime(2030, 1, 1, tzinfo=UTC)
    session.commit.assert_awaited_once()


def test_read_only_credentials_refresh_in_memory_without_any_database_writes(monkeypatch):
    configure_google(monkeypatch)
    service, session, org, _, _, integration = setup()
    integration.token_expires_at = datetime.now(UTC) - timedelta(minutes=1)
    original_access = integration.access_token_encrypted
    original_refresh = integration.refresh_token_encrypted
    original_expiry = integration.token_expires_at
    session.add.reset_mock()
    session.flush.reset_mock()
    session.commit.reset_mock()
    save = AsyncMock()
    audit = AsyncMock()
    service._save = save
    monkeypatch.setattr(module, "record_audit_event", audit)

    def refresh(credentials):
        credentials.token = "isolated-transient-access"
        credentials._refresh_token = "isolated-rotated-refresh"
        credentials.expiry = datetime(2030, 1, 1)

    monkeypatch.setattr(module, "refresh_credentials", refresh)
    credentials = asyncio.run(service.get_credentials_read_only(org))

    assert credentials is not None
    assert credentials.token == "isolated-transient-access"
    assert credentials.refresh_token == "isolated-rotated-refresh"
    assert integration.access_token_encrypted == original_access
    assert integration.refresh_token_encrypted == original_refresh
    assert integration.token_expires_at == original_expiry
    session.add.assert_not_called()
    session.flush.assert_not_awaited()
    session.commit.assert_not_awaited()
    save.assert_not_awaited()
    audit.assert_not_awaited()
    assert all(call.args[0].is_select for call in session.execute.await_args_list)


def test_gmail_preview_read_only_does_not_persist_client_token_rotation(monkeypatch):
    service, session, org, _, _, _ = setup()
    from google.oauth2.credentials import Credentials

    credentials = Credentials(
        token="before", refresh_token="refresh", scopes=["https://www.googleapis.com/auth/gmail.readonly"]
    )
    service.get_credentials_read_only = AsyncMock(return_value=credentials)
    persist = AsyncMock()
    service.persist_refreshed_access_token = persist

    class Client:
        def __init__(self, *args, **kwargs):
            pass

        def list_messages(self, **kwargs):
            credentials.token = "after"
            return {"messages": [{"id": "message"}]}

        def get_message(self, message_id, *, format):
            return {"id": message_id, "payload": {"headers": []}}

        def close(self):
            pass

    monkeypatch.setattr(module, "GmailClient", Client)
    result = asyncio.run(service.gmail_preview(org, read_only=True))
    assert result == [{"id": "message", "payload": {"headers": []}}]
    persist.assert_not_awaited()
    session.add.assert_not_called()
    session.flush.assert_not_awaited()
    session.commit.assert_not_awaited()


def test_gmail_preview_default_retains_refresh_persistence_contract(monkeypatch):
    service, _, org, _, _, _ = setup()
    from google.oauth2.credentials import Credentials

    credentials = Credentials(
        token="before", refresh_token="refresh", scopes=["https://www.googleapis.com/auth/gmail.readonly"]
    )
    service.get_credentials = AsyncMock(return_value=credentials)
    persist = AsyncMock()
    service.persist_refreshed_access_token = persist

    class Client:
        def __init__(self, *args, **kwargs):
            pass

        def list_messages(self, **kwargs):
            credentials.token = "after"
            return {"messages": []}

        def close(self):
            pass

    monkeypatch.setattr(module, "GmailClient", Client)
    asyncio.run(service.gmail_preview(org))
    persist.assert_awaited_once_with(
        "after", credentials.expiry, org, expected_access_token="before"
    )


def test_read_only_credentials_valid_token_does_not_refresh(monkeypatch):
    configure_google(monkeypatch)
    service, session, org, _, _, _ = setup()
    refresh = Mock(side_effect=AssertionError("valid token should not refresh"))
    monkeypatch.setattr(module, "refresh_credentials", refresh)
    credentials = asyncio.run(service.get_credentials_read_only(org))
    assert credentials is not None and credentials.token == "isolated-access"
    refresh.assert_not_called()
    session.add.assert_not_called()
    session.flush.assert_not_awaited()
    session.commit.assert_not_awaited()


def test_read_only_refresh_unsafe_failure_is_controlled_and_never_persisted(monkeypatch):
    configure_google(monkeypatch)
    service, session, org, _, _, integration = setup()
    integration.token_expires_at = datetime.now(UTC) - timedelta(minutes=1)
    original_status = integration.status
    original_access = integration.access_token_encrypted
    monkeypatch.setattr(
        module,
        "refresh_credentials",
        Mock(side_effect=RefreshError("isolated-private-provider-value", retryable=False)),
    )
    with pytest.raises(IntegrationError) as error:
        asyncio.run(service.get_credentials_read_only(org))
    assert error.value.code == "reauthorization_required"
    assert "isolated-private" not in str(error.value)
    assert integration.status == original_status
    assert integration.access_token_encrypted == original_access
    session.add.assert_not_called()
    session.flush.assert_not_awaited()
    session.commit.assert_not_awaited()


def test_refresh_of_revoked_grant_requires_reauthorization_without_value_leak(monkeypatch):
    configure_google(monkeypatch)
    service, session, org, _, _, integration = setup()
    integration.token_expires_at = datetime.now(UTC) - timedelta(minutes=1)
    monkeypatch.setattr(
        module,
        "refresh_credentials",
        Mock(side_effect=RefreshError("isolated-private-provider-value")),
    )
    with pytest.raises(IntegrationError) as error:
        asyncio.run(service.get_credentials(org))
    assert error.value.code == "reauthorization_required" and "isolated-private" not in str(
        error.value
    )
    assert integration.status == "expired"
    session.commit.assert_awaited_once()


def test_stale_refresh_cannot_overwrite_new_connection_credentials():
    service, session, org, _, _, integration = setup()
    previous = integration.access_token_encrypted
    asyncio.run(
        service.persist_refreshed_access_token(
            "isolated-stale", None, org, expected_access_token="other-old-token"
        )
    )
    assert integration.access_token_encrypted == previous
    session.commit.assert_not_awaited()


def test_cursor_clear_and_errors_do_not_advance_success_freshness():
    service, session, org, _, authorization, integration = setup()
    old = datetime(2026, 1, 1, tzinfo=UTC)
    integration.last_synced_at = old
    state = CalendarSyncState(
        id=uuid4(),
        integration_id=integration.id,
        sync_token="old",
        last_synced_at=old,
        sync_errors_count=1,
    )
    session.execute = AsyncMock(side_effect=[authorization, scalar(integration), scalar(state)])
    asyncio.run(
        service.update_sync_state(
            service="calendar", organization_id=org, clear_sync_token=True, increment_errors=True
        )
    )
    assert state.sync_token is None and state.sync_errors_count == 2
    assert state.last_synced_at == old and integration.last_synced_at == old


def test_sync_state_read_is_scoped_fresh_and_never_mutates_or_commits():
    service, session, org, _, authorization, integration = setup()
    state = CalendarSyncState(id=uuid4(), integration_id=integration.id, sync_token="previous")
    session.execute = AsyncMock(side_effect=[authorization, scalar(integration), scalar(state)])
    assert asyncio.run(service.get_sync_state("calendar", org)) is state
    statement = session.execute.call_args.args[0]
    assert statement.get_execution_options()["populate_existing"] is True
    assert "calendar_sync_states.deleted_at IS NULL" in str(statement)
    session.add.assert_not_called()
    session.commit.assert_not_awaited()


def test_disconnect_erases_local_credentials_and_does_not_claim_remote_revocation():
    service, session, org, _, _, integration = setup()
    integration.access_token_encrypted, integration.refresh_token_encrypted = "", None
    asyncio.run(service.disconnect(org))
    assert integration.status == "revoked" and integration.access_token_encrypted == ""
    events = [call.args[0] for call in session.add.call_args_list]
    assert events[0].details["local_credentials_erased"] is True
    assert events[-1].details["provider_revocation"] == "unverified"


def test_api_requires_explicit_organization_for_all_operations():
    api = FastAPI()
    api.include_router(router, prefix="/api/v1")
    fake = MagicMock()
    api.dependency_overrides[integration_service] = lambda: fake
    client = TestClient(api)
    for method, path, query in (
        ("GET", "status", {}),
        ("POST", "disconnect", {}),
        ("GET", "authorize", {"redirect_uri": REDIRECT}),
        (
            "GET",
            "callback",
            {"code": "isolated-code", "state": generate_oauth_state(), "redirect_uri": REDIRECT},
        ),
    ):
        assert (
            client.request(method, "/api/v1/integrations/google/" + path, params=query).status_code
            == 422
        )
    client.close()
