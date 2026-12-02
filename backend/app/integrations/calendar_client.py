"""Google Calendar API client wrapper for calendar access.

Handles token refresh, pagination, event listing and approved event writes using
the official Google API Python client.

Security properties:
- Access tokens are refreshed automatically when expired.
- Refreshed tokens can be persisted back to the database via the on_token_refresh callback.
- Invalid sync tokens are detected and signalled for full resync.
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


class CalendarApiError(RuntimeError):
    """Raised when the Calendar API returns an error."""

    def __init__(
        self,
        message: str = "Calendar data is unavailable.",
        *,
        code: str = "provider_error",
        status_code: int | None = None,
    ):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


def _write_error_code(exc: HttpError) -> str:
    """Classify a Calendar write failure without treating it as success."""
    status = exc.resp.status
    if status == 401:
        return "reauthorization_required"
    if status == 403:
        return "insufficient_permission"
    if status == 404:
        return "not_found"
    if status == 429:
        return "rate_limited"
    if status >= 500:
        return "provider_unavailable"
    return "provider_error"


# Scopes required by the Calendar client. ``calendar.events`` is only exercised
# after an explicit, parameter-bound approval.
CALENDAR_SCOPES = [
    "https://www.googleapis.com/auth/calendar.readonly",
    "https://www.googleapis.com/auth/calendar.events",
]


# Token refresh callback type: receives the new access token and optional expiry.
TokenRefreshCallback = Callable[[str, datetime | None], None]


class CalendarClient:
    """Thin wrapper over the Google Calendar API v3 for read-only operations.

    Scopes: https://www.googleapis.com/auth/calendar.readonly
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
                scopes=CALENDAR_SCOPES,
            )
        return self._credentials

    def _build_service(self) -> Resource:
        if self._service is None:
            self._service = build(
                "calendar",
                "v3",
                http=authorized_http(self._get_credentials()),
                cache_discovery=False,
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
                raise CalendarApiError(
                    "Reconnect Google to access Calendar.", code="reauthorization_required"
                )
            try:
                refresh_credentials(creds)
            except RefreshError:
                raise CalendarApiError(
                    "Reconnect Google to access Calendar.", code="reauthorization_required"
                ) from None
            new_token = creds.token
            if new_token is not None:
                self._access_token = new_token
            self._service = None
            if self._on_token_refresh is not None and new_token is not None:
                self._on_token_refresh(new_token, creds.expiry)

    def list_events(
        self,
        *,
        calendar_id: str = "primary",
        max_results: int = 10,
        page_token: str | None = None,
        time_min: str | None = None,
        time_max: str | None = None,
        sync_token: str | None = None,
    ) -> dict[str, object]:
        """List Calendar events with pagination.

        Supports incremental synchronization using the syncToken parameter.
        When sync_token is provided and becomes invalid (HTTP 410), a
        CalendarApiError with code "sync_token_invalid" is raised so the
        caller can retry with a full sync.

        Returns a dict with `items` (list of events), `next_page_token`,
        `next_sync_token` (for incremental sync), and `time_min`.
        """
        if not 1 <= max_results <= 2500:
            raise ValueError("Calendar page size must be between 1 and 2500")
        if sync_token and (time_min is not None or time_max is not None):
            raise CalendarApiError(
                "Incremental Calendar queries cannot include time bounds.",
                code="invalid_query_parameters",
            )
        self._refresh_if_needed()
        service = self._build_service()
        try:
            kwargs: dict[str, Any] = {
                "calendarId": calendar_id,
                "maxResults": max_results,
                "singleEvents": True,
            }
            if not sync_token:
                kwargs["orderBy"] = "startTime"
            if page_token:
                kwargs["pageToken"] = page_token
            if time_min:
                kwargs["timeMin"] = time_min
            if time_max:
                kwargs["timeMax"] = time_max
            if sync_token:
                kwargs["syncToken"] = sync_token

            result = service.events().list(**kwargs).execute()
            return {
                "items": result.get("items", []),
                "next_page_token": result.get("nextPageToken"),
                "next_sync_token": result.get("nextSyncToken"),
                "time_min": time_min,
            }
        except HttpError as exc:
            if exc.resp.status == 410:
                # Sync token is invalid; caller should do a full sync.
                raise CalendarApiError(
                    "sync_token_invalid", code="sync_token_invalid", status_code=410
                ) from None
            raise CalendarApiError(status_code=exc.resp.status) from None

    def get_event(self, event_id: str, *, calendar_id: str = "primary") -> dict[str, object]:
        """Get a single Calendar event by ID."""
        self._refresh_if_needed()
        service = self._build_service()
        try:
            event = service.events().get(calendarId=calendar_id, eventId=event_id).execute()
            return {
                "id": event.get("id"),
                "summary": event.get("summary", ""),
                "description": event.get("description", ""),
                "start": event.get("start", {}),
                "end": event.get("end", {}),
                "attendees": event.get("attendees", []),
                "location": event.get("location", ""),
                "html_link": event.get("htmlLink", ""),
                "status": event.get("status", ""),
                "creator": event.get("creator", {}),
                "organizer": event.get("organizer", {}),
                "updated": event.get("updated", ""),
            }
        except HttpError as exc:
            raise CalendarApiError(status_code=exc.resp.status) from None

    def get_calendar_list(self) -> dict[str, object]:
        """Get the user's calendar list."""
        self._refresh_if_needed()
        service = self._build_service()
        try:
            result = service.calendarList().list().execute()
            return {
                "items": result.get("items", []),
                "next_page_token": result.get("nextPageToken"),
            }
        except HttpError as exc:
            raise CalendarApiError(status_code=exc.resp.status) from None

    def create_event(
        self, body: dict[str, Any], *, calendar_id: str = "primary"
    ) -> dict[str, object]:
        """Create a Calendar event. Requires the ``calendar.events`` scope."""
        if not body:
            raise ValueError("Event body is required")
        self._refresh_if_needed()
        service = self._build_service()
        try:
            event = service.events().insert(calendarId=calendar_id, body=body).execute()
            return {
                "id": event.get("id"),
                "summary": event.get("summary", ""),
                "html_link": event.get("htmlLink", ""),
                "status": event.get("status", ""),
                "updated": event.get("updated", ""),
            }
        except HttpError as exc:
            raise CalendarApiError(
                code=_write_error_code(exc), status_code=exc.resp.status
            ) from None

    def update_event(
        self,
        event_id: str,
        body: dict[str, Any],
        *,
        calendar_id: str = "primary",
    ) -> dict[str, object]:
        """Patch an existing Calendar event. Requires the ``calendar.events`` scope."""
        if not event_id or not body:
            raise ValueError("Event ID and body are required")
        self._refresh_if_needed()
        service = self._build_service()
        try:
            event = (
                service.events()
                .patch(calendarId=calendar_id, eventId=event_id, body=body)
                .execute()
            )
            return {
                "id": event.get("id"),
                "summary": event.get("summary", ""),
                "status": event.get("status", ""),
                "updated": event.get("updated", ""),
            }
        except HttpError as exc:
            raise CalendarApiError(
                code=_write_error_code(exc), status_code=exc.resp.status
            ) from None

    def cancel_event(self, event_id: str, *, calendar_id: str = "primary") -> None:
        """Delete a Calendar event. Requires the ``calendar.events`` scope."""
        if not event_id:
            raise ValueError("Event ID is required")
        self._refresh_if_needed()
        service = self._build_service()
        try:
            service.events().delete(calendarId=calendar_id, eventId=event_id).execute()
        except HttpError as exc:
            raise CalendarApiError(
                code=_write_error_code(exc), status_code=exc.resp.status
            ) from None

    def close(self) -> None:
        if self._service is not None:
            self._service.close()
            self._service = None
