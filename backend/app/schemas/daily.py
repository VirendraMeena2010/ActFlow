from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.schemas.work import DailyCommitmentOverview, DailyTaskOverview


class DailyWorkspaceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    workspace_id: UUID
    user_id: UUID
    operational_date: date
    timezone: str
    day_start_at: datetime
    day_end_at: datetime
    initialized_at: datetime
    created_at: datetime
    initialization_status: Literal["ready"] = "ready"
    current_operational_date: date
    configured_timezone: str


class CalendarEvent(BaseModel):
    id: str
    summary: str
    description: str | None = None
    start: dict[str, Any]
    end: dict[str, Any]
    attendees: list[dict[str, Any]] = []
    location: str | None = None
    html_link: str | None = None
    status: str
    organizer: dict[str, Any] | None = None


class EmailMessage(BaseModel):
    id: str
    thread_id: str | None = None
    label_ids: list[str] = []
    snippet: str | None = None
    internal_date: str | None = None
    history_id: str | None = None
    size_estimate: int | None = None


class IntegrationStatus(BaseModel):
    connected: bool
    provider: str | None = None
    google_email: str | None = None
    last_synced_at: str | None = None
    services: dict[str, dict[str, object]]


class ApprovalsSummary(BaseModel):
    pending_count: int
    oldest_pending_created_at: str | None = None


class UnavailableDailySection(BaseModel):
    key: Literal["calendar", "email", "approvals", "daily_conversations", "briefings"]
    status: Literal["not_implemented", "connected", "unavailable"] = "not_implemented"


class DailyCockpitResponse(BaseModel):
    daily_workspace: DailyWorkspaceResponse
    as_of: datetime
    tasks: DailyTaskOverview
    commitments: DailyCommitmentOverview
    unavailable_sections: list[UnavailableDailySection]
    calendar_events: list[CalendarEvent] = []
    email_messages: list[EmailMessage] = []
    integration_status: IntegrationStatus | None = None
    approvals_summary: ApprovalsSummary | None = None
