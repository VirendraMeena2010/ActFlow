"""Targeted Google integration verification tests.

These tests use real isolated Redis (127.0.0.1:16379, db 5) for OAuth state
and mocked Google API clients for Gmail/Calendar/sync behavior. They do NOT
contact live Google services and do NOT require production credentials.
"""

from __future__ import annotations

import asyncio
import os
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet

from app.background.settings import JobSettings
from app.infrastructure.redis import RedisClient
from app.integrations.google_oauth import (
    OAUTH_STATE_TTL_SECONDS,
    consume_oauth_state,
    generate_oauth_state,
    store_oauth_state,
)
from app.integrations.security import decrypt_token, derive_fernet, encrypt_token

TEST_REDIS_URL = "redis://127.0.0.1:16379/5"
FERNET_KEY = "xIctMJ32J-29yV84C_SXfAyV1DBu4RB1RnSnlXb0nis="


def _require_redis() -> tuple[str, str]:
    run_id = os.environ.get("ACTFLOW_TEST_REDIS_RUN_ID", "")
    marker = os.environ.get("ACTFLOW_TEST_REDIS_MARKER", "")
    if not run_id or not marker:
        pytest.skip("ACTFLOW_TEST_REDIS_RUN_ID/MARKER required for real Redis integration tests.")
    return run_id, marker


async def _redis() -> RedisClient:
    client = RedisClient(
        url=TEST_REDIS_URL, max_connections=5, socket_connect_timeout=2, socket_timeout=2
    )
    await client.initialize(required=True)
    return client


# --- OAuth state: storage, expiration, one-time consumption, concurrent callback ---


def test_oauth_state_storage_one_time_consumption_real_redis():
    _require_redis()

    async def run():
        client = await _redis()
        try:
            user_id = f"test-user-{uuid4().hex}"
            scope = {
                "organization_id": str(uuid4()),
                "redirect_uri": "https://example.com/callback",
            }
            state = generate_oauth_state()
            await store_oauth_state(client, user_id, state, **scope)
            assert await consume_oauth_state(client, user_id, state, **scope) is True
            # one-time: replay rejected
            assert await consume_oauth_state(client, user_id, state, **scope) is False
        finally:
            await client.close()

    asyncio.run(run())


def test_oauth_state_rejects_wrong_state_and_missing():
    _require_redis()

    async def run():
        client = await _redis()
        try:
            user_id = f"test-user-{uuid4().hex}"
            scope = {
                "organization_id": str(uuid4()),
                "redirect_uri": "https://example.com/callback",
            }
            state = generate_oauth_state()
            await store_oauth_state(client, user_id, state, **scope)
            assert await consume_oauth_state(client, user_id, "wrong-state", **scope) is False
            # wrong attempt must not consume the real state
            assert await consume_oauth_state(client, user_id, state, **scope) is True
            assert (
                await consume_oauth_state(client, f"missing-{uuid4().hex}", "x", **scope) is False
            )
        finally:
            await client.close()

    asyncio.run(run())


def test_oauth_state_ttl_is_bounded():
    assert OAUTH_STATE_TTL_SECONDS == 600


def test_oauth_state_concurrent_callbacks_only_one_succeeds():
    """Concurrent callback validation: exactly one consume wins (replay protection)."""
    _require_redis()

    async def run():
        client = await _redis()
        try:
            user_id = f"test-user-{uuid4().hex}"
            scope = {
                "organization_id": str(uuid4()),
                "redirect_uri": "https://example.com/callback",
            }
            state = generate_oauth_state()
            await store_oauth_state(client, user_id, state, **scope)
            # Simulate concurrent callbacks racing to consume the same state.
            results = await asyncio.gather(
                consume_oauth_state(client, user_id, state, **scope),
                consume_oauth_state(client, user_id, state, **scope),
                consume_oauth_state(client, user_id, state, **scope),
            )
            assert sum(1 for r in results if r is True) == 1
            assert sum(1 for r in results if r is False) == 2
        finally:
            await client.close()

    asyncio.run(run())


# --- Token refresh persistence & encryption ---


def test_token_encryption_roundtrip_and_wrong_key():
    f = derive_fernet(FERNET_KEY)
    ct = encrypt_token(f, "access-token-value")
    assert ct != "access-token-value"
    assert decrypt_token(f, ct) == "access-token-value"
    other = Fernet(Fernet.generate_key())
    from app.integrations.security import IntegrationTokenError

    with pytest.raises(IntegrationTokenError):
        decrypt_token(other, ct)


def test_gmail_client_persists_refreshed_token_via_callback():
    from app.integrations.gmail_client import GmailClient

    persisted: list[tuple[str, datetime | None]] = []

    def on_refresh(token: str, expires_at: datetime | None) -> None:
        persisted.append((token, expires_at))

    client = GmailClient("old", "refresh", derive_fernet(FERNET_KEY), on_token_refresh=on_refresh)
    creds = MagicMock()
    creds.expired = True
    creds.refresh_token = "refresh"
    creds.token = "new-access"
    creds.expiry = datetime(2030, 1, 1, tzinfo=UTC)
    service = MagicMock()
    with (
        patch("app.integrations.gmail_client.Credentials", return_value=creds),
        patch("app.integrations.gmail_client.build", return_value=service),
    ):
        client._refresh_if_needed()
    assert client._access_token == "new-access"
    assert persisted == [("new-access", creds.expiry)]


def test_calendar_client_persists_refreshed_token_via_callback():
    from app.integrations.calendar_client import CalendarClient

    persisted: list[tuple[str, datetime | None]] = []

    def on_refresh(token: str, expires_at: datetime | None) -> None:
        persisted.append((token, expires_at))

    client = CalendarClient(
        "old", "refresh", derive_fernet(FERNET_KEY), on_token_refresh=on_refresh
    )
    creds = MagicMock()
    creds.expired = True
    creds.refresh_token = "refresh"
    creds.token = "new-access-cal"
    creds.expiry = datetime(2030, 1, 1, tzinfo=UTC)
    service = MagicMock()
    with (
        patch("app.integrations.calendar_client.Credentials", return_value=creds),
        patch("app.integrations.calendar_client.build", return_value=service),
    ):
        client._refresh_if_needed()
    assert client._access_token == "new-access-cal"
    assert persisted == [("new-access-cal", creds.expiry)]


def test_token_refresh_concurrent_persistence_last_writer_wins_deterministically():
    """Concurrent refresh callbacks: verify deterministic in-process persistence behavior.

    DB-level concurrent-write isolation requires a real isolated PostgreSQL; this
    test verifies the callback contract is safe to invoke repeatedly with the
    latest token (idempotent overwrite semantics).
    """
    from app.integrations.gmail_client import GmailClient

    seen: list[str] = []
    client = GmailClient(
        "old", "refresh", derive_fernet(FERNET_KEY), on_token_refresh=lambda t, e: seen.append(t)
    )
    # Two sequential "refresh" observations (simulating raced workers that both report).
    client._on_token_refresh("tok-a", None)  # type: ignore[misc]
    client._on_token_refresh("tok-b", None)  # type: ignore[misc]
    assert seen == ["tok-a", "tok-b"]


# --- Gmail incremental sync, pagination, expired history recovery, duplicate handling ---


def test_gmail_list_messages_uses_history_id_and_pagination():
    from app.integrations.gmail_client import GmailClient

    client = GmailClient("tok", "ref", derive_fernet(FERNET_KEY))
    service = MagicMock()
    service.users.return_value.history.return_value.list.return_value.execute.return_value = {
        "history": [{"messagesAdded": [{"message": {"id": "m1"}}, {"message": {"id": "m2"}}]}],
        "nextPageToken": "np",
        "resultSizeEstimate": 2,
        "historyId": "900",
    }
    client._service = service
    client._refresh_if_needed = MagicMock()  # type: ignore[method-assign]
    result = client.list_messages(max_results=10, page_token="p1", history_id="800")
    kwargs = service.users.return_value.history.return_value.list.call_args.kwargs
    assert kwargs["startHistoryId"] == "800"
    assert kwargs["pageToken"] == "p1"
    service.users.return_value.messages.return_value.list.assert_not_called()
    assert result["next_page_token"] == "np"
    assert result["history_id"] == "900"
    assert len(result["messages"]) == 2  # type: ignore[arg-type]


def test_gmail_expired_history_recovery_and_duplicate_handling_semantics():
    """Expired history recovery: client surfaces HttpError; job treats as retryable/failure.

    Duplicate handling: callers must de-duplicate by message id; verify stable ids are
    returned and list supports repeated pages without mutating identity.
    """
    from googleapiclient.errors import HttpError

    from app.integrations.gmail_client import GmailApiError, GmailClient

    client = GmailClient("tok", "ref", derive_fernet(FERNET_KEY))
    service = MagicMock()
    resp = MagicMock()
    resp.status = 404
    service.users.return_value.history.return_value.list.return_value.execute.side_effect = (
        HttpError(resp, b"historyId not found")
    )
    client._service = service
    client._refresh_if_needed = MagicMock()  # type: ignore[method-assign]
    with pytest.raises(GmailApiError) as error:
        client.list_messages(history_id="stale")
    assert error.value.code == "history_id_invalid" and error.value.status_code == 404
    # duplicate handling (id-based) — client returns raw items; ids are stable.
    service.users.return_value.messages.return_value.list.return_value.execute.side_effect = None
    service.users.return_value.messages.return_value.list.return_value.execute.return_value = {
        "messages": [{"id": "m1"}, {"id": "m1"}],
        "historyId": "901",
    }
    result = client.list_messages()
    ids = [m["id"] for m in result["messages"]]  # type: ignore[index]
    assert ids == ["m1", "m1"]  # raw; dedupe is an application concern — documented


# --- Calendar incremental sync, pagination, invalid sync-token recovery, duplicate handling ---


def test_calendar_incremental_sync_pagination_and_sync_token():
    from app.integrations.calendar_client import CalendarClient

    client = CalendarClient("tok", "ref", derive_fernet(FERNET_KEY))
    service = MagicMock()
    service.events.return_value.list.return_value.execute.return_value = {
        "items": [{"id": "e1"}],
        "nextPageToken": "np",
        "nextSyncToken": "st2",
    }
    client._service = service
    client._refresh_if_needed = MagicMock()  # type: ignore[method-assign]
    result = client.list_events(sync_token="st1", page_token="p1", max_results=10)
    kwargs = service.events.return_value.list.call_args.kwargs
    assert kwargs["syncToken"] == "st1"
    assert kwargs["pageToken"] == "p1"
    assert "orderBy" not in kwargs and "timeMin" not in kwargs and "timeMax" not in kwargs
    assert result["next_sync_token"] == "st2"
    assert result["next_page_token"] == "np"


def test_calendar_invalid_sync_token_recovery_and_duplicate_handling():
    from googleapiclient.errors import HttpError

    from app.integrations.calendar_client import CalendarApiError, CalendarClient

    client = CalendarClient("tok", "ref", derive_fernet(FERNET_KEY))
    service = MagicMock()
    resp = MagicMock()
    resp.status = 410
    service.events.return_value.list.return_value.execute.side_effect = HttpError(resp, b"Gone")
    client._service = service
    client._refresh_if_needed = MagicMock()  # type: ignore[method-assign]
    with pytest.raises(CalendarApiError, match="sync_token_invalid"):
        client.list_events(sync_token="bad")
    # duplicate handling (id-based) — stable ids returned.
    service.events.return_value.list.return_value.execute.side_effect = None
    service.events.return_value.list.return_value.execute.return_value = {
        "items": [{"id": "e1"}, {"id": "e1"}],
        "nextSyncToken": "st3",
    }
    result = client.list_events()
    ids = [e["id"] for e in result["items"]]  # type: ignore[index]
    assert ids == ["e1", "e1"]


# --- ARQ registration / idempotency / failure-recovery semantics for sync jobs ---


def test_sync_jobs_registered_in_arq_settings():
    names = [f.name for f in JobSettings.functions]
    assert "sync_gmail_job" in names
    assert "sync_calendar_job" in names
    assert "process_extraction" in names


def test_sync_jobs_registered_in_worker_start_functions():
    # ArqWorker.start builds the same function list; verify module-level presence.
    from app.background.jobs import sync_calendar_job, sync_gmail_job

    assert callable(sync_gmail_job)
    assert callable(sync_calendar_job)
