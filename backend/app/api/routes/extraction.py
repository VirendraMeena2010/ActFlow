from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.background.client import (
    ExtractionJobResponse,
    QueueExtractionRequest,
    enqueue_extraction,
    job_status,
)
from app.db import get_db_session
from app.db.models import User
from app.domains.extraction import ExtractionError
from app.schemas.extraction import (
    ApproveResponse,
    ExtractionSuggestionResponse,
    ExtractRequest,
    ExtractResponse,
    SuggestionEditRequest,
)
from app.services.extraction import ExtractionService, _suggestion_response

router = APIRouter(prefix="/extractions", tags=["Extraction"])
logger = structlog.get_logger(__name__)


async def extraction_session(
    session: AsyncSession = Depends(get_db_session),
) -> AsyncIterator[AsyncSession]:
    try:
        yield session
    except SQLAlchemyError as exc:
        await session.rollback()
        logger.error("extraction_database_failure", exception_type=type(exc).__name__)
        raise ExtractionError(
            "Extraction is temporarily unavailable. Please try again.",
            status_code=503,
            code="extraction_unavailable",
        ) from exc


def extraction_service(
    session: AsyncSession = Depends(extraction_session, scope="function"),
    current_user: User = Depends(get_current_user),
) -> ExtractionService:
    return ExtractionService(session, current_user.id)


@router.post("", response_model=ExtractResponse, status_code=status.HTTP_201_CREATED)
async def extract_suggestions(
    payload: ExtractRequest,
    service: ExtractionService = Depends(extraction_service),
) -> ExtractResponse:
    workspace_id = await service.conversation_workspace(payload.conversation_id)
    suggestions = await service.extract_suggestions(payload.conversation_id, workspace_id)
    return ExtractResponse(suggestions=suggestions, extracted_at=datetime.now(UTC))


@router.get("", response_model=list[ExtractionSuggestionResponse])
async def list_extraction_suggestions(
    conversation_id: UUID,
    service: ExtractionService = Depends(extraction_service),
) -> list[ExtractionSuggestionResponse]:
    workspace_id = await service.conversation_workspace(conversation_id)
    return await service.list_suggestions(conversation_id, workspace_id)


@router.patch("/{suggestion_id}/approve", response_model=ApproveResponse)
async def approve_suggestion(
    suggestion_id: UUID,
    workspace_id: UUID,
    payload: SuggestionEditRequest,
    service: ExtractionService = Depends(extraction_service),
) -> ApproveResponse:
    return await service.approve_suggestion(
        suggestion_id, workspace_id, payload.expected_version, payload
    )


@router.post("/jobs", response_model=ExtractionJobResponse, status_code=202)
async def enqueue_extraction_job(
    payload: QueueExtractionRequest,
    request: Request,
    idempotency_key: UUID = Header(alias="Idempotency-Key"),
    service: ExtractionService = Depends(extraction_service),
) -> ExtractionJobResponse:
    queue = request.app.state.job_queue
    if not request.app.state.settings.background_jobs_enabled or queue is None:
        raise HTTPException(503, "Background extraction is not enabled.")
    return await enqueue_extraction(service, queue, payload, idempotency_key)


@router.get("/jobs/{job_id}", response_model=ExtractionJobResponse)
async def extraction_job_status(
    job_id: UUID,
    conversation_id: UUID,
    workspace_id: UUID,
    request: Request,
    service: ExtractionService = Depends(extraction_service),
) -> ExtractionJobResponse:
    queue = request.app.state.job_queue
    if not request.app.state.settings.background_jobs_enabled or queue is None:
        raise HTTPException(503, "Background extraction is not enabled.")
    return await job_status(service, queue, job_id, conversation_id, workspace_id)


@router.patch("/{suggestion_id}/reject", response_model=ExtractionSuggestionResponse)
async def reject_suggestion(
    suggestion_id: UUID,
    workspace_id: UUID,
    expected_version: int = Query(ge=1),
    service: ExtractionService = Depends(extraction_service),
) -> ExtractionSuggestionResponse:
    suggestion = await service.reject_suggestion(suggestion_id, workspace_id, expected_version)
    return _suggestion_response(suggestion)


@router.patch("/{suggestion_id}/dismiss", response_model=ExtractionSuggestionResponse)
async def dismiss_suggestion(
    suggestion_id: UUID,
    workspace_id: UUID,
    expected_version: int = Query(ge=1),
    service: ExtractionService = Depends(extraction_service),
) -> ExtractionSuggestionResponse:
    suggestion = await service.dismiss_suggestion(suggestion_id, workspace_id, expected_version)
    return _suggestion_response(suggestion)
