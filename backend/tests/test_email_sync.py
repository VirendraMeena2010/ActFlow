"""Tests for durable Gmail email synchronization (NX-06-01).

Offline coverage pins fingerprinted idempotency, classification reuse, bounded
pagination, checkpoint safety, provider-failure handling, and read-path
compatibility. Database-gated cases cover incremental sync, deduplication,
tenant isolation, and error counters.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest

from app.integrations.gmail_client import GmailApiError
from app.services import email_sync as module
from app.services.email_sync import (
    EmailSyncError,
    build_record_values,
    content_fingerprint_for,
    read_stored_emails,
    record_to_preview_item,
    sync_mailbox,
)

RAW_MESSAGE: dict[str, Any] = {
    "id": "gmail-1",
    "thread_id": "thread-1",
    "snippet": "Please approve the budget",
    "label_ids": ["INBOX"],
    "internal_date": "1700000000000",
    "payload": {
        "headers": [
            {"name": "From", "value": "founder@example.com"},
            {"name": "Subject", "value": "Please approve"},
            {"name": "Date", "value": "Tue, 14 Nov 2023 10:00:00 +0000"},
        ]
    },
}


def _normalized(message: dict[str, Any] = RAW_MESSAGE):
    from app.services.email_intelligence import _normalize_message

    return _normalize_message(message)


class _Result:
    def __init__(self, *, rows=None, scalar=None, all_rows=None) -> None:
        self._rows = rows or []
        self._scalar = scalar
        self._all = all_rows if all_rows is not None else (rows or [])

    def all(self):
        return self._all

    def __iter__(self):
        return iter(self._rows)

    def scalar_one_or_none(self):
        return self._scalar


class _Session:
    def __init__(self, *, existing: dict[str, str] | None = None, records=None) -> None:
        self.existing = existing or {}
        self.records = records or []
        self.executed: list[Any] = []
        self.commits = 0
        self.rollbacks = 0

    async def execute(self, statement, parameters=None):
        self.executed.append(statement)
        return _Result(rows=list(self.existing.items()))

    async def scalars(self, _statement):
        return _Result(all_rows=list(self.records))

    async def scalar(self, _statement):
        return None

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1


class _FakeGmailClient:
    """Provider double whose responses match the real API shapes.

    ``users.messages.list`` returns no ``historyId``; only the profile does.
    Encoding an impossible full-list response would hide checkpoint defects.
    """

    pages: list[dict[str, Any]] = []
    # When set, pages are served by ``page_token`` so a resumed read continues
    # where the previous invocation stopped instead of replaying the sequence.
    pages_by_token: dict[str | None, dict[str, Any]] | None = None
    error: BaseException | None = None
    messages: dict[str, Any] = {}
    calls: list[dict[str, Any]] = []
    closed = 0
    profile_history_id: str | None = "1000"
    profile_error: BaseException | None = None

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.args = args

    def get_profile(self) -> dict[str, Any]:
        if type(self).profile_error is not None:
            raise type(self).profile_error
        return {"email_address": "owner@example.com", "history_id": type(self).profile_history_id}

    def list_messages(self, **kwargs: Any) -> dict[str, Any]:
        type(self).calls.append(kwargs)
        if type(self).error is not None:
            raise type(self).error
        by_token = type(self).pages_by_token
        if by_token is not None:
            return by_token[kwargs.get("page_token")]
        index = len(type(self).calls) - 1
        return type(self).pages[index] if index < len(type(self).pages) else type(self).pages[-1]

    def get_message(self, message_id: str, *, format: str = "metadata") -> Any:
        return type(self).messages.get(message_id, RAW_MESSAGE)

    def close(self) -> None:
        type(self).closed += 1


class _FakeIntegrationService:
    """Provider double that also models the durable sync-state row.

    ``update_sync_state`` applies the same semantics as the real service for the
    fields the synchronization depends on, so a multi-invocation test exercises
    the actual resume path rather than a stubbed answer.
    """

    integration: Any = None
    history_id: str | None = None
    continuation_mode: str | None = None
    continuation_token: str | None = None
    continuation_cursor: str | None = None
    continuation_checkpoint: str | None = None
    continuation_started_at: Any = None
    scopes: list[str] = [module.GMAIL_READONLY_SCOPE]
    error: BaseException | None = None
    updates: list[dict[str, Any]] = []
    lock_requested: bool = False
    fernet = object()

    def __init__(self, session: Any, user_id: UUID) -> None:
        self.session = session
        self.user_id = user_id

    async def get_integration(self, organization_id: UUID) -> Any:
        return type(self).integration

    async def get_sync_state(self, service: str, organization_id: UUID, **_kwargs: Any) -> Any:
        type(self).lock_requested = _kwargs.get("lock", False)
        return SimpleNamespace(
            history_id=type(self).history_id,
            continuation_mode=type(self).continuation_mode,
            continuation_token=type(self).continuation_token,
            continuation_cursor=type(self).continuation_cursor,
            continuation_checkpoint=type(self).continuation_checkpoint,
            continuation_started_at=type(self).continuation_started_at,
        )

    async def get_credentials_read_only(self, organization_id: UUID) -> Any:
        if type(self).error is not None:
            raise type(self).error
        return SimpleNamespace(
            token="token",
            refresh_token="refresh",
            scopes=list(type(self).scopes),
            expiry=None,
        )

    async def update_sync_state(self, **kwargs: Any) -> None:
        type(self).updates.append(kwargs)
        cls = type(self)
        if kwargs.get("clear_continuation"):
            cls.continuation_mode = None
            cls.continuation_token = None
            cls.continuation_cursor = None
            cls.continuation_checkpoint = None
            cls.continuation_started_at = None
        elif kwargs.get("continuation_mode") and kwargs.get("continuation_token"):
            cls.continuation_mode = kwargs["continuation_mode"]
            cls.continuation_token = kwargs["continuation_token"]
            cls.continuation_cursor = kwargs.get("continuation_cursor")
            cls.continuation_checkpoint = kwargs.get("continuation_checkpoint")
            cls.continuation_started_at = kwargs.get("continuation_started_at")
        if kwargs.get("history_id") is not None:
            cls.history_id = kwargs["history_id"]
        if kwargs.get("clear_history_id"):
            cls.history_id = None


@pytest.fixture(autouse=True)
def _iso(monkeypatch: pytest.MonkeyPatch) -> None:
    _FakeGmailClient.pages = [{"messages": [{"id": "gmail-1"}]}]
    _FakeGmailClient.pages_by_token = None
    _FakeGmailClient.error = None
    _FakeGmailClient.profile_history_id = "1000"
    _FakeGmailClient.profile_error = None
    _FakeGmailClient.messages = {"gmail-1": RAW_MESSAGE}
    _FakeGmailClient.calls = []
    _FakeGmailClient.closed = 0
    _FakeIntegrationService.integration = SimpleNamespace(
        status="active", user_id=uuid4(), id=uuid4()
    )
    _FakeIntegrationService.history_id = None
    _FakeIntegrationService.continuation_mode = None
    _FakeIntegrationService.continuation_token = None
    _FakeIntegrationService.continuation_cursor = None
    _FakeIntegrationService.continuation_checkpoint = None
    _FakeIntegrationService.continuation_started_at = None
    _FakeIntegrationService.lock_requested = False
    _FakeIntegrationService.scopes = [module.GMAIL_READONLY_SCOPE]
    _FakeIntegrationService.error = None
    _FakeIntegrationService.updates = []
    monkeypatch.setattr(module, "GmailClient", _FakeGmailClient)
    monkeypatch.setattr(module, "IntegrationService", _FakeIntegrationService)


def _integration_for(user_id: UUID) -> None:
    _FakeIntegrationService.integration = SimpleNamespace(
        status="active", user_id=user_id, id=uuid4()
    )


def _serve_backlog(pages: int) -> None:
    """Serve ``pages`` distinct pages, each pointing at the next one.

    This is the provider contract that makes paging meaningful: every page but
    the last carries a ``nextPageToken`` that identifies the *next* page, so a
    resumed read can only continue if it presents that exact token.
    """
    mapping: dict[str | None, dict[str, Any]] = {}
    token: str | None = None
    for index in range(pages):
        mapping[token] = {
            "messages": [{"id": "gmail-1"}],
            "next_page_token": f"token-{index}" if index < pages - 1 else None,
        }
        token = f"token-{index}"
    _FakeGmailClient.pages_by_token = mapping


class TestFingerprints:
    def test_identical_metadata_shares_a_fingerprint(self):
        assert content_fingerprint_for(_normalized()) == content_fingerprint_for(_normalized())

    @pytest.mark.parametrize(
        "field,value",
        [
            ("snippet", "Different snippet"),
            ("internal_date", "1700000000001"),
            ("thread_id", "thread-2"),
        ],
    )
    def test_changed_top_level_metadata_changes_the_fingerprint(self, field, value):
        changed = dict(RAW_MESSAGE)
        changed[field] = value
        assert content_fingerprint_for(_normalized(changed)) != content_fingerprint_for(
            _normalized()
        )

    @pytest.mark.parametrize(
        "header,value",
        [("From", "other@example.com"), ("Subject", "Different subject")],
    )
    def test_changed_header_changes_the_fingerprint(self, header, value):
        changed = dict(RAW_MESSAGE)
        headers = [dict(item) for item in RAW_MESSAGE["payload"]["headers"]]
        for item in headers:
            if item["name"] == header:
                item["value"] = value
        changed["payload"] = {"headers": headers}
        assert content_fingerprint_for(_normalized(changed)) != content_fingerprint_for(
            _normalized()
        )

    def test_fingerprint_is_case_folded_and_stable(self):
        upper = dict(RAW_MESSAGE)
        upper["payload"] = {
            "headers": [
                {"name": "From", "value": "FOUNDER@example.com"},
                {"name": "Subject", "value": "PLEASE APPROVE"},
                {"name": "Date", "value": "Tue, 14 Nov 2023 10:00:00 +0000"},
            ]
        }
        assert content_fingerprint_for(_normalized(upper)) == content_fingerprint_for(
            _normalized()
        )


class TestRecordValues:
    def test_bounded_metadata_and_classification_are_stored(self):
        now = datetime.now(UTC)
        organization_id, user_id = uuid4(), uuid4()
        values = build_record_values(
            organization_id=organization_id,
            user_id=user_id,
            message=_normalized(),
            now=now,
        )
        assert values["organization_id"] == organization_id
        assert values["user_id"] == user_id
        assert values["gmail_id"] == "gmail-1"
        assert values["thread_id"] == "thread-1"
        assert values["sender"] == "founder@example.com"
        assert values["subject"] == "Please approve"
        assert values["snippet"] == "Please approve the budget"
        assert values["internal_date"] == "1700000000000"
        assert values["received_at"] == datetime(2023, 11, 14, 10, tzinfo=UTC)
        assert values["category"] == "awaiting_founders_action"
        assert values["classification"]["category"] == "awaiting_founders_action"
        assert values["classification"]["reasoning"]
        assert values["classified_at"] == now and values["synced_at"] == now

    def test_no_body_or_attachment_field_is_persisted(self):
        values = build_record_values(
            organization_id=uuid4(),
            user_id=uuid4(),
            message=_normalized(),
            now=datetime.now(UTC),
        )
        assert set(values) == {
            "organization_id",
            "user_id",
            "gmail_id",
            "thread_id",
            "sender",
            "subject",
            "snippet",
            "date_header",
            "internal_date",
            "received_at",
            "category",
            "classification",
            "content_fingerprint",
            "classified_at",
            "synced_at",
        }

    def test_classification_reuses_the_existing_classifier(self, monkeypatch):
        classifier = AsyncMock()
        calls: list[Any] = []
        from app.services import email_sync as sync_module

        def _record(message):
            calls.append(message)
            from app.services.email_classification import classify_email

            return classify_email(message)

        monkeypatch.setattr(sync_module, "classify_email", _record)
        build_record_values(
            organization_id=uuid4(),
            user_id=uuid4(),
            message=_normalized(),
            now=datetime.now(UTC),
        )
        assert len(calls) == 1
        classifier.assert_not_awaited()


class TestPagination:
    def test_paginates_and_collects_deletions(self):
        _FakeGmailClient.pages = [
            {
                "messages": [{"id": "gmail-1"}],
                "history_id": "200",
                "next_page_token": "next",
            },
            {
                "messages": [{"id": "gmail-1"}],
                "history_id": "201",
                "deleted_message_ids": ["gone-1"],
            },
        ]
        batch = module._read_pages(
            _FakeGmailClient(), cursor=None, page_size=50, max_pages=4
        )
        assert len(batch.messages) == 2
        assert batch.history_id == "201"
        assert batch.deleted == ["gone-1"]
        assert len(_FakeGmailClient.calls) == 2
        assert batch.pages_read == 2
        # The query was read to its end, so there is nothing to resume.
        assert batch.next_page_token is None

    def test_a_surviving_continuation_token_is_returned_as_the_resume_point(self):
        _FakeGmailClient.pages = [{"messages": [{"id": "gmail-1"}], "next_page_token": "next"}]
        batch = module._read_pages(
            _FakeGmailClient(), cursor=None, page_size=50, max_pages=3
        )
        assert len(batch.messages) == 3
        assert batch.pages_read == 3
        # The unread page is identified, not silently accepted as a finished sync.
        assert batch.next_page_token == "next"

    def test_a_read_starts_from_the_supplied_page_token(self):
        _serve_backlog(3)
        batch = module._read_pages(
            _FakeGmailClient(), cursor=None, page_token="token-0", page_size=50, max_pages=4
        )
        assert _FakeGmailClient.calls[0]["page_token"] == "token-0"
        # Only the two pages from the resume point were read, not all three.
        assert batch.pages_read == 2
        assert batch.next_page_token is None

    def test_rejects_an_invalid_message_list(self):
        _FakeGmailClient.pages = [{"messages": "not-a-list"}]
        with pytest.raises(EmailSyncError):
            module._read_pages(_FakeGmailClient(), cursor=None)

    def test_rejects_an_invalid_message_reference(self):
        _FakeGmailClient.pages = [{"messages": [{"id": ""}]}]
        with pytest.raises(EmailSyncError):
            module._read_pages(_FakeGmailClient(), cursor=None)

    def test_rejects_a_page_larger_than_the_page_size(self):
        _FakeGmailClient.pages = [{"messages": [{"id": str(i)} for i in range(51)]}]
        with pytest.raises(EmailSyncError):
            module._read_pages(_FakeGmailClient(), cursor=None, page_size=50)


class TestSyncMailbox:
    def test_skips_without_an_active_integration(self):
        _FakeIntegrationService.integration = None
        result = asyncio.run(sync_mailbox(_Session(), uuid4(), uuid4()))
        assert result.status == "skipped"
        assert result.reason == "no_active_integration"

    def test_skips_when_the_integration_belongs_to_another_user(self):
        _integration_for(uuid4())
        result = asyncio.run(sync_mailbox(_Session(), uuid4(), uuid4()))
        assert result.status == "skipped"

    def test_rejects_an_account_without_the_read_scope(self):
        user_id = uuid4()
        _integration_for(user_id)
        _FakeIntegrationService.scopes = []
        with pytest.raises(EmailSyncError) as error:
            asyncio.run(sync_mailbox(_Session(), uuid4(), user_id))
        assert error.value.code == "gmail_not_connected"
        assert error.value.status_code == 403

    def test_imports_new_records_and_advances_the_checkpoint(self):
        user_id, organization_id = uuid4(), uuid4()
        _integration_for(user_id)
        session = _Session()
        result = asyncio.run(sync_mailbox(session, organization_id, user_id))
        assert result.status == "synced"
        assert result.imported == 1
        # The cursor comes from the profile, captured before pagination started.
        assert result.history_id == "1000"
        assert session.commits == 1
        assert _FakeIntegrationService.updates[-1]["history_id"] == "1000"
        assert _FakeIntegrationService.updates[-1]["last_synced_at"] == result.last_synced_at
        assert _FakeGmailClient.closed == 1

    def test_incremental_cursor_is_used_when_available(self):
        user_id = uuid4()
        _integration_for(user_id)
        _FakeIntegrationService.history_id = "99"
        asyncio.run(sync_mailbox(_Session(), uuid4(), user_id))
        assert _FakeGmailClient.calls[0]["history_id"] == "99"

    def test_force_full_ignores_the_cursor(self):
        user_id = uuid4()
        _integration_for(user_id)
        _FakeIntegrationService.history_id = "99"
        asyncio.run(sync_mailbox(_Session(), uuid4(), user_id, force_full=True))
        assert _FakeGmailClient.calls[0]["history_id"] is None

    def test_an_invalid_cursor_falls_back_to_a_full_list(self):
        user_id = uuid4()
        _integration_for(user_id)
        _FakeIntegrationService.history_id = "99"
        calls = {"count": 0, "history_ids": []}
        original = _FakeGmailClient.list_messages

        def _fail_once(self, **kwargs):
            calls["count"] += 1
            calls["history_ids"].append(kwargs.get("history_id"))
            if calls["count"] == 1:
                raise GmailApiError(code="history_id_invalid", status_code=404)
            return original(self, **kwargs)

        _FakeGmailClient.list_messages = _fail_once  # type: ignore[method-assign]
        try:
            result = asyncio.run(sync_mailbox(_Session(), uuid4(), user_id))
        finally:
            _FakeGmailClient.list_messages = original  # type: ignore[method-assign]
        assert result.status == "synced"
        assert calls["history_ids"] == ["99", None]
        # The rejected cursor is replaced by a fresh, valid one - never retained.
        assert _FakeIntegrationService.updates[-1]["history_id"] == "1000"
        assert _FakeIntegrationService.updates[-1].get("clear_history_id") is not True

    def test_provider_failure_increments_the_error_counter_and_raises(self):
        user_id = uuid4()
        _integration_for(user_id)
        _FakeGmailClient.error = GmailApiError(code="provider_error", status_code=500)
        with pytest.raises(EmailSyncError) as error:
            asyncio.run(sync_mailbox(_Session(), uuid4(), user_id))
        assert error.value.code == "gmail_unavailable"
        assert error.value.status_code == 503
        assert _FakeIntegrationService.updates[-1]["increment_errors"] is True

    def test_timeout_increments_the_error_counter_and_raises(self):
        user_id = uuid4()
        _integration_for(user_id)
        _FakeGmailClient.error = TimeoutError("slow")
        with pytest.raises(EmailSyncError):
            asyncio.run(sync_mailbox(_Session(), uuid4(), user_id))
        assert _FakeIntegrationService.updates[-1]["increment_errors"] is True

    def test_checkpoint_never_advances_when_persistence_fails(self, monkeypatch):
        user_id = uuid4()
        _integration_for(user_id)

        async def _fail(*_args, **_kwargs):
            raise RuntimeError("database unavailable")

        monkeypatch.setattr(module, "_upsert_records", _fail)
        session = _Session()
        with pytest.raises(EmailSyncError) as error:
            asyncio.run(sync_mailbox(session, uuid4(), user_id))

        assert error.value.code == "email_store_unavailable"
        assert session.rollbacks == 1
        assert all("history_id" not in update for update in _FakeIntegrationService.updates)
        assert _FakeIntegrationService.updates[-1]["increment_errors"] is True

    def test_a_provider_failure_does_not_persist_records(self):
        user_id = uuid4()
        _integration_for(user_id)
        _FakeGmailClient.error = GmailApiError(code="provider_error", status_code=503)
        session = _Session()
        with pytest.raises(EmailSyncError):
            asyncio.run(sync_mailbox(session, uuid4(), user_id))
        assert session.commits == 0


class TestCheckpointSafety:
    """H-3 / M-1: a partial or cursorless sync never records false progress."""

    def test_an_incomplete_sync_does_not_advance_the_checkpoint(self):
        user_id = uuid4()
        _integration_for(user_id)
        _FakeGmailClient.pages = [
            {"messages": [{"id": "gmail-1"}], "next_page_token": "next"}
        ]
        session = _Session()

        result = asyncio.run(sync_mailbox(session, uuid4(), user_id))

        assert result.status == "incomplete"
        assert result.reason == "page_bound_reached"
        assert result.history_id is None
        # The pages that were read are persisted (and idempotent on retry)...
        assert session.commits == 1
        # ...but no cursor is recorded, so the remaining changes are replayed.
        assert all("history_id" not in update for update in _FakeIntegrationService.updates)

    def test_an_incomplete_sync_repeats_safely_on_retry(self):
        user_id = uuid4()
        _integration_for(user_id)
        _FakeGmailClient.pages = [
            {"messages": [{"id": "gmail-1"}], "next_page_token": "next"}
        ]
        for _ in range(2):
            result = asyncio.run(sync_mailbox(_Session(), uuid4(), user_id))
            assert result.status == "incomplete"
        assert all("history_id" not in update for update in _FakeIntegrationService.updates)

    def test_a_provider_failure_midway_through_pagination_preserves_the_checkpoint(self):
        user_id = uuid4()
        _integration_for(user_id)
        _FakeGmailClient.pages = [
            {"messages": [{"id": "gmail-1"}], "next_page_token": "next"}
        ]
        original = _FakeGmailClient.list_messages
        calls = {"count": 0}

        def _fail_second(self, **kwargs):
            calls["count"] += 1
            if calls["count"] == 2:
                raise GmailApiError(code="provider_error", status_code=500)
            return original(self, **kwargs)

        _FakeGmailClient.list_messages = _fail_second  # type: ignore[method-assign]
        try:
            with pytest.raises(EmailSyncError):
                asyncio.run(sync_mailbox(_Session(), uuid4(), user_id))
        finally:
            _FakeGmailClient.list_messages = original  # type: ignore[method-assign]

        assert all("history_id" not in update for update in _FakeIntegrationService.updates)
        assert _FakeIntegrationService.updates[-1]["increment_errors"] is True

    def test_the_initial_checkpoint_is_established_from_the_profile(self):
        user_id = uuid4()
        _integration_for(user_id)
        result = asyncio.run(sync_mailbox(_Session(), uuid4(), user_id))
        assert result.status == "synced"
        assert result.history_id == "1000"

    def test_an_unavailable_profile_degrades_instead_of_inventing_a_cursor(self):
        user_id = uuid4()
        _integration_for(user_id)
        _FakeGmailClient.profile_history_id = None
        session = _Session()

        result = asyncio.run(sync_mailbox(session, uuid4(), user_id))

        assert result.status == "degraded"
        assert result.reason == "checkpoint_unavailable"
        assert result.history_id is None
        # Records are still stored; only the cursor is withheld.
        assert session.commits == 1
        assert _FakeIntegrationService.updates[-1].get("history_id") is None
        assert _FakeIntegrationService.updates[-1].get("clear_history_id") is not True

    def test_a_cursorless_fallback_clears_the_rejected_cursor(self):
        user_id = uuid4()
        _integration_for(user_id)
        _FakeIntegrationService.history_id = "99"
        _FakeGmailClient.profile_history_id = None
        original = _FakeGmailClient.list_messages
        calls = {"count": 0}

        def _fail_once(self, **kwargs):
            calls["count"] += 1
            if calls["count"] == 1:
                raise GmailApiError(code="history_id_invalid", status_code=404)
            return original(self, **kwargs)

        _FakeGmailClient.list_messages = _fail_once  # type: ignore[method-assign]
        try:
            result = asyncio.run(sync_mailbox(_Session(), uuid4(), user_id))
        finally:
            _FakeGmailClient.list_messages = original  # type: ignore[method-assign]

        assert result.status == "degraded"
        # The known-invalid cursor must not survive the fallback.
        assert _FakeIntegrationService.updates[-1]["clear_history_id"] is True


class TestUpsertCounting:
    def test_counts_inserted_updated_and_reclassified(self):
        organization_id, user_id = uuid4(), uuid4()
        first = build_record_values(
            organization_id=organization_id,
            user_id=user_id,
            message=_normalized(),
            now=datetime.now(UTC),
        )
        unchanged = dict(first)
        changed_source = dict(RAW_MESSAGE)
        changed_source["snippet"] = "Completely different content"
        changed = build_record_values(
            organization_id=organization_id,
            user_id=user_id,
            message=_normalized(changed_source),
            now=datetime.now(UTC),
        )
        changed["gmail_id"] = "gmail-2"

        session = _Session(existing={"gmail-1": first["content_fingerprint"]})
        inserted, updated, reclassified = asyncio.run(
            module._upsert_records(session, [unchanged, changed])
        )
        # gmail-2 is new, gmail-1 is unchanged, so nothing needs reclassifying.
        assert (inserted, updated, reclassified) == (1, 1, 0)
        assert session.executed  # the upsert statement was issued

    def test_changed_content_on_an_existing_record_is_reclassified(self):
        organization_id, user_id = uuid4(), uuid4()
        original = build_record_values(
            organization_id=organization_id,
            user_id=user_id,
            message=_normalized(),
            now=datetime.now(UTC),
        )
        changed_source = dict(RAW_MESSAGE)
        changed_source["snippet"] = "Please send the signed contract"
        changed = build_record_values(
            organization_id=organization_id,
            user_id=user_id,
            message=_normalized(changed_source),
            now=datetime.now(UTC),
        )
        assert changed["content_fingerprint"] != original["content_fingerprint"]

        session = _Session(existing={"gmail-1": original["content_fingerprint"]})
        inserted, updated, reclassified = asyncio.run(
            module._upsert_records(session, [changed])
        )
        assert (inserted, updated, reclassified) == (0, 1, 1)

    def test_empty_batch_is_a_noop(self):
        session = _Session()
        assert asyncio.run(module._upsert_records(session, [])) == (0, 0, 0)
        assert session.executed == []


class TestMailboxOwnership:
    """M-2: the mailbox is part of the record's identity."""

    def _record(self, organization_id: UUID, user_id: UUID) -> dict[str, Any]:
        return build_record_values(
            organization_id=organization_id,
            user_id=user_id,
            message=_normalized(),
            now=datetime.now(UTC),
        )

    def test_the_existing_record_lookup_is_mailbox_scoped(self):
        organization_id, user_id = uuid4(), uuid4()
        session = _Session()
        asyncio.run(module._upsert_records(session, [self._record(organization_id, user_id)]))
        lookup = str(session.executed[0])
        assert "email_records.organization_id" in lookup
        assert "email_records.user_id" in lookup

    def test_the_upsert_conflict_key_includes_the_mailbox(self):
        organization_id, user_id = uuid4(), uuid4()
        session = _Session()
        asyncio.run(module._upsert_records(session, [self._record(organization_id, user_id)]))
        from sqlalchemy.dialects import postgresql

        sql = str(session.executed[-1].compile(dialect=postgresql.dialect()))
        assert "ON CONFLICT (organization_id, user_id, gmail_id) DO UPDATE" in sql
        # Ownership is part of the key, so it can never be rewritten by an upsert
        # from another mailbox.
        assert "user_id = excluded.user_id" not in sql

    def test_two_mailboxes_keep_independent_rows_for_the_same_message(self):
        organization_id = uuid4()
        first_user, second_user = uuid4(), uuid4()
        first = self._record(organization_id, first_user)
        second = self._record(organization_id, second_user)

        first_session, second_session = _Session(), _Session()
        asyncio.run(module._upsert_records(first_session, [first]))
        asyncio.run(module._upsert_records(second_session, [second]))

        # Same message id, different mailboxes: neither sync claims the other's row.
        assert first["gmail_id"] == second["gmail_id"]
        assert first["user_id"] != second["user_id"]
        assert first["content_fingerprint"] == second["content_fingerprint"]
        assert "email_records.user_id" in str(second_session.executed[0])


class TestStoredReadPath:
    def test_maps_stored_records_onto_the_preview_contract(self):
        record = SimpleNamespace(
            gmail_id="gmail-1",
            thread_id="thread-1",
            sender="founder@example.com",
            subject="Please approve",
            date_header="Tue, 14 Nov 2023 10:00:00 +0000",
            received_at=datetime(2023, 11, 14, 10, tzinfo=UTC),
            snippet="Please approve the budget",
            internal_date="1700000000000",
            category="awaiting_founders_action",
            classification={
                "message_id": "gmail-1",
                "category": "awaiting_founders_action",
                "confidence": 0.8,
                "reasoning": "Direct request.",
                "requires_action": True,
                "action_owner": "founder",
                "metadata": {},
            },
        )
        item = record_to_preview_item(record)
        assert item.id == "gmail-1"
        assert item.category == "awaiting_founders_action"
        assert item.classification.reasoning == "Direct request."
        assert item.received_at == datetime(2023, 11, 14, 10, tzinfo=UTC)

    def test_read_rejects_invalid_limits(self):
        with pytest.raises(EmailSyncError):
            asyncio.run(read_stored_emails(_Session(), uuid4(), uuid4(), limit=0))

    def test_read_returns_an_empty_list_for_an_empty_mailbox(self):
        assert asyncio.run(read_stored_emails(_Session(), uuid4(), uuid4())) == []


class TestAdaptivePaging:
    """Adaptive paging: bounded per invocation, resumable across invocations."""

    def test_skipping_records_no_resume_point(self):
        user_id = uuid4()
        _FakeIntegrationService.integration = None
        result = asyncio.run(sync_mailbox(_Session(), uuid4(), user_id))
        assert result.status == "skipped"
        assert result.pages_read == 0 and result.more_pending is False

    def test_a_backlog_smaller_than_the_budget_completes(self):
        user_id = uuid4()
        _integration_for(user_id)
        _serve_backlog(2)
        session = _Session()

        result = asyncio.run(sync_mailbox(session, uuid4(), user_id))

        assert result.status == "synced"
        assert result.pages_read == 2
        assert result.more_pending is False
        assert _FakeIntegrationService.continuation_token is None
        assert session.commits == 1

    def test_a_backlog_equal_to_the_budget_completes_in_one_invocation(self):
        user_id = uuid4()
        _integration_for(user_id)
        _serve_backlog(module.EMAIL_SYNC_MAX_PAGES)

        result = asyncio.run(sync_mailbox(_Session(), uuid4(), user_id))

        assert result.status == "synced"
        assert result.pages_read == module.EMAIL_SYNC_MAX_PAGES
        assert result.more_pending is False

    def test_a_backlog_larger_than_the_budget_stores_a_resume_point(self):
        user_id = uuid4()
        _integration_for(user_id)
        _serve_backlog(6)

        result = asyncio.run(sync_mailbox(_Session(), uuid4(), user_id))

        assert result.status == "incomplete"
        assert result.reason == "page_bound_reached"
        assert result.more_pending is True
        assert result.pages_read == module.EMAIL_SYNC_MAX_PAGES
        # The unread page is recorded so the next invocation continues there.
        resume = module.EMAIL_SYNC_MAX_PAGES - 1
        assert _FakeIntegrationService.continuation_token == f"token-{resume}"
        assert _FakeIntegrationService.continuation_mode == "full"
        # The checkpoint is the baseline captured before the first page, and it is
        # deliberately not committed while pages remain.
        assert _FakeIntegrationService.continuation_checkpoint == "1000"
        assert _FakeIntegrationService.history_id is None

    def test_multiple_invocations_complete_a_backlog_without_repeating_pages(self):
        user_id = uuid4()
        _integration_for(user_id)
        _serve_backlog(10)

        results = [
            asyncio.run(sync_mailbox(_Session(), uuid4(), user_id)) for _ in range(3)
        ]

        assert [item.status for item in results] == ["incomplete", "incomplete", "synced"]
        assert [item.more_pending for item in results] == [True, True, False]
        # Every page was read exactly once: progress, not repetition.
        assert len(_FakeGmailClient.calls) == 10
        assert _FakeGmailClient.calls[0]["page_token"] is None
        assert _FakeGmailClient.calls[module.EMAIL_SYNC_MAX_PAGES]["page_token"] == "token-3"
        # The checkpoint advances only on the invocation that finishes the backlog.
        assert _FakeIntegrationService.history_id == "1000"
        assert _FakeIntegrationService.continuation_token is None

    def test_a_resumed_read_reuses_the_original_baseline(self):
        user_id = uuid4()
        _integration_for(user_id)
        _serve_backlog(6)
        asyncio.run(sync_mailbox(_Session(), uuid4(), user_id))

        # The profile moves on while the backlog is being drained.
        _FakeGmailClient.profile_history_id = "2500"
        asyncio.run(sync_mailbox(_Session(), uuid4(), user_id))

        # Resuming must not adopt the newer head: that would skip every change
        # that arrived between the first page and the resume.
        assert _FakeIntegrationService.history_id == "1000"

    def test_an_interrupted_resume_write_re_reads_instead_of_skipping(self):
        user_id = uuid4()
        _integration_for(user_id)
        _serve_backlog(8)
        session = _Session()
        original = _FakeIntegrationService.update_sync_state

        async def _fail_continuation(self, **kwargs: Any) -> None:
            if kwargs.get("continuation_token"):
                raise RuntimeError("sync state store unavailable")
            await original(self, **kwargs)

        _FakeIntegrationService.update_sync_state = _fail_continuation  # type: ignore[method-assign]
        try:
            with pytest.raises(RuntimeError):
                asyncio.run(sync_mailbox(session, uuid4(), user_id))
        finally:
            _FakeIntegrationService.update_sync_state = original  # type: ignore[method-assign]

        # The page batch is durable, but no resume point was recorded.
        assert session.commits == 1
        assert _FakeIntegrationService.continuation_token is None
        # So the retry restarts from the beginning: repeated work, never a skip.
        _FakeGmailClient.calls.clear()
        asyncio.run(sync_mailbox(_Session(), uuid4(), user_id))
        assert _FakeGmailClient.calls[0]["page_token"] is None

    def test_a_rejected_continuation_token_restarts_the_read(self):
        user_id = uuid4()
        _integration_for(user_id)
        _FakeIntegrationService.continuation_mode = "full"
        _FakeIntegrationService.continuation_token = "expired"
        _FakeIntegrationService.continuation_checkpoint = "1000"
        _FakeGmailClient.pages_by_token = {None: {"messages": [{"id": "gmail-1"}]}}
        original = _FakeGmailClient.list_messages
        tokens: list[Any] = []

        def _reject_stale(self, **kwargs: Any):
            tokens.append(kwargs.get("page_token"))
            if kwargs.get("page_token") == "expired":
                raise GmailApiError(code="page_token_invalid", status_code=400)
            return original(self, **kwargs)

        _FakeGmailClient.list_messages = _reject_stale  # type: ignore[method-assign]
        try:
            result = asyncio.run(sync_mailbox(_Session(), uuid4(), user_id))
        finally:
            _FakeGmailClient.list_messages = original  # type: ignore[method-assign]

        assert result.status == "synced"
        assert tokens[0] == "expired"
        # The read restarted from the beginning rather than retrying the token.
        assert tokens[1] is None
        assert _FakeIntegrationService.continuation_token is None
        assert _FakeIntegrationService.history_id == "1000"

    def test_an_expired_history_cursor_mid_scan_restarts_as_a_full_read(self):
        user_id = uuid4()
        _integration_for(user_id)
        _FakeIntegrationService.continuation_mode = "incremental"
        _FakeIntegrationService.continuation_token = "token-1"
        _FakeIntegrationService.continuation_cursor = "77"
        _FakeGmailClient.pages_by_token = {None: {"messages": [{"id": "gmail-1"}]}}
        original = _FakeGmailClient.list_messages
        cursors: list[Any] = []

        def _reject_cursor(self, **kwargs: Any):
            cursors.append(kwargs.get("history_id"))
            if kwargs.get("history_id") == "77":
                raise GmailApiError(code="history_id_invalid", status_code=404)
            return original(self, **kwargs)

        _FakeGmailClient.list_messages = _reject_cursor  # type: ignore[method-assign]
        try:
            result = asyncio.run(sync_mailbox(_Session(), uuid4(), user_id))
        finally:
            _FakeGmailClient.list_messages = original  # type: ignore[method-assign]

        assert result.status == "synced"
        # The unusable history query is abandoned for a full listing.
        assert cursors[0] == "77"
        assert cursors[1] is None
        assert _FakeIntegrationService.history_id == "1000"
        assert _FakeIntegrationService.continuation_token is None

    def test_a_rate_limited_read_preserves_the_resume_point(self):
        user_id = uuid4()
        _integration_for(user_id)
        _FakeIntegrationService.continuation_mode = "full"
        _FakeIntegrationService.continuation_token = "token-2"
        _FakeIntegrationService.continuation_checkpoint = "1000"
        _FakeGmailClient.error = GmailApiError(code="provider_error", status_code=429)

        with pytest.raises(EmailSyncError) as error:
            asyncio.run(sync_mailbox(_Session(), uuid4(), user_id))

        assert error.value.code == "gmail_unavailable"
        assert _FakeIntegrationService.updates[-1]["increment_errors"] is True
        # A transient failure keeps the pending read: the next attempt resumes.
        assert _FakeIntegrationService.continuation_token == "token-2"
        assert all("clear_continuation" not in item for item in _FakeIntegrationService.updates)

    def test_a_timed_out_read_preserves_the_resume_point_and_the_client(self):
        user_id = uuid4()
        _integration_for(user_id)
        _FakeIntegrationService.continuation_mode = "full"
        _FakeIntegrationService.continuation_token = "token-2"
        _FakeGmailClient.error = TimeoutError("slow")

        with pytest.raises(EmailSyncError):
            asyncio.run(sync_mailbox(_Session(), uuid4(), user_id))

        assert _FakeIntegrationService.continuation_token == "token-2"
        # The worker thread still owns the transport; closing it would race.
        assert _FakeGmailClient.closed == 0

    def test_a_persistence_failure_records_no_resume_point(self, monkeypatch):
        user_id = uuid4()
        _integration_for(user_id)
        _serve_backlog(6)

        async def _fail(*_args: Any, **_kwargs: Any) -> None:
            raise RuntimeError("database unavailable")

        monkeypatch.setattr(module, "_upsert_records", _fail)
        with pytest.raises(EmailSyncError):
            asyncio.run(sync_mailbox(_Session(), uuid4(), user_id))

        # Nothing was persisted, so nothing may be marked as read.
        assert _FakeIntegrationService.continuation_token is None
        assert all("continuation_token" not in item for item in _FakeIntegrationService.updates)

    def test_re_reading_a_stored_page_is_idempotent(self):
        user_id = uuid4()
        _integration_for(user_id)
        _FakeIntegrationService.continuation_mode = "full"
        _FakeIntegrationService.continuation_token = "expired"
        _FakeIntegrationService.continuation_checkpoint = "1000"
        _FakeGmailClient.pages_by_token = {None: {"messages": [{"id": "gmail-1"}]}}
        original = _FakeGmailClient.list_messages

        def _reject_stale(self, **kwargs: Any):
            if kwargs.get("page_token") == "expired":
                raise GmailApiError(code="page_token_invalid", status_code=400)
            return original(self, **kwargs)

        session = _Session(existing={"gmail-1": content_fingerprint_for(_normalized())})
        _FakeGmailClient.list_messages = _reject_stale  # type: ignore[method-assign]
        try:
            result = asyncio.run(sync_mailbox(session, uuid4(), user_id))
        finally:
            _FakeGmailClient.list_messages = original  # type: ignore[method-assign]

        # The same page was delivered twice; it updates, it never duplicates.
        assert (result.imported, result.updated) == (0, 1)

    def test_the_sync_locks_the_state_row_for_its_duration(self):
        user_id = uuid4()
        _integration_for(user_id)
        asyncio.run(sync_mailbox(_Session(), uuid4(), user_id))
        assert _FakeIntegrationService.lock_requested is True

    def test_an_older_checkpoint_never_replaces_a_newer_one(self):
        user_id = uuid4()
        _integration_for(user_id)
        # A newer sync already committed this checkpoint.
        _FakeIntegrationService.history_id = "2000"
        # This slower run captured an earlier baseline and finishes afterwards.
        _FakeGmailClient.profile_history_id = "1500"

        result = asyncio.run(sync_mailbox(_Session(), uuid4(), user_id, force_full=True))

        assert result.status == "synced"
        assert result.history_id == "2000"
        assert _FakeIntegrationService.history_id == "2000"
        assert _FakeIntegrationService.updates[-1]["history_id"] == "2000"

    def test_full_and_incremental_reads_use_their_own_cursors(self):
        user_id = uuid4()
        _integration_for(user_id)
        _FakeIntegrationService.history_id = "99"
        _serve_backlog(2)

        asyncio.run(sync_mailbox(_Session(), uuid4(), user_id))
        assert _FakeGmailClient.calls[0]["history_id"] == "99"

        _FakeGmailClient.calls.clear()
        asyncio.run(sync_mailbox(_Session(), uuid4(), user_id, force_full=True))
        assert _FakeGmailClient.calls[0]["history_id"] is None


class TestContinuationState:
    """Stored continuation state is validated before it is trusted."""

    def _pending(self, *, mode: str = "full", token: str = "token-0", cursor=None) -> None:
        _FakeIntegrationService.continuation_mode = mode
        _FakeIntegrationService.continuation_token = token
        _FakeIntegrationService.continuation_cursor = cursor
        _FakeIntegrationService.continuation_checkpoint = "1000"
        _FakeIntegrationService.continuation_started_at = datetime.now(UTC)

    def test_a_pending_full_read_records_the_baseline_it_must_commit(self):
        user_id = uuid4()
        _integration_for(user_id)
        _serve_backlog(6)
        asyncio.run(sync_mailbox(_Session(), uuid4(), user_id))

        update = _FakeIntegrationService.updates[-1]
        assert update["continuation_mode"] == "full"
        assert update["continuation_checkpoint"] == "1000"
        assert update["continuation_cursor"] is None
        assert "history_id" not in update

    def test_a_pending_incremental_read_keeps_its_query_cursor(self):
        user_id = uuid4()
        _integration_for(user_id)
        self._pending(mode="incremental", cursor="77")
        _serve_backlog(6)

        result = asyncio.run(sync_mailbox(_Session(), uuid4(), user_id))

        assert result.status == "incomplete"
        # The history query is resumed against the same startHistoryId.
        assert _FakeGmailClient.calls[0]["history_id"] == "77"
        assert _FakeGmailClient.calls[0]["page_token"] == "token-0"
        update = _FakeIntegrationService.updates[-1]
        assert update["continuation_cursor"] == "77"
        assert update["continuation_checkpoint"] is None

    def test_a_stale_continuation_is_discarded_instead_of_resumed(self):
        user_id = uuid4()
        _integration_for(user_id)
        self._pending()
        _FakeIntegrationService.continuation_started_at = datetime.now(UTC) - timedelta(hours=7)
        _serve_backlog(2)

        result = asyncio.run(sync_mailbox(_Session(), uuid4(), user_id))

        assert result.status == "synced"
        assert _FakeGmailClient.calls[0]["page_token"] is None

    def test_an_incremental_continuation_without_a_cursor_is_ignored(self):
        user_id = uuid4()
        _integration_for(user_id)
        self._pending(mode="incremental", cursor=None)
        _serve_backlog(2)

        result = asyncio.run(sync_mailbox(_Session(), uuid4(), user_id))

        # Without the query it was issued against the token cannot be replayed.
        assert _FakeGmailClient.calls[0]["page_token"] is None
        assert _FakeGmailClient.calls[0]["history_id"] is None
        assert result.status == "synced"

    def test_an_unknown_continuation_mode_is_ignored(self):
        user_id = uuid4()
        _integration_for(user_id)
        self._pending(mode="banana")
        _serve_backlog(2)

        result = asyncio.run(sync_mailbox(_Session(), uuid4(), user_id))

        assert _FakeGmailClient.calls[0]["page_token"] is None
        assert result.status == "synced"

    def test_force_full_discards_a_pending_read(self):
        user_id = uuid4()
        _integration_for(user_id)
        self._pending()
        _serve_backlog(6)

        asyncio.run(sync_mailbox(_Session(), uuid4(), user_id, force_full=True))

        assert _FakeGmailClient.calls[0]["page_token"] is None


class TestContinuationIsolation:
    """A resume point belongs to one mailbox only."""

    def test_one_mailboxes_resume_point_is_never_used_by_another(self, monkeypatch):
        organization_id = uuid4()
        first, second = uuid4(), uuid4()

        class _PerMailbox(_FakeIntegrationService):
            state: dict[UUID, dict[str, Any]] = {}

            def _row(self) -> SimpleNamespace:
                stored = type(self).state.setdefault(self.user_id, {})
                return SimpleNamespace(
                    history_id=stored.get("history_id"),
                    continuation_mode=stored.get("continuation_mode"),
                    continuation_token=stored.get("continuation_token"),
                    continuation_cursor=stored.get("continuation_cursor"),
                    continuation_checkpoint=stored.get("continuation_checkpoint"),
                    continuation_started_at=stored.get("continuation_started_at"),
                )

            async def get_sync_state(
                self, service: str, organization_id: UUID, **kwargs: Any
            ) -> Any:
                type(self).lock_requested = kwargs.get("lock", False)
                return self._row()

            async def update_sync_state(self, **kwargs: Any) -> None:
                type(self).updates.append(kwargs)
                stored = type(self).state.setdefault(self.user_id, {})
                if kwargs.get("clear_continuation"):
                    for key in list(stored):
                        if key.startswith("continuation_"):
                            stored.pop(key)
                elif kwargs.get("continuation_mode") and kwargs.get("continuation_token"):
                    for key in (
                        "continuation_mode",
                        "continuation_token",
                        "continuation_cursor",
                        "continuation_checkpoint",
                        "continuation_started_at",
                    ):
                        stored[key] = kwargs.get(key)
                if kwargs.get("history_id") is not None:
                    stored["history_id"] = kwargs["history_id"]

        monkeypatch.setattr(module, "IntegrationService", _PerMailbox)
        _PerMailbox.state.clear()

        _integration_for(first)
        _serve_backlog(6)
        first_result = asyncio.run(sync_mailbox(_Session(), organization_id, first))

        assert first_result.status == "incomplete"
        assert _PerMailbox.state[first]["continuation_token"] == "token-3"

        # The second mailbox has its own state row and starts from its own start.
        _integration_for(second)
        _FakeGmailClient.calls.clear()
        _FakeGmailClient.pages_by_token = {None: {"messages": [{"id": "gmail-1"}]}}
        second_result = asyncio.run(sync_mailbox(_Session(), organization_id, second))

        assert second_result.status == "synced"
        assert _FakeGmailClient.calls[0]["page_token"] is None
        # The first mailbox's pending read is untouched by the second's sync.
        assert _PerMailbox.state[first]["continuation_token"] == "token-3"
        assert "continuation_token" not in _PerMailbox.state[second]


class TestGmailClientPageTokenClassification:
    """An unusable page token is a distinct outcome from a transient failure."""

    def test_an_expired_page_token_is_classified_for_a_restart(self):
        from unittest.mock import MagicMock

        from googleapiclient.errors import HttpError

        from app.integrations.gmail_client import GmailClient

        client = GmailClient("tok", "ref", object())
        service = MagicMock()
        response = MagicMock()
        response.status = 400
        service.users.return_value.messages.return_value.list.return_value.execute.side_effect = (
            HttpError(response, b"Invalid page token")
        )
        client._service = service
        client._refresh_if_needed = MagicMock()  # type: ignore[method-assign]

        with pytest.raises(GmailApiError) as error:
            client.list_messages(page_token="expired")

        assert error.value.code == "page_token_invalid"
        assert error.value.status_code == 400


class TestEmailSyncDatabaseGated:
    """Controlled PostgreSQL coverage. Skipped without ACTFLOW_TEST_DATABASE_URL."""

    def test_incremental_sync_idempotency_and_tenant_isolation(self, database_engine):
        from sqlalchemy import func, select
        from sqlalchemy.ext.asyncio import async_sessionmaker

        from app.db.models import EmailRecord, Organization, User

        async def seed():
            factory = async_sessionmaker(database_engine, expire_on_commit=False)
            async with factory() as session:
                org = Organization(name="Email Org", slug=f"email-{uuid4().hex}")
                other = Organization(name="Other Email", slug=f"other-email-{uuid4().hex}")
                session.add_all([org, other])
                await session.flush()
                actor = User(
                    email=f"mailbox-{uuid4().hex}@example.com",
                    password_hash="hash",
                    display_name="Mailbox",
                    status="active",
                )
                session.add(actor)
                await session.commit()
                return org.id, other.id, actor.id

        org_id, other_id, actor_id = asyncio.run(seed())

        async def store(organization_id, now):
            factory = async_sessionmaker(database_engine, expire_on_commit=False)
            async with factory() as session:
                values = build_record_values(
                    organization_id=organization_id,
                    user_id=actor_id,
                    message=_normalized(),
                    now=now,
                )
                await module._upsert_records(session, [values])
                await session.commit()

        now = datetime.now(UTC)
        asyncio.run(store(org_id, now))
        asyncio.run(store(org_id, now))
        asyncio.run(store(other_id, now))

        async def counts():
            factory = async_sessionmaker(database_engine, expire_on_commit=False)
            async with factory() as session:
                return await session.scalar(
                    select(func.count()).select_from(EmailRecord)
                )

        assert asyncio.run(counts()) == 2

        async def read(organization_id):
            factory = async_sessionmaker(database_engine, expire_on_commit=False)
            async with factory() as session:
                return await read_stored_emails(
                    session, organization_id, actor_id, limit=10
                )

        mine = asyncio.run(read(org_id))
        foreign = asyncio.run(read(other_id))
        assert [item.id for item in mine] == ["gmail-1"]
        assert foreign == []

        async def relabel():
            factory = async_sessionmaker(database_engine, expire_on_commit=False)
            async with factory() as session:
                changed = dict(RAW_MESSAGE)
                changed["snippet"] = "Please send the signed contract"
                values = build_record_values(
                    organization_id=org_id,
                    user_id=actor_id,
                    message=_normalized(changed),
                    now=datetime.now(UTC) + timedelta(minutes=1),
                )
                inserted, updated, reclassified = await module._upsert_records(
                    session, [values]
                )
                await session.commit()
                return inserted, updated, reclassified

        assert asyncio.run(relabel()) == (0, 1, 1)
        assert asyncio.run(counts()) == 2
