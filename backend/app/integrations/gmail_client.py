"""Gmail API client wrapper for mailbox access.

Handles token refresh, pagination, message listing, message content retrieval,
draft creation and approved sends using the official Google API Python client.

Security properties:
- Access tokens are refreshed automatically when expired.
- Refreshed tokens can be persisted back to the database via the on_token_refresh callback.
- Supports Gmail history-based incremental synchronization.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from google.auth.exceptions import RefreshError
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import Resource, build
from googleapiclient.errors import HttpError

from app.core.config import get_settings
from app.integrations.google_transport import authorized_http, refresh_credentials


class GmailApiError(RuntimeError):
    """Raised when the Gmail API returns an error."""

    def __init__(
        self,
        message: str = "Gmail data is unavailable.",
        *,
        code: str = "provider_error",
        status_code: int | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


def _write_error_code(exc: HttpError) -> str:
    """Classify a Gmail write failure without treating it as success."""
    status = exc.resp.status
    if status == 401:
        return "reauthorization_required"
    if status == 403:
        return "insufficient_permission"
    if status == 429:
        return "rate_limited"
    if status >= 500:
        return "provider_unavailable"
    return "provider_error"


# Scopes required by the Gmail client. Write scopes are only exercised after an
# explicit, parameter-bound approval; read-only operations continue to work for
# accounts that granted only ``gmail.readonly``.
GMAIL_SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.compose",
]


# Token refresh callback type: receives the new access token and optional expiry.
TokenRefreshCallback = Callable[[str, datetime | None], None]


class GmailClient:
    """Thin wrapper over the Gmail API v1 for read-only operations.

    Scopes: https://www.googleapis.com/auth/gmail.readonly
    """

    def __init__(
        self,
        access_token: str,
        refresh_token: str | None,
        fernet: Any,
        *,
        on_token_refresh: TokenRefreshCallback | None = None,
        token_expires_at: datetime | None = None,
        credentials: Credentials | None = None,
    ) -> None:
        self._access_token = access_token
        self._refresh_token = refresh_token
        self._fernet = fernet
        self._on_token_refresh = on_token_refresh
        self._service = None
        self._credentials = credentials
        self._token_expires_at = token_expires_at

    def _get_credentials(self) -> Credentials:
        if self._credentials is None:
            settings = get_settings()
            expiry = self._token_expires_at
            if expiry is not None and expiry.tzinfo is not None:
                expiry = expiry.astimezone(UTC).replace(tzinfo=None)
            self._credentials = Credentials(
                token=self._access_token,
                refresh_token=self._refresh_token,
                token_uri="https://oauth2.googleapis.com/token",
                client_id=settings.google_client_id,
                client_secret=settings.google_client_secret,
                expiry=expiry,
                scopes=GMAIL_SCOPES,
            )
        return self._credentials

    def _build_service(self) -> Resource:
        if self._service is None:
            self._service = build(
                "gmail", "v1", http=authorized_http(self._get_credentials()), cache_discovery=False
            )
        return self._service

    def _refresh_if_needed(self) -> None:
        """Refresh the access token if it has expired.

        If a token refresh callback is configured, the new access token and
        expiry are passed to it so the caller can persist them to the database.
        """
        creds = self._get_credentials()
        if creds.expired:
            if not creds.refresh_token:
                raise GmailApiError(
                    "Reconnect Google to access Gmail.", code="reauthorization_required"
                )
            try:
                refresh_credentials(creds)
            except RefreshError:
                raise GmailApiError(
                    "Reconnect Google to access Gmail.", code="reauthorization_required"
                ) from None
            new_token = creds.token
            if new_token is not None:
                self._access_token = new_token
            self._service = None
            if self._on_token_refresh is not None and new_token is not None:
                self._on_token_refresh(new_token, creds.expiry)

    def list_messages(
        self,
        *,
        max_results: int = 10,
        page_token: str | None = None,
        query: str | None = None,
        label_ids: list[str] | None = None,
        history_id: str | None = None,
    ) -> dict[str, object]:
        """List Gmail messages with pagination.

        Supports incremental synchronization using the Gmail history_id parameter.
        When history_id is provided, only messages changed since that history ID
        are returned.

        Returns a dict with `messages` (list of message metadata) and
        `next_page_token` (optional) and `result_size_estimate`.
        """
        if not 1 <= max_results <= 500:
            raise ValueError("Gmail page size must be between 1 and 500")
        self._refresh_if_needed()
        service = self._build_service()
        try:
            kwargs: dict[str, Any] = {
                "userId": "me",
                "maxResults": max_results,
                "pageToken": page_token,
                "q": query,
                "labelIds": label_ids,
            }
            if history_id is not None:
                result = (
                    service.users()
                    .history()
                    .list(
                        userId="me",
                        startHistoryId=history_id,
                        maxResults=max_results,
                        pageToken=page_token,
                    )
                    .execute()
                )
                seen: dict[str, dict[str, object]] = {}
                deleted: set[str] = set()
                for entry in result.get("history", []):
                    for message in entry.get("messages", []):
                        if message.get("id"):
                            seen[str(message["id"])] = message
                    for change in entry.get("messagesDeleted", []):
                        message = change.get("message", {})
                        if message.get("id"):
                            deleted.add(str(message["id"]))
                    for kind in ("messagesAdded", "labelsAdded", "labelsRemoved"):
                        for change in entry.get(kind, []):
                            message = change.get("message", {})
                            if message.get("id"):
                                seen[str(message["id"])] = message
                return {
                    "messages": [message for key, message in seen.items() if key not in deleted],
                    "deleted_message_ids": sorted(deleted),
                    "next_page_token": result.get("nextPageToken"),
                    "history_id": result.get("historyId"),
                    "result_size_estimate": len(seen),
                }
            result = service.users().messages().list(**kwargs).execute()
            return {
                "messages": result.get("messages", []),
                "next_page_token": result.get("nextPageToken"),
                "result_size_estimate": result.get("resultSizeEstimate", 0),
                "history_id": result.get("historyId"),
            }
        except HttpError as exc:
            status = exc.resp.status
            if history_id is not None and status == 404:
                # The startHistoryId is no longer replayable by the provider.
                code = "history_id_invalid"
            elif page_token is not None and status == 400:
                # Gmail rejects an expired or unrelated page token with 400. It is
                # a distinct outcome: retrying the same token can never succeed,
                # so the caller must restart that read instead of backing off.
                code = "page_token_invalid"
            else:
                code = "provider_error"
            raise GmailApiError(code=code, status_code=status) from None

    def get_message(self, message_id: str, *, format: str = "metadata") -> dict[str, object]:
        """Get a single Gmail message by ID.

        `format` can be "metadata", "full", "minimal", or "raw".
        """
        self._refresh_if_needed()
        service = self._build_service()
        try:
            message = (
                service.users().messages().get(userId="me", id=message_id, format=format).execute()
            )
            return {
                "id": message.get("id"),
                "thread_id": message.get("threadId"),
                "label_ids": message.get("labelIds", []),
                "snippet": message.get("snippet", ""),
                "payload": message.get("payload", {}),
                "internal_date": message.get("internalDate"),
                "history_id": message.get("historyId"),
                "size_estimate": message.get("sizeEstimate"),
            }
        except HttpError as exc:
            raise GmailApiError(status_code=exc.resp.status) from None

    def send_message(
        self, raw: str, *, thread_id: str | None = None
    ) -> dict[str, object]:
        """Send a base64url-encoded RFC 822 message through Gmail.

        Requires the ``gmail.send`` scope on the connected account. A 401/403
        is surfaced as an authorization error rather than retried.
        """
        if not raw:
            raise ValueError("A raw message is required to send email")
        self._refresh_if_needed()
        service = self._build_service()
        body: dict[str, Any] = {"raw": raw}
        if thread_id:
            body["threadId"] = thread_id
        try:
            result = service.users().messages().send(userId="me", body=body).execute()
            return {
                "id": result.get("id"),
                "thread_id": result.get("threadId"),
                "label_ids": result.get("labelIds", []),
            }
        except HttpError as exc:
            raise GmailApiError(
                code=_write_error_code(exc), status_code=exc.resp.status
            ) from None

    def create_draft(
        self, raw: str, *, thread_id: str | None = None
    ) -> dict[str, object]:
        """Create a Gmail draft without sending it.

        Requires the ``gmail.compose`` scope on the connected account.
        """
        if not raw:
            raise ValueError("A raw message is required to create a draft")
        self._refresh_if_needed()
        service = self._build_service()
        message: dict[str, Any] = {"raw": raw}
        if thread_id:
            message["threadId"] = thread_id
        try:
            result = (
                service.users()
                .drafts()
                .create(userId="me", body={"message": message})
                .execute()
            )
            message_body = result.get("message", {})
            return {
                "id": result.get("id"),
                "message_id": message_body.get("id") if isinstance(message_body, dict) else None,
                "thread_id": message_body.get("threadId")
                if isinstance(message_body, dict)
                else None,
            }
        except HttpError as exc:
            raise GmailApiError(
                code=_write_error_code(exc), status_code=exc.resp.status
            ) from None

    def get_profile(self) -> dict[str, object]:
        """Get the Gmail profile for the authenticated user."""
        self._refresh_if_needed()
        service = self._build_service()
        try:
            profile = service.users().getProfile(userId="me").execute()
            return {
                "email_address": profile.get("emailAddress"),
                "messages_total": profile.get("messagesTotal", 0),
                "threads_total": profile.get("threadsTotal", 0),
                "history_id": profile.get("historyId"),
            }
        except HttpError as exc:
            raise GmailApiError(status_code=exc.resp.status) from None

    def close(self) -> None:
        if self._service is not None:
            self._service.close()
            self._service = None
