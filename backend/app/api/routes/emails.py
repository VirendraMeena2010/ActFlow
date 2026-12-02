"""Authenticated read-only categorized Gmail preview API."""

from __future__ import annotations

import asyncio
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import ValidationError as JsonSchemaValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db import get_db_session
from app.db.models import User
from app.integrations.service import IntegrationError
from app.llm.types import LLMError
from app.schemas.actions import ActionProposalCreateRequest, ActionProposalResponse
from app.schemas.email import (
    DraftGenerationRequest,
    DraftRequest,
    DraftResponse,
    EmailContext,
    ProposeSendRequest,
)
from app.schemas.email_preview import EmailPreviewResponse
from app.services.access import get_authorized_workspace
from app.services.action_execution import ActionExecutionService
from app.services.email_draft import DraftGenerationError, EmailDraftService
from app.services.email_intelligence import EmailPreviewError, list_categorized_emails
from app.tools.registry import default_registry

router = APIRouter(prefix="/emails", tags=["Email"])
DRAFT_GENERATION_TIMEOUT_SECONDS = 50
GMAIL_SEND_EMAIL = "gmail.send_email"


@router.post("/drafts", response_model=DraftResponse)
async def generate_email_draft(
    payload: DraftGenerationRequest,
    current_user: User = Depends(get_current_user),
) -> DraftResponse:
    """Generate a user-scoped draft only; this endpoint never sends or stores it."""
    del current_user  # Authentication is required; draft generation has no tenant persistence.
    request = DraftRequest(
        reply_to_message_id=payload.original_email.message_id,
        original_email=EmailContext(
            message_id=payload.original_email.message_id,
            sender=payload.original_email.sender,
            subject=payload.original_email.subject,
            body_preview=payload.original_email.body_preview,
            received_at=payload.original_email.received_at,
        ),
        purpose=payload.purpose,
        tone=payload.tone,
        key_points=payload.key_points,
        max_length=payload.max_length,
    )
    try:
        async with asyncio.timeout(DRAFT_GENERATION_TIMEOUT_SECONDS):
            return await EmailDraftService().generate_draft(request)
    except DraftGenerationError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"message": str(exc), "code": exc.code},
        ) from None
    except LLMError:
        raise HTTPException(
            status_code=503,
            detail={
                "message": "The assistant could not generate a draft right now.",
                "code": "draft_generation_unavailable",
            },
        ) from None
    except TimeoutError:
        raise HTTPException(
            status_code=503,
            detail={
                "message": "Draft generation timed out. Please try again.",
                "code": "draft_generation_timeout",
            },
        ) from None


@router.post(
    "/drafts/propose-send",
    response_model=ActionProposalResponse,
    status_code=status.HTTP_201_CREATED,
)
async def propose_email_send(
    payload: ProposeSendRequest,
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> ActionProposalResponse:
    """Create a pending approval proposal; Gmail write permission is checked at execution."""
    lookup = default_registry().lookup(GMAIL_SEND_EMAIL)
    if not lookup.found or lookup.tool is None:
        raise HTTPException(status_code=503, detail="Email sending is unavailable.")

    parameters = payload.model_dump(
        include={
            "to", "cc", "bcc", "subject", "body",
            "reply_to_message_id", "thread_id",
        },
        exclude_unset=True,
    )
    try:
        Draft202012Validator(
            lookup.tool.input_schema, format_checker=FormatChecker()
        ).validate(parameters)
    except JsonSchemaValidationError:
        raise HTTPException(
            status_code=422,
            detail="Email parameters do not match the registered send contract.",
        ) from None

    if payload.workspace_id is not None:
        workspace = await get_authorized_workspace(
            session, payload.workspace_id, current_user.id
        )
        if workspace.organization_id != payload.organization_id:
            raise HTTPException(
                status_code=403, detail="Workspace does not belong to organization."
            )

    request = ActionProposalCreateRequest(
        organization_id=payload.organization_id,
        workspace_id=payload.workspace_id,
        action_type=GMAIL_SEND_EMAIL,
        action_parameters=parameters,
        approval_required=True,
        expires_in_minutes=payload.expires_in_minutes,
    )
    return await ActionExecutionService(session, current_user.id).create_proposal(
        organization_id=payload.organization_id,
        workspace_id=payload.workspace_id,
        request=request,
    )


@router.get("", response_model=EmailPreviewResponse)
async def get_emails(
    organization_id: UUID = Query(...),
    start_at: datetime | None = Query(default=None),
    end_at: datetime | None = Query(default=None),
    limit: int = Query(default=10, ge=1, le=50),
    session: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
) -> EmailPreviewResponse:
    """Read Gmail metadata and classify it without writing to the database."""
    try:
        return await list_categorized_emails(
            session,
            current_user.id,
            organization_id,
            start_at=start_at,
            end_at=end_at,
            limit=limit,
        )
    except IntegrationError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"message": str(exc), "code": exc.code},
        ) from None
    except EmailPreviewError:
        raise HTTPException(
            status_code=502,
            detail={
                "message": "Gmail returned an invalid email preview.",
                "code": "invalid_provider_response",
            },
        ) from None
