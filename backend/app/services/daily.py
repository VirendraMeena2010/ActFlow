from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from uuid import UUID, uuid4

import structlog
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import ActionProposal, DailyWorkspace, OrganizationMembership, User, Workspace
from app.domains.daily import (
    DailyError,
    daily_boundaries,
    operational_date_for,
    parse_operational_date,
)
from app.domains.work import WorkError
from app.integrations.calendar_client import CalendarApiError
from app.integrations.gmail_client import GmailApiError
from app.integrations.security import IntegrationTokenError
from app.integrations.service import IntegrationError, IntegrationService
from app.schemas.daily import (
    ApprovalsSummary,
    CalendarEvent,
    DailyCockpitResponse,
    DailyWorkspaceResponse,
    EmailMessage,
    IntegrationStatus,
    UnavailableDailySection,
)
from app.services.access import get_authorized_workspace
from app.services.audit import record_audit_event
from app.services.work import WorkService

logger = structlog.get_logger(__name__)


async def rollback_daily(session: AsyncSession) -> None:
    try:
        await session.rollback()
    except SQLAlchemyError as exc:
        logger.error("daily_rollback_failure", exception_type=type(exc).__name__)
        raise DailyError(
            "Daily Workspace is temporarily unavailable. Please try again.",
            status_code=503,
            code="daily_workspace_unavailable",
        ) from exc


class DailyWorkspaceService:
    def __init__(self, session: AsyncSession, user_id: UUID):
        self.session = session
        self.user_id = user_id

    @asynccontextmanager
    async def _transaction(self, *, write: bool = False) -> AsyncIterator[None]:
        try:
            yield
            if write:
                await self.session.commit()
        except (SQLAlchemyError, WorkError) as exc:
            await rollback_daily(self.session)
            logger.error("daily_database_failure", exception_type=type(exc).__name__)
            raise DailyError(
                "Daily Workspace is temporarily unavailable. Please try again.",
                status_code=503,
                code="daily_workspace_unavailable",
            ) from exc
        except BaseException:
            await rollback_daily(self.session)
            raise

    async def _workspace(self, workspace_id: UUID, *, write: bool = False) -> Workspace:
        try:
            workspace = await get_authorized_workspace(
                self.session, workspace_id, self.user_id, lock=write
            )
        except HTTPException as exc:
            if exc.status_code in {403, 404}:
                raise DailyError(
                    "Daily workspace not found.", status_code=404, code="daily_workspace_not_found"
                ) from exc
            raise
        statement = (
            select(Workspace)
            .join(
                OrganizationMembership,
                OrganizationMembership.organization_id == Workspace.organization_id,
            )
            .join(User, User.id == OrganizationMembership.user_id)
            .where(
                Workspace.id == workspace.id,
                Workspace.status == "active",
                Workspace.deleted_at.is_(None),
                OrganizationMembership.user_id == self.user_id,
                OrganizationMembership.status == "active",
                OrganizationMembership.deleted_at.is_(None),
                OrganizationMembership.role == "member",
                User.status == "active",
                User.deleted_at.is_(None),
            )
            .execution_options(populate_existing=True)
        )
        if write:
            statement = statement.with_for_update(
                read=True, of=(Workspace, OrganizationMembership, User)
            )
        active_workspace = await self.session.scalar(statement)
        if active_workspace is None:
            raise DailyError(
                "Daily workspace not found.", status_code=404, code="daily_workspace_not_found"
            )
        return active_workspace

    async def _record(self, workspace: Workspace, operational_date: date) -> DailyWorkspace:
        record = await self.session.scalar(
            select(DailyWorkspace).where(
                DailyWorkspace.organization_id == workspace.organization_id,
                DailyWorkspace.workspace_id == workspace.id,
                DailyWorkspace.user_id == self.user_id,
                DailyWorkspace.operational_date == operational_date,
            )
        )
        if record is None:
            raise DailyError(
                "Initialize this date before opening its Daily Cockpit.",
                status_code=404,
                code="daily_workspace_not_initialized",
            )
        return record

    @staticmethod
    def _response(
        record: DailyWorkspace, workspace: Workspace, now: datetime
    ) -> DailyWorkspaceResponse:
        return DailyWorkspaceResponse.model_validate(
            {
                "id": record.id,
                "organization_id": record.organization_id,
                "workspace_id": record.workspace_id,
                "user_id": record.user_id,
                "operational_date": record.operational_date,
                "timezone": record.timezone,
                "day_start_at": record.day_start_at,
                "day_end_at": record.day_end_at,
                "initialized_at": record.initialized_at,
                "created_at": record.created_at,
                "current_operational_date": operational_date_for(now, workspace.timezone),
                "configured_timezone": workspace.timezone,
            }
        )

    async def initialize(self, workspace_id: UUID, date_value: str) -> DailyWorkspaceResponse:
        async with self._transaction(write=True):
            workspace = await self._workspace(workspace_id, write=True)
            now = datetime.now(UTC)
            operational_date = parse_operational_date(date_value, now, workspace.timezone)
            record = await self.session.scalar(
                select(DailyWorkspace).where(
                    DailyWorkspace.organization_id == workspace.organization_id,
                    DailyWorkspace.workspace_id == workspace.id,
                    DailyWorkspace.user_id == self.user_id,
                    DailyWorkspace.operational_date == operational_date,
                )
            )
            created_id = None
            if record is None:
                start_at, end_at = daily_boundaries(operational_date, workspace.timezone)
                created_id = await self.session.scalar(
                    insert(DailyWorkspace)
                    .values(
                        id=uuid4(),
                        organization_id=workspace.organization_id,
                        workspace_id=workspace.id,
                        workspace_type="daily",
                        user_id=self.user_id,
                        operational_date=operational_date,
                        timezone=workspace.timezone,
                        day_start_at=start_at,
                        day_end_at=end_at,
                        initialized_at=now,
                    )
                    .on_conflict_do_nothing(constraint="uq_daily_workspaces_owner_date")
                    .returning(DailyWorkspace.id)
                )
                record = await self._record(workspace, operational_date)
            if created_id is not None:
                await record_audit_event(
                    self.session,
                    organization_id=workspace.organization_id,
                    actor_user_id=self.user_id,
                    event_type="daily_workspace.initialized",
                    target_type="daily_workspace",
                    target_id=record.id,
                    details={
                        "workspace_id": str(workspace.id),
                        "operational_date": operational_date.isoformat(),
                        "timezone": record.timezone,
                    },
                )
            response = self._response(record, workspace, now)
        return response

    async def get(self, workspace_id: UUID, date_value: str) -> DailyWorkspaceResponse:
        async with self._transaction():
            workspace = await self._workspace(workspace_id)
            now = datetime.now(UTC)
            operational_date = parse_operational_date(date_value, now, workspace.timezone)
            return self._response(await self._record(workspace, operational_date), workspace, now)

    async def cockpit(
        self, workspace_id: UUID, date_value: str, *, limit: int = 20
    ) -> DailyCockpitResponse:
        async with self._transaction():
            workspace = await self._workspace(workspace_id)
            now = datetime.now(UTC)
            operational_date = parse_operational_date(date_value, now, workspace.timezone)
            record = await self._record(workspace, operational_date)
            day = self._response(record, workspace, now)
            tasks, commitments = await WorkService(self.session, self.user_id).daily_overview(
                workspace.id, record.day_start_at, record.day_end_at, as_of=now, limit=limit
            )
            pending_count, oldest_pending_created_at = (
                await self.session.execute(
                    select(
                        func.count(ActionProposal.id),
                        func.min(ActionProposal.created_at),
                    ).where(
                        ActionProposal.organization_id == workspace.organization_id,
                        ActionProposal.status == "pending",
                        ActionProposal.deleted_at.is_(None),
                    )
                )
            ).one()
            approvals_summary = ApprovalsSummary(
                pending_count=pending_count,
                oldest_pending_created_at=(
                    oldest_pending_created_at.isoformat()
                    if oldest_pending_created_at is not None
                    else None
                ),
            )

            # Check Google integration status and fetch data if connected.
            integration_service = IntegrationService(self.session, self.user_id)
            integration = await integration_service.get_integration(
                organization_id=workspace.organization_id
            )
            calendar_events: list[CalendarEvent] = []
            email_messages: list[EmailMessage] = []
            unavailable_sections = [UnavailableDailySection(key="briefings")]
            integration_status = None

            if integration is not None and integration.status == "active":
                scopes = integration.scopes or []
                gmail_enabled = "https://www.googleapis.com/auth/gmail.readonly" in scopes
                calendar_enabled = "https://www.googleapis.com/auth/calendar.readonly" in scopes
                calendar_available = False
                gmail_available = False

                # Calendar events
                if calendar_enabled:
                    try:
                        cal_result = await integration_service.calendar_preview(
                            workspace.organization_id,
                            start_at=record.day_start_at,
                            end_at=record.day_end_at,
                            limit=10,
                        )
                        items_raw = cal_result.get("items")
                        items = list(items_raw) if isinstance(items_raw, list) else []
                        for evt in items:
                            if not isinstance(evt, dict):
                                continue
                            start = evt.get("start")
                            end = evt.get("end")
                            attendees = evt.get("attendees")
                            organizer = evt.get("organizer")
                            calendar_events.append(
                                CalendarEvent(
                                    id=str(evt.get("id", "")),
                                    summary=str(evt.get("summary", "")),
                                    description=(
                                        str(evt["description"])
                                        if isinstance(evt.get("description"), str)
                                        else None
                                    ),
                                    start=start if isinstance(start, dict) else {},
                                    end=end if isinstance(end, dict) else {},
                                    attendees=(attendees if isinstance(attendees, list) else []),
                                    location=(
                                        str(evt["location"])
                                        if isinstance(evt.get("location"), str)
                                        else None
                                    ),
                                    html_link=(
                                        str(evt["htmlLink"])
                                        if isinstance(evt.get("htmlLink"), str)
                                        else None
                                    ),
                                    status=str(evt.get("status", "")),
                                    organizer=(organizer if isinstance(organizer, dict) else None),
                                )
                            )
                        calendar_available = True
                    except (
                        IntegrationError,
                        IntegrationTokenError,
                        CalendarApiError,
                        TimeoutError,
                    ):
                        calendar_events.clear()
                        logger.warning("calendar_sync_failed_in_cockpit", user_id=str(self.user_id))
                    unavailable_sections.append(
                        UnavailableDailySection(
                            key="calendar",
                            status="connected" if calendar_available else "unavailable",
                        )
                    )
                else:
                    unavailable_sections.append(
                        UnavailableDailySection(key="calendar", status="not_implemented")
                    )

                # Email messages
                if gmail_enabled:
                    try:
                        details = await integration_service.gmail_preview(
                            workspace.organization_id,
                            start_at=record.day_start_at,
                            end_at=record.day_end_at,
                            limit=10,
                        )
                        for detail in details:
                            thread_id = detail.get("thread_id")
                            label_ids = detail.get("label_ids")
                            snippet = detail.get("snippet")
                            internal_date = detail.get("internal_date")
                            history_id = detail.get("history_id")
                            size_estimate = detail.get("size_estimate")
                            email_messages.append(
                                EmailMessage(
                                    id=str(detail.get("id", "")),
                                    thread_id=thread_id if isinstance(thread_id, str) else None,
                                    label_ids=(
                                        [str(v) for v in label_ids]
                                        if isinstance(label_ids, list)
                                        else []
                                    ),
                                    snippet=snippet if isinstance(snippet, str) else None,
                                    internal_date=(
                                        internal_date if isinstance(internal_date, str) else None
                                    ),
                                    history_id=history_id if isinstance(history_id, str) else None,
                                    size_estimate=(
                                        size_estimate if isinstance(size_estimate, int) else None
                                    ),
                                )
                            )
                        gmail_available = True
                    except (IntegrationError, IntegrationTokenError, GmailApiError, TimeoutError):
                        email_messages.clear()
                        logger.warning("gmail_sync_failed_in_cockpit", user_id=str(self.user_id))
                    unavailable_sections.append(
                        UnavailableDailySection(
                            key="email", status="connected" if gmail_available else "unavailable"
                        )
                    )
                else:
                    unavailable_sections.append(
                        UnavailableDailySection(key="email", status="not_implemented")
                    )

                integration_status = IntegrationStatus(
                    connected=integration.status == "active",
                    provider="google",
                    google_email=integration.google_email,
                    last_synced_at=integration.last_synced_at.isoformat()
                    if integration.last_synced_at
                    else None,
                    services={
                        "gmail": {
                            "connected": gmail_enabled and integration.status == "active",
                            "available": gmail_available,
                        },
                        "calendar": {
                            "connected": calendar_enabled and integration.status == "active",
                            "available": calendar_available,
                        },
                    },
                )
            else:
                unavailable_sections.append(
                    UnavailableDailySection(key="calendar", status="not_implemented")
                )
                unavailable_sections.append(
                    UnavailableDailySection(key="email", status="not_implemented")
                )
                integration_status = IntegrationStatus(
                    connected=False,
                    provider="google",
                    google_email=None,
                    last_synced_at=None,
                    services={
                        "gmail": {"connected": False},
                        "calendar": {"connected": False},
                    },
                )

            return DailyCockpitResponse(
                daily_workspace=day,
                as_of=now,
                tasks=tasks,
                commitments=commitments,
                unavailable_sections=unavailable_sections,
                calendar_events=calendar_events,
                email_messages=email_messages,
                integration_status=integration_status,
                approvals_summary=approvals_summary,
            )
