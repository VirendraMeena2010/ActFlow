"""Authenticated queue admission and status for the existing extraction workflow."""

from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid5

import structlog
from arq.connections import ArqRedis
from arq.jobs import Job
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict
from redis.exceptions import RedisError

from app.background.jobs import COMPLETION_EVENT, ExtractionJobFailed, completion_result
from app.background.settings import QUEUE_NAME, deserialize_job
from app.db.models.audit_event import AuditEvent
from app.services.background_jobs import record_enqueued
from app.services.extraction import ExtractionService

logger = structlog.get_logger(__name__)


class QueueExtractionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    conversation_id: UUID
    workspace_id: UUID


class ExtractionJobResponse(BaseModel):
    job_id: UUID
    status: Literal["queued", "deferred", "in_progress", "completed", "failed"]
    suggestion_count: int | None = None


async def job_status(
    service: ExtractionService,
    queue: ArqRedis,
    job_id: UUID,
    conversation_id: UUID,
    workspace_id: UUID,
) -> ExtractionJobResponse:
    workspace = await service.validate_request(conversation_id, workspace_id)
    receipt = await service.session.get(AuditEvent, job_id)
    if receipt is not None:
        details = receipt.details if isinstance(receipt.details, dict) else {}
        if (
            receipt.event_type == COMPLETION_EVENT
            and receipt.organization_id == workspace.organization_id
            and receipt.actor_user_id == service.user_id
            and details.get("workspace_id") == str(workspace_id)
            and details.get("conversation_id") == str(conversation_id)
        ):
            try:
                receipt_result = completion_result(
                    receipt,
                    job_id=job_id,
                    organization_id=workspace.organization_id,
                    actor=service.user_id,
                    workspace=workspace_id,
                    conversation=conversation_id,
                )
            except ExtractionJobFailed:
                raise HTTPException(503, "The extraction completion record is invalid.") from None
            return ExtractionJobResponse(
                job_id=job_id,
                status="completed",
                suggestion_count=receipt_result["suggestion_count"],
            )
        raise HTTPException(404, "Extraction job not found.")
    job = Job(str(job_id), queue, _queue_name=QUEUE_NAME, _deserializer=deserialize_job)
    try:
        info = await job.info()
        if (
            info is None
            or info.function != "process_extraction"
            or info.kwargs
            != {
                "conversation_id": str(conversation_id),
                "workspace_id": str(workspace_id),
                "user_id": str(service.user_id),
            }
        ):
            raise HTTPException(404, "Extraction job not found.")
        result = await job.result_info()
        if result is not None:
            if result.success:
                raise HTTPException(
                    503, "The committed extraction receipt is unavailable. Refresh to reconcile."
                )
            return ExtractionJobResponse(job_id=job_id, status="failed")
        state = await job.status()
        if state.value not in {"queued", "deferred", "in_progress"}:
            raise HTTPException(404, "Extraction job not found.")
        return ExtractionJobResponse.model_validate({"job_id": job_id, "status": state.value})
    except (RedisError, ValueError, TypeError):
        raise HTTPException(503, "The extraction queue is temporarily unavailable.") from None


async def enqueue_extraction(
    service: ExtractionService,
    queue: ArqRedis,
    payload: QueueExtractionRequest,
    idempotency_key: UUID,
) -> ExtractionJobResponse:
    workspace = await service.validate_request(payload.conversation_id, payload.workspace_id)
    job_id = uuid5(
        NAMESPACE_URL,
        f"actflow:extraction:v1:{workspace.organization_id}:{workspace.id}:"
        f"{service.user_id}:{payload.conversation_id}:{idempotency_key}",
    )
    receipt = await service.session.get(AuditEvent, job_id)
    if receipt is None:
        try:
            await queue.enqueue_job(
                "process_extraction",
                _job_id=str(job_id),
                conversation_id=str(payload.conversation_id),
                workspace_id=str(payload.workspace_id),
                user_id=str(service.user_id),
            )
        except RedisError:
            raise HTTPException(503, "The extraction queue is temporarily unavailable.") from None
        try:
            await record_enqueued(
                service.session,
                job_id=str(job_id),
                function_name="process_extraction",
                organization_id=workspace.organization_id,
                workspace_id=workspace.id,
                user_id=service.user_id,
            )
        except Exception as exc:
            logger.error(
                "background_job_record_unavailable_after_enqueue",
                job_id=str(job_id),
                function_name="process_extraction",
                exception_type=type(exc).__name__,
            )
            raise HTTPException(
                503,
                "The extraction job was queued but durable tracking is unavailable. "
                "Retry with the same idempotency key; the job may already be running.",
            ) from None
    return await job_status(service, queue, job_id, payload.conversation_id, payload.workspace_id)
