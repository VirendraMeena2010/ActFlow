"""Organization-bound Google credentials and read-only provider operations."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from cryptography.fernet import Fernet
from fastapi import HTTPException
from google.auth.exceptions import RefreshError
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import CalendarSyncState, GmailSyncState, GoogleIntegration
from app.infrastructure.redis import RedisClient
from app.integrations.calendar_client import CalendarApiError, CalendarClient
from app.integrations.gmail_client import GmailApiError, GmailClient
from app.integrations.google_oauth import (
    CALENDAR_READ_SCOPE,
    GMAIL_READ_SCOPE,
    GOOGLE_SCOPES,
    OAuthAuthorizeUrl,
    build_authorization_url,
    consume_oauth_state,
    exchange_code_for_tokens,
    generate_oauth_state,
    store_oauth_state,
)
from app.integrations.google_transport import authorized_http, refresh_credentials
from app.integrations.security import (
    IntegrationTokenError,
    decrypt_token,
    derive_fernet,
    encrypt_token,
)
from app.services.access import get_authorized_organization
from app.services.audit import record_audit_event


class IntegrationError(RuntimeError):
    def __init__(self, message: str, *, status_code: int = 400, code: str = "integration_error"):
        super().__init__(message)
        self.status_code = status_code
        self.code = code


def _expiry(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _userinfo(credentials: Credentials) -> dict[str, Any]:
    client = build("oauth2", "v2", http=authorized_http(credentials), cache_discovery=False)
    try:
        return dict(client.userinfo().get().execute())
    finally:
        client.close()


class IntegrationService:
    def __init__(
        self, session: AsyncSession, user_id: UUID, redis: RedisClient | None = None
    ) -> None:
        self.session, self.user_id, self.redis = session, user_id, redis
        self._fernet: Fernet | None = None

    @property
    def fernet(self) -> Fernet:
        if self._fernet is None:
            key = get_settings().integration_encryption_key
            if not key:
                raise IntegrationError(
                    "Integration encryption is not configured.",
                    status_code=503,
                    code="encryption_key_not_configured",
                )
            try:
                self._fernet = derive_fernet(key)
            except IntegrationTokenError:
                raise IntegrationError(
                    "Integration encryption is not configured correctly.",
                    status_code=503,
                    code="encryption_key_not_configured",
                ) from None
        return self._fernet

    async def _authorize(self, organization_id: UUID | None, *, lock: bool = False) -> UUID:
        if organization_id is None:
            raise IntegrationError(
                "An explicit organization is required.", code="organization_required"
            )
        try:
            await get_authorized_organization(
                self.session, organization_id, self.user_id, lock=lock
            )
        except HTTPException:
            raise IntegrationError(
                "No access to this organization's integration.",
                status_code=403,
                code="no_organization_access",
            ) from None
        return organization_id

    async def _save(self) -> None:
        try:
            await self.session.flush()
            await self.session.commit()
        except SQLAlchemyError:
            await self.session.rollback()
            raise IntegrationError(
                "Integration storage is temporarily unavailable.",
                status_code=503,
                code="integration_unavailable",
            ) from None

    async def get_integration(
        self, organization_id: UUID | None = None, *, lock: bool = False
    ) -> GoogleIntegration | None:
        organization_id = await self._authorize(organization_id, lock=lock)
        statement = (
            select(GoogleIntegration)
            .where(
                GoogleIntegration.user_id == self.user_id,
                GoogleIntegration.organization_id == organization_id,
                GoogleIntegration.status == "active",
                GoogleIntegration.deleted_at.is_(None),
            )
            .execution_options(populate_existing=True)
        )
        if lock:
            statement = statement.with_for_update()
        result = await self.session.execute(statement)
        return result.scalar_one_or_none()

    @staticmethod
    def _redirect(redirect_uri: str) -> str:
        settings = get_settings()
        expected = settings.frontend_origin.rstrip("/") + "/integrations/google/callback"
        parsed, origin = urlsplit(expected), urlsplit(settings.frontend_origin)
        if (
            parsed.scheme not in {"http", "https"}
            or parsed.netloc != origin.netloc
            or parsed.scheme != origin.scheme
            or parsed.path != "/integrations/google/callback"
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or redirect_uri != expected
        ):
            raise IntegrationError(
                "OAuth redirect must match the configured frontend callback.",
                code="invalid_redirect_uri",
            )
        return expected

    async def get_authorization_url(
        self, redirect_uri: str, organization_id: UUID | None = None
    ) -> OAuthAuthorizeUrl:
        organization_id = await self._authorize(organization_id)
        redirect_uri = self._redirect(redirect_uri)
        settings = get_settings()
        if not settings.google_client_id or not settings.google_client_secret:
            raise IntegrationError(
                "Google OAuth is not configured.", status_code=503, code="oauth_not_configured"
            )
        if self.redis is None:
            raise IntegrationError(
                "OAuth state storage is unavailable.",
                status_code=503,
                code="oauth_state_unavailable",
            )
        state = generate_oauth_state()
        try:
            await store_oauth_state(
                self.redis,
                str(self.user_id),
                state,
                organization_id=str(organization_id),
                redirect_uri=redirect_uri,
            )
        except Exception:
            raise IntegrationError(
                "OAuth state storage is unavailable.",
                status_code=503,
                code="oauth_state_unavailable",
            ) from None
        return build_authorization_url(redirect_uri, state=state)

    async def handle_oauth_callback(
        self, code: str, state: str, redirect_uri: str, organization_id: UUID | None = None
    ) -> GoogleIntegration:
        organization_id = await self._authorize(organization_id, lock=True)
        redirect_uri = self._redirect(redirect_uri)
        if self.redis is None:
            raise IntegrationError(
                "OAuth state storage is unavailable.",
                status_code=503,
                code="oauth_state_unavailable",
            )
        if not await consume_oauth_state(
            self.redis,
            str(self.user_id),
            state,
            organization_id=str(organization_id),
            redirect_uri=redirect_uri,
        ):
            raise IntegrationError(
                "Invalid or expired OAuth state. Restart the connection flow.",
                code="invalid_oauth_state",
            )
        try:
            token_data = await asyncio.wait_for(
                asyncio.to_thread(exchange_code_for_tokens, code, redirect_uri, state=state),
                timeout=20,
            )
            access = token_data.get("access_token")
            if not isinstance(access, str) or not access:
                raise ValueError("missing token")
            refresh = token_data.get("refresh_token")
            refresh = refresh if isinstance(refresh, str) and refresh else None
            scope = token_data.get("scope")
            scopes = (
                list(scope)
                if isinstance(scope, list) and all(isinstance(value, str) for value in scope)
                else []
            )
            if not scopes or not set(scopes).issubset(GOOGLE_SCOPES):
                raise ValueError("unsupported granted scopes")
            expires_at = token_data.get("expires_at")
            if expires_at is not None and not isinstance(expires_at, datetime):
                raise ValueError("invalid expiry")
            expires_at = _expiry(expires_at)
            credentials = Credentials(token=access, refresh_token=refresh, scopes=scopes)
            info = await asyncio.wait_for(asyncio.to_thread(_userinfo, credentials), timeout=20)
            subject, email = info.get("id"), info.get("email")
            if (
                not isinstance(subject, str)
                or not subject
                or len(subject) > 255
                or not isinstance(email, str)
                or "@" not in email
                or len(email) > 320
            ):
                raise ValueError("invalid Google identity")
        except (ValueError, TypeError):
            raise IntegrationError(
                "Google returned an invalid account response.", code="invalid_provider_response"
            ) from None
        except Exception:
            raise IntegrationError(
                "Google connection could not be verified. Restart the connection flow.",
                status_code=503,
                code="oauth_provider_unavailable",
            ) from None
        result = await self.session.execute(
            select(GoogleIntegration)
            .where(
                GoogleIntegration.user_id == self.user_id,
                GoogleIntegration.organization_id == organization_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        integration = result.scalar_one_or_none()
        if integration is None:
            integration = GoogleIntegration(
                id=uuid4(), organization_id=organization_id, user_id=self.user_id
            )
            self.session.add(integration)
        elif (
            integration.google_subject == subject
            and refresh is None
            and integration.refresh_token_encrypted
        ):
            refresh = decrypt_token(self.fernet, integration.refresh_token_encrypted)
        integration.google_subject, integration.google_email = subject, email
        picture = info.get("picture")
        integration.google_picture_url = (
            picture
            if isinstance(picture, str) and len(picture) <= 2048 and picture.startswith("https://")
            else None
        )
        integration.access_token_encrypted = encrypt_token(self.fernet, access)
        integration.refresh_token_encrypted = (
            encrypt_token(self.fernet, refresh) if refresh else None
        )
        integration.token_expires_at, integration.scopes = expires_at, scopes
        integration.status, integration.deleted_at, integration.last_synced_at = (
            "active",
            None,
            None,
        )
        integration.connected_at = datetime.now(UTC)
        for model, field in ((GmailSyncState, "history_id"), (CalendarSyncState, "sync_token")):
            previous = await self.session.execute(
                select(model).where(model.integration_id == integration.id)
            )
            sync = cast(GmailSyncState | CalendarSyncState | None, previous.scalar_one_or_none())
            if sync is not None:
                setattr(sync, field, None)
                sync.last_synced_at, sync.sync_errors_count = None, 0
        await record_audit_event(
            self.session,
            organization_id=organization_id,
            actor_user_id=self.user_id,
            event_type="integration.google.connected",
            target_type="google_integration",
            target_id=integration.id,
        )
        await self._save()
        await self.session.refresh(integration)
        return integration

    async def get_connection_status(self, organization_id: UUID | None = None) -> dict[str, object]:
        integration = await self.get_integration(organization_id)
        scopes = integration.scopes if integration else []
        services = {
            "gmail": {"connected": bool(integration and GMAIL_READ_SCOPE in scopes)},
            "calendar": {"connected": bool(integration and CALENDAR_READ_SCOPE in scopes)},
        }
        if integration is None:
            return {"connected": False, "provider": "google", "services": services}
        return {
            "connected": True,
            "provider": "google",
            "google_email": integration.google_email,
            "google_subject": integration.google_subject,
            "connected_at": integration.connected_at.isoformat()
            if integration.connected_at
            else None,
            "last_synced_at": integration.last_synced_at.isoformat()
            if integration.last_synced_at
            else None,
            "token_expires_at": integration.token_expires_at.isoformat()
            if integration.token_expires_at
            else None,
            "services": services,
        }

    async def disconnect(self, organization_id: UUID | None = None) -> None:
        integration = await self.get_integration(organization_id, lock=True)
        if integration is None:
            return
        revoke = None
        try:
            encrypted = integration.refresh_token_encrypted or integration.access_token_encrypted
            revoke = decrypt_token(self.fernet, encrypted) if encrypted else None
        except (IntegrationTokenError, IntegrationError):
            pass
        integration.status, integration.last_synced_at = "revoked", None
        integration.access_token_encrypted, integration.refresh_token_encrypted = "", None
        integration.token_expires_at = None
        await record_audit_event(
            self.session,
            organization_id=integration.organization_id,
            actor_user_id=self.user_id,
            event_type="integration.google.disconnected",
            target_type="google_integration",
            target_id=integration.id,
            details={"local_credentials_erased": True, "provider_revocation": "unverified"},
        )
        await self._save()
        confirmed = False
        if revoke:
            import httpx

            try:
                async with httpx.AsyncClient(timeout=10) as client:
                    response = await client.post(
                        "https://oauth2.googleapis.com/revoke", data={"token": revoke}
                    )
                    confirmed = response.status_code == 200
            except httpx.HTTPError:
                pass
        await record_audit_event(
            self.session,
            organization_id=integration.organization_id,
            actor_user_id=self.user_id,
            event_type="integration.google.revocation_reconciled",
            target_type="google_integration",
            target_id=integration.id,
            details={"provider_revocation": "confirmed" if confirmed else "unverified"},
        )
        await self._save()

    async def get_decrypted_access_token(self, organization_id: UUID | None = None) -> str | None:
        integration = await self.get_integration(organization_id)
        return (
            decrypt_token(self.fernet, integration.access_token_encrypted) if integration else None
        )

    async def get_credentials(self, organization_id: UUID | None = None) -> Credentials | None:
        integration = await self.get_integration(organization_id, lock=True)
        if integration is None:
            return None
        settings = get_settings()
        expiry = _expiry(integration.token_expires_at)
        access = decrypt_token(self.fernet, integration.access_token_encrypted)
        refresh = (
            decrypt_token(self.fernet, integration.refresh_token_encrypted)
            if integration.refresh_token_encrypted
            else None
        )
        credentials = Credentials(
            token=access,
            refresh_token=refresh,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=settings.google_client_id,
            client_secret=settings.google_client_secret,
            scopes=integration.scopes,
            expiry=expiry.replace(tzinfo=None) if expiry else None,
        )
        if expiry is None or expiry <= datetime.now(UTC) + timedelta(seconds=60):
            if not refresh or not settings.google_client_id or not settings.google_client_secret:
                raise IntegrationError(
                    "Reconnect Google to refresh expired credentials.",
                    status_code=409,
                    code="reauthorization_required",
                )
            try:
                await asyncio.wait_for(
                    asyncio.to_thread(refresh_credentials, credentials), timeout=20
                )
                if not credentials.token:
                    raise ValueError("missing refreshed token")
            except RefreshError as exc:
                if exc.retryable:
                    raise IntegrationError(
                        "Google token refresh is temporarily unavailable.",
                        status_code=503,
                        code="provider_unavailable",
                    ) from None
                integration.status = "expired"
                await record_audit_event(
                    self.session,
                    organization_id=integration.organization_id,
                    actor_user_id=self.user_id,
                    event_type="integration.google.reauthorization_required",
                    target_type="google_integration",
                    target_id=integration.id,
                )
                await self._save()
                raise IntegrationError(
                    "Reconnect Google to restore access.",
                    status_code=409,
                    code="reauthorization_required",
                ) from None
            except Exception:
                raise IntegrationError(
                    "Google token refresh is temporarily unavailable.",
                    status_code=503,
                    code="provider_unavailable",
                ) from None
            integration.access_token_encrypted = encrypt_token(self.fernet, credentials.token)
            integration.token_expires_at = _expiry(credentials.expiry)
            if credentials.refresh_token:
                integration.refresh_token_encrypted = encrypt_token(
                    self.fernet, credentials.refresh_token
                )
            await record_audit_event(
                self.session,
                organization_id=integration.organization_id,
                actor_user_id=self.user_id,
                event_type="integration.google.token_refreshed",
                target_type="google_integration",
                target_id=integration.id,
            )
            await self._save()
        return credentials

    async def get_credentials_read_only(
        self, organization_id: UUID | None = None
    ) -> Credentials | None:
        """Load credentials for read-only previews without changing database state.

        Expired credentials are refreshed only on the request-local Credentials
        instance. In particular, this method never calls ``_save``, mutates the
        integration ORM object, or creates an audit event.
        """
        integration = await self.get_integration(organization_id)
        if integration is None:
            return None
        settings = get_settings()
        expiry = _expiry(integration.token_expires_at)
        access = decrypt_token(self.fernet, integration.access_token_encrypted)
        refresh = (
            decrypt_token(self.fernet, integration.refresh_token_encrypted)
            if integration.refresh_token_encrypted
            else None
        )
        credentials = Credentials(
            token=access,
            refresh_token=refresh,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=settings.google_client_id,
            client_secret=settings.google_client_secret,
            scopes=integration.scopes,
            expiry=expiry.replace(tzinfo=None) if expiry else None,
        )
        if expiry is None or expiry <= datetime.now(UTC) + timedelta(seconds=60):
            if not refresh or not settings.google_client_id or not settings.google_client_secret:
                raise IntegrationError(
                    "Reconnect Google to refresh expired credentials.",
                    status_code=409,
                    code="reauthorization_required",
                )
            try:
                await asyncio.wait_for(
                    asyncio.to_thread(refresh_credentials, credentials), timeout=20
                )
                if not credentials.token:
                    raise ValueError("missing refreshed token")
            except RefreshError as exc:
                if exc.retryable:
                    raise IntegrationError(
                        "Google token refresh is temporarily unavailable.",
                        status_code=503,
                        code="provider_unavailable",
                    ) from None
                raise IntegrationError(
                    "Reconnect Google to restore access.",
                    status_code=409,
                    code="reauthorization_required",
                ) from None
            except Exception:
                raise IntegrationError(
                    "Google token refresh is temporarily unavailable.",
                    status_code=503,
                    code="provider_unavailable",
                ) from None
        return credentials

    async def persist_refreshed_access_token(
        self,
        access_token: str,
        token_expires_at: datetime | None,
        organization_id: UUID | None = None,
        *,
        expected_access_token: str | None = None,
    ) -> None:
        integration = await self.get_integration(organization_id, lock=True)
        if integration is None:
            return
        if (
            expected_access_token is not None
            and decrypt_token(self.fernet, integration.access_token_encrypted)
            != expected_access_token
        ):
            return
        integration.access_token_encrypted = encrypt_token(self.fernet, access_token)
        integration.token_expires_at = _expiry(token_expires_at)
        await record_audit_event(
            self.session,
            organization_id=integration.organization_id,
            actor_user_id=self.user_id,
            event_type="integration.google.token_refreshed",
            target_type="google_integration",
            target_id=integration.id,
        )
        await self._save()

    async def get_sync_state(
        self, service: str, organization_id: UUID, *, lock: bool = False
    ) -> GmailSyncState | CalendarSyncState | None:
        if service not in {"gmail", "calendar"}:
            raise IntegrationError("Unknown integration service.", code="invalid_service")
        integration = await self.get_integration(organization_id, lock=lock)
        if integration is None:
            return None
        model = GmailSyncState if service == "gmail" else CalendarSyncState
        statement = (
            select(model)
            .where(
                model.integration_id == integration.id,
                model.deleted_at.is_(None),
            )
            .execution_options(populate_existing=True)
        )
        if lock:
            statement = statement.with_for_update()
        result = await self.session.execute(statement)
        return cast(GmailSyncState | CalendarSyncState | None, result.scalar_one_or_none())

    async def update_sync_state(
        self,
        *,
        service: str,
        organization_id: UUID | None = None,
        history_id: str | None = None,
        sync_token: str | None = None,
        last_synced_at: datetime | None = None,
        increment_errors: bool = False,
        clear_history_id: bool = False,
        clear_sync_token: bool = False,
        continuation_mode: str | None = None,
        continuation_token: str | None = None,
        continuation_cursor: str | None = None,
        continuation_checkpoint: str | None = None,
        continuation_started_at: datetime | None = None,
        clear_continuation: bool = False,
    ) -> None:
        if service not in {"gmail", "calendar"}:
            raise IntegrationError("Unknown integration service.", code="invalid_service")
        integration = await self.get_integration(organization_id, lock=True)
        if integration is None:
            return
        model = GmailSyncState if service == "gmail" else CalendarSyncState
        result = await self.session.execute(
            select(model)
            .where(model.integration_id == integration.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        state = cast(GmailSyncState | CalendarSyncState | None, result.scalar_one_or_none())
        if state is None:
            state = (
                GmailSyncState(id=uuid4(), integration_id=integration.id, sync_errors_count=0)
                if service == "gmail"
                else CalendarSyncState(
                    id=uuid4(), integration_id=integration.id, sync_errors_count=0
                )
            )
            self.session.add(state)
        if isinstance(state, GmailSyncState) and (history_id is not None or clear_history_id):
            state.history_id = history_id
        if isinstance(state, GmailSyncState):
            # A pending read is recorded in the same transaction as the checkpoint
            # decision, so the two can never disagree: either the scan advanced and
            # the continuation is gone, or it is still pending and the checkpoint
            # was deliberately left alone.
            if clear_continuation:
                state.continuation_mode = None
                state.continuation_token = None
                state.continuation_cursor = None
                state.continuation_checkpoint = None
                state.continuation_started_at = None
            elif continuation_mode is not None and continuation_token is not None:
                state.continuation_mode = continuation_mode
                state.continuation_token = continuation_token
                state.continuation_cursor = continuation_cursor
                state.continuation_checkpoint = continuation_checkpoint
                state.continuation_started_at = continuation_started_at or datetime.now(UTC)
        if isinstance(state, CalendarSyncState) and (sync_token is not None or clear_sync_token):
            state.sync_token = sync_token
        if last_synced_at is not None:
            state.last_synced_at, integration.last_synced_at = last_synced_at, last_synced_at
        if increment_errors:
            state.sync_errors_count = (state.sync_errors_count or 0) + 1
        await self._save()

    async def calendar_preview(
        self,
        organization_id: UUID,
        *,
        start_at: datetime | None = None,
        end_at: datetime | None = None,
        limit: int = 10,
        read_only: bool = False,
    ) -> dict[str, object]:
        if not 1 <= limit <= 50:
            raise IntegrationError("Invalid Calendar preview limit.", code="invalid_preview_bounds")
        if start_at is not None and end_at is not None:
            if start_at.tzinfo is None or end_at.tzinfo is None or start_at >= end_at:
                raise IntegrationError(
                    "Invalid Calendar preview date bounds.", code="invalid_preview_bounds"
                )
        credentials = (
            await self.get_credentials_read_only(organization_id)
            if read_only
            else await self.get_credentials(organization_id)
        )
        if credentials is None or "https://www.googleapis.com/auth/calendar.readonly" not in (
            credentials.scopes or []
        ):
            raise IntegrationError("Calendar is not connected.", code="calendar_not_connected")
        client = CalendarClient(
            credentials.token or "", credentials.refresh_token, self.fernet, credentials=credentials
        )
        previous = credentials.token
        try:
            result = await asyncio.wait_for(
                asyncio.to_thread(
                    client.list_events,
                    max_results=limit,
                    **{
                        key: value.isoformat()
                        for key, value in (
                            ("time_min", start_at),
                            ("time_max", end_at),
                        )
                        if value is not None
                    },
                ),
                timeout=20,
            )
            if not read_only and credentials.token and credentials.token != previous:
                await self.persist_refreshed_access_token(
                    credentials.token,
                    credentials.expiry,
                    organization_id,
                    expected_access_token=previous,
                )
            return result
        except (CalendarApiError, TimeoutError):
            raise IntegrationError(
                "Calendar data is temporarily unavailable.",
                status_code=503,
                code="calendar_unavailable",
            ) from None
        finally:
            client.close()

    async def gmail_preview(
        self,
        organization_id: UUID,
        *,
        start_at: datetime | None = None,
        end_at: datetime | None = None,
        limit: int = 10,
        read_only: bool = False,
    ) -> list[dict[str, object]]:
        if not 1 <= limit <= 50:
            raise IntegrationError("Invalid Gmail preview limit.", code="invalid_preview_bounds")
        if start_at is not None and end_at is not None:
            if start_at.tzinfo is None or end_at.tzinfo is None or start_at >= end_at:
                raise IntegrationError(
                    "Invalid Gmail preview date bounds.", code="invalid_preview_bounds"
                )
        credentials = (
            await self.get_credentials_read_only(organization_id)
            if read_only
            else await self.get_credentials(organization_id)
        )
        if credentials is None or "https://www.googleapis.com/auth/gmail.readonly" not in (
            credentials.scopes or []
        ):
            raise IntegrationError("Gmail is not connected.", code="gmail_not_connected")
        client = GmailClient(
            credentials.token or "", credentials.refresh_token, self.fernet, credentials=credentials
        )
        previous = credentials.token

        def read() -> list[dict[str, object]]:
            query = None
            if start_at is not None and end_at is not None:
                query = f"after:{int(start_at.timestamp())} before:{int(end_at.timestamp())}"
            page = client.list_messages(max_results=limit, query=query)
            result = []
            raw_messages = page.get("messages")
            messages = raw_messages if isinstance(raw_messages, list) else []
            for message in messages[:limit]:
                if isinstance(message, dict) and isinstance(message.get("id"), str):
                    result.append(client.get_message(message["id"], format="metadata"))
            return result

        try:
            result = await asyncio.wait_for(asyncio.to_thread(read), timeout=20)
            if not read_only and credentials.token and credentials.token != previous:
                await self.persist_refreshed_access_token(
                    credentials.token,
                    credentials.expiry,
                    organization_id,
                    expected_access_token=previous,
                )
            return result
        except (GmailApiError, TimeoutError):
            raise IntegrationError(
                "Gmail data is temporarily unavailable.", status_code=503, code="gmail_unavailable"
            ) from None
        finally:
            client.close()
