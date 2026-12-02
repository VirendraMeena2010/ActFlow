from collections.abc import AsyncIterator
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db import get_db_session
from app.db.models import User
from app.domains.daily import DailyError
from app.llm.factory import get_llm_gateway
from app.llm.gateway import LLMGateway
from app.schemas.conversation import ConversationResponse
from app.schemas.daily import DailyCockpitResponse, DailyWorkspaceResponse
from app.services.daily import DailyWorkspaceService, rollback_daily
from app.services.meeting_prep import MeetingPreparationError, MeetingPreparationService

router = APIRouter(prefix="/daily-workspaces", tags=["Daily Workspace"])


class MeetingPreparationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workspace_id: UUID
    event_id: str = Field(min_length=1, max_length=512)


logger = structlog.get_logger(__name__)


async def daily_session(
    session: AsyncSession = Depends(get_db_session),
) -> AsyncIterator[AsyncSession]:
    try:
        yield session
    except SQLAlchemyError as exc:
        await rollback_daily(session)
        logger.error("daily_database_failure", exception_type=type(exc).__name__)
        raise DailyError(
            "Daily Workspace is temporarily unavailable. Please try again.",
            status_code=503,
            code="daily_workspace_unavailable",
        ) from exc


def daily_service(
    session: AsyncSession = Depends(daily_session, scope="function"),
    current_user: User = Depends(get_current_user),
) -> DailyWorkspaceService:
    return DailyWorkspaceService(session, current_user.id)


@router.post(
    "/{operational_date}/meeting-prep",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_meeting_preparation(
    payload: MeetingPreparationRequest,
    operational_date: str = Path(pattern=r"^(today|[0-9]{4}-[0-9]{2}-[0-9]{2})$"),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(daily_session, scope="function"),
    gateway: LLMGateway = Depends(get_llm_gateway),
) -> ConversationResponse:
    try:
        conversation = await MeetingPreparationService(
            session,
            current_user.id,
            gateway=gateway,
        ).prepare(
            date_value=operational_date,
            workspace_id=payload.workspace_id,
            event_id=payload.event_id,
        )
        return ConversationResponse(
            id=str(conversation.id),
            organization_id=str(conversation.organization_id),
            workspace_id=str(conversation.workspace_id),
            daily_workspace_id=(
                str(conversation.daily_workspace_id)
                if conversation.daily_workspace_id is not None
                else None
            ),
            created_by=(str(conversation.created_by) if conversation.created_by else None),
            title=conversation.title,
            conversation_type=conversation.conversation_type,
            origin=conversation.origin,
            status=conversation.status,
            created_at=conversation.created_at,
            updated_at=conversation.updated_at,
        )
    except MeetingPreparationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from None


@router.post("/{operational_date}/initialize", response_model=DailyWorkspaceResponse)
async def initialize_daily_workspace(
    workspace_id: UUID,
    operational_date: str = Path(pattern=r"^(today|[0-9]{4}-[0-9]{2}-[0-9]{2})$"),
    service: DailyWorkspaceService = Depends(daily_service),
) -> DailyWorkspaceResponse:
    return await service.initialize(workspace_id, operational_date)


@router.get("/{operational_date}/cockpit", response_model=DailyCockpitResponse)
async def daily_cockpit(
    workspace_id: UUID,
    operational_date: str = Path(pattern=r"^(today|[0-9]{4}-[0-9]{2}-[0-9]{2})$"),
    limit: int = Query(default=20, ge=1, le=50),
    service: DailyWorkspaceService = Depends(daily_service),
) -> DailyCockpitResponse:
    return await service.cockpit(workspace_id, operational_date, limit=limit)


@router.get("/{operational_date}", response_model=DailyWorkspaceResponse)
async def get_daily_workspace(
    workspace_id: UUID,
    operational_date: str = Path(pattern=r"^(today|[0-9]{4}-[0-9]{2}-[0-9]{2})$"),
    service: DailyWorkspaceService = Depends(daily_service),
) -> DailyWorkspaceResponse:
    return await service.get(workspace_id, operational_date)
