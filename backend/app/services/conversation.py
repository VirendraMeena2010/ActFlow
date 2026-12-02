from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import structlog
from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.context.service import ContextAssemblyService
from app.context.types import (
    CONTEXT_PREFIX,
    AssembledContext,
    ContextAssemblyError,
    ContextSource,
    render_context_item,
)
from app.db import session_factory
from app.db.models import DailyWorkspace, Workspace
from app.db.models.conversation import (
    Conversation,
    ConversationOrigin,
    ConversationStatus,
    ConversationType,
    Message,
    MessageStatus,
    MessageType,
    SenderType,
)
from app.guardrails.policy import EnforcementDecision, GuardrailContext, build_default_registry
from app.guardrails.service import GuardrailsService
from app.llm.gateway import LLMGateway
from app.llm.persistence import persist_usage
from app.llm.types import (
    InvalidResponseError,
    LLMMessage,
    LLMRequest,
    TaskType,
    public_error_message,
)
from app.memory.context import (
    MEMORY_CONTEXT_POLICY,
    MemoryContext,
    filter_stale_memory_history,
    history_memory_ids,
)
from app.memory.service import MemoryService
from app.memory.types import MemoryError
from app.services.access import get_authorized_workspace
from app.services.audit import record_audit_event

logger = structlog.get_logger(__name__)

USER_CREATEABLE_TYPES = {ConversationType.GENERAL, ConversationType.DAILY_USER}
MAX_PROMPT_CHARACTERS = 48000
MAX_PROMPT_HISTORY_MESSAGES = 20
GENERATION_TIMEOUT_SECONDS = 45.0
CLEANUP_TIMEOUT_SECONDS = 5.0
PROCESSING_GRACE_SECONDS = 90


def _validate_type_for_workspace(conversation_type: str, workspace: Workspace) -> None:
    if conversation_type not in USER_CREATEABLE_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="unsupported conversation type",
        )


async def _authorized_day(
    session: AsyncSession, workspace: Workspace, user_id: UUID, day_id: UUID
) -> DailyWorkspace:
    result = await session.execute(
        select(DailyWorkspace).where(
            DailyWorkspace.id == day_id,
            DailyWorkspace.organization_id == workspace.organization_id,
            DailyWorkspace.workspace_id == workspace.id,
            DailyWorkspace.user_id == user_id,
        )
    )
    day = result.scalar_one_or_none()
    if (
        day is None
        or day.id != day_id
        or day.organization_id != workspace.organization_id
        or day.workspace_id != workspace.id
        or day.user_id != user_id
    ):
        raise HTTPException(status_code=404, detail="authorized Daily Workspace not found")
    return day


async def _authorize_conversation_owner(
    session: AsyncSession, conversation: Conversation, workspace: Workspace, user_id: UUID
) -> None:
    if conversation.organization_id != workspace.organization_id:
        raise HTTPException(status_code=404, detail="conversation not found")
    if conversation.conversation_type == ConversationType.GENERAL:
        if conversation.created_by != user_id or conversation.daily_workspace_id is not None:
            raise HTTPException(status_code=404, detail="conversation not found")
    elif conversation.conversation_type in {
        ConversationType.DAILY_USER,
        ConversationType.DAILY_SYSTEM,
    }:
        if conversation.daily_workspace_id is None:
            raise HTTPException(
                status_code=409, detail="legacy Daily thread requires explicit date association"
            )
        if (
            conversation.conversation_type == ConversationType.DAILY_USER
            and conversation.created_by != user_id
        ):
            raise HTTPException(status_code=404, detail="conversation not found")
        await _authorized_day(session, workspace, user_id, conversation.daily_workspace_id)
    else:
        raise HTTPException(status_code=404, detail="conversation not found")


async def create_system_conversation_with_message(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    user_id: UUID,
    daily_workspace_id: UUID,
    title: str,
    content: str,
    origin: str,
    event_id: str,
) -> Conversation:
    """Atomically create a date-bound system thread with its first assistant message."""
    if origin != ConversationOrigin.SYSTEM:
        raise HTTPException(status_code=422, detail="Invalid system conversation origin.")
    if not content.strip() or len(content) > 24000:
        raise HTTPException(status_code=422, detail="Invalid meeting preparation content.")
    try:
        workspace = await get_authorized_workspace(session, workspace_id, user_id, lock=True)
        if workspace.status != "active":
            raise HTTPException(status_code=404, detail="Daily workspace not found.")
        day = await _authorized_day(session, workspace, user_id, daily_workspace_id)
        conversation = Conversation(
            id=uuid4(),
            organization_id=workspace.organization_id,
            workspace_id=workspace.id,
            daily_workspace_id=day.id,
            created_by=None,
            title=title[:255],
            conversation_type=ConversationType.DAILY_SYSTEM,
            origin=origin,
            status=ConversationStatus.ACTIVE,
            extra_metadata={"meeting_event_id": event_id},
        )
        message = Message(
            id=uuid4(),
            conversation_id=conversation.id,
            organization_id=workspace.organization_id,
            sender_type=SenderType.ASSISTANT,
            sender_id=None,
            message_type=MessageType.TEXT,
            content=content.strip(),
            sequence_number=1,
            status=MessageStatus.COMPLETED,
            content_metadata={"workflow": "meeting_preparation"},
        )
        session.add_all([conversation, message])
        await record_audit_event(
            session,
            organization_id=workspace.organization_id,
            actor_user_id=user_id,
            event_type="daily.meeting_preparation.created",
            target_type="conversation",
            target_id=conversation.id,
            details={
                "workspace_id": str(workspace.id),
                "daily_workspace_id": str(day.id),
                "operational_date": day.operational_date.isoformat(),
                "event_id": event_id,
                "conversation_type": ConversationType.DAILY_SYSTEM,
            },
        )
        await session.flush()
        await session.commit()
        await session.refresh(conversation)
        return conversation
    except HTTPException:
        await session.rollback()
        raise
    except (IntegrityError, SQLAlchemyError):
        await session.rollback()
        raise HTTPException(
            status_code=503, detail="Meeting preparation could not be saved. Please retry."
        ) from None
    except BaseException:
        await session.rollback()
        raise


async def create_conversation(
    session: AsyncSession,
    *,
    workspace: Workspace,
    created_by: UUID,
    title: str | None,
    conversation_type: str,
    daily_workspace_id: UUID | None = None,
) -> Conversation:
    _validate_type_for_workspace(conversation_type, workspace)
    workspace = await get_authorized_workspace(session, workspace.id, created_by, lock=True)
    if workspace.status != "active":
        raise HTTPException(status_code=409, detail="workspace is archived")
    if (conversation_type == ConversationType.GENERAL) != (daily_workspace_id is None):
        raise HTTPException(
            status_code=400, detail="Daily threads require a day; General threads have none"
        )
    if daily_workspace_id is not None:
        await _authorized_day(session, workspace, created_by, daily_workspace_id)
    conversation = Conversation(
        id=uuid4(),
        organization_id=workspace.organization_id,
        workspace_id=workspace.id,
        daily_workspace_id=daily_workspace_id,
        created_by=created_by,
        title=title.strip() if title else None,
        conversation_type=conversation_type,
        origin=ConversationOrigin.USER,
        status=ConversationStatus.ACTIVE,
    )
    session.add(conversation)
    await record_audit_event(
        session,
        organization_id=workspace.organization_id,
        actor_user_id=created_by,
        event_type="conversation.created",
        target_type="conversation",
        target_id=conversation.id,
        details={
            "conversation_type": conversation_type,
            "workspace_id": str(workspace.id),
            "daily_workspace_id": str(daily_workspace_id) if daily_workspace_id else None,
        },
    )
    try:
        await session.flush()
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail="conversation state changed; refresh") from exc
    except SQLAlchemyError:
        await session.rollback()
        raise
    await session.refresh(conversation)
    return conversation


async def list_conversations(
    session: AsyncSession,
    *,
    workspace_id: UUID,
    user_id: UUID,
    conversation_type: str | None = None,
    daily_workspace_id: UUID | None = None,
) -> list[Conversation]:
    workspace = await get_authorized_workspace(session, workspace_id, user_id)
    if conversation_type is not None and conversation_type not in {
        ConversationType.GENERAL,
        ConversationType.DAILY_USER,
        ConversationType.DAILY_SYSTEM,
    }:
        raise HTTPException(status_code=400, detail="unsupported conversation type")
    mixed_daily = conversation_type is None and daily_workspace_id is not None
    if conversation_type is None and daily_workspace_id is None:
        conversation_type = ConversationType.GENERAL
    if not mixed_daily and (conversation_type == ConversationType.GENERAL) != (
        daily_workspace_id is None
    ):
        raise HTTPException(
            status_code=400, detail="Daily listing requires a day; General listing has none"
        )
    if daily_workspace_id is not None:
        await _authorized_day(session, workspace, user_id, daily_workspace_id)
    stmt = (
        select(Conversation)
        .where(
            Conversation.workspace_id == workspace_id,
            Conversation.organization_id == workspace.organization_id,
            Conversation.status == ConversationStatus.ACTIVE,
            Conversation.deleted_at.is_(None),
        )
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
    )
    if mixed_daily:
        stmt = stmt.where(
            Conversation.conversation_type.in_(
                (ConversationType.DAILY_USER, ConversationType.DAILY_SYSTEM)
            ),
            (Conversation.created_by == user_id)
            | (Conversation.conversation_type == ConversationType.DAILY_SYSTEM),
        )
    else:
        stmt = stmt.where(Conversation.conversation_type == conversation_type)
    if not mixed_daily and conversation_type != ConversationType.DAILY_SYSTEM:
        stmt = stmt.where(Conversation.created_by == user_id)
    stmt = stmt.where(Conversation.daily_workspace_id == daily_workspace_id)
    result = await session.execute(stmt)
    return list(result.scalars().all())


async def get_conversation(
    session: AsyncSession, conversation_id: UUID, *, user_id: UUID, lock: bool = False
) -> Conversation | None:
    result = await session.execute(
        select(Conversation)
        .where(
            Conversation.id == conversation_id,
            Conversation.deleted_at.is_(None),
        )
        .execution_options(populate_existing=True)
    )
    conversation = result.scalar_one_or_none()
    if conversation is None:
        return None
    workspace = await get_authorized_workspace(
        session, conversation.workspace_id, user_id, lock=lock
    )
    if lock:
        result = await session.execute(
            select(Conversation)
            .where(
                Conversation.id == conversation_id,
                Conversation.deleted_at.is_(None),
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        conversation = result.scalar_one_or_none()
        if conversation is None:
            return None
    await _authorize_conversation_owner(session, conversation, workspace, user_id)
    return conversation


async def list_messages(
    session: AsyncSession,
    conversation_id: UUID,
    *,
    user_id: UUID,
    through_sequence: int | None = None,
    limit: int | None = None,
) -> list[Message]:
    conversation = await get_conversation(session, conversation_id, user_id=user_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="conversation not found")
    statement = (
        select(Message)
        .where(
            Message.conversation_id == conversation_id,
            Message.organization_id == conversation.organization_id,
            Message.deleted_at.is_(None),
        )
        .order_by(Message.sequence_number.asc())
    )
    if through_sequence is not None:
        statement = statement.where(Message.sequence_number <= through_sequence)
    if limit is not None:
        if not 1 <= limit <= 50:
            raise ValueError("Invalid generation history bound")
        statement = statement.order_by(None).order_by(Message.sequence_number.desc()).limit(limit)
    result = await session.execute(statement)
    messages = list(result.scalars().all())
    return list(reversed(messages)) if limit is not None else messages


async def _next_sequence(session: AsyncSession, conversation_id: UUID) -> int:
    result = await session.execute(
        select(func.coalesce(func.max(Message.sequence_number), 0)).where(
            Message.conversation_id == conversation_id
        )
    )
    return int(result.scalar_one()) + 1


def _system_prompt(conversation: Conversation) -> str:
    environment = (
        "Daily Workspace"
        if conversation.conversation_type.startswith("daily")
        else "General Assistant"
    )
    return (
        "You are ActFlow, an AI executive assistant for founders and business leaders. "
        "Be concise, practical, and business-focused. "
        "Do not claim to have sent email, changed a calendar, or executed any external action. "
        "Do not merge Daily Workspace and General Assistant conversation histories. "
        f"Current environment: {environment}."
    )


def _build_context_message(assembled: AssembledContext) -> str:
    if assembled.context_message is not None:
        return assembled.context_message
    # Memory has its own complete, uncertainty-bearing representation. History
    # stays in conversation roles, never duplicated as ordinary user context.
    note = ContextAssemblyService.failure_note(assembled.failed_sources)
    lines: list[str] = []
    characters = len(CONTEXT_PREFIX) + len(note)
    for item in assembled.items:
        if item.source in {ContextSource.CONVERSATION_HISTORY, ContextSource.PERSISTENT_MEMORY}:
            continue
        line = render_context_item(item) + "\n"
        if characters + len(line) <= 8000:
            lines.append(line)
            characters += len(line)
    return CONTEXT_PREFIX + "".join(lines) + note if lines or note else ""


def _prompt_characters(messages: list[LLMMessage]) -> int:
    return sum(len(message.content) + len(message.role) + 64 for message in messages)


def _bounded_history(history: list[Message], character_budget: int) -> list[Message]:
    selected: list[Message] = []
    characters = 0
    for message in reversed(history):
        if message.status != MessageStatus.COMPLETED or message.sender_type not in {
            SenderType.USER,
            SenderType.ASSISTANT,
        }:
            continue
        size = len(message.content) + len(message.sender_type) + 64
        if size + characters > character_budget:
            if not selected:
                raise ContextAssemblyError(
                    "The message exceeds the prompt budget.", status_code=422
                )
            break
        selected.append(message)
        characters += size
        if len(selected) >= MAX_PROMPT_HISTORY_MESSAGES:
            break
    return list(reversed(selected))


def _history_to_llm_messages(
    conversation: Conversation,
    history: list[Message],
    *,
    memory_context: MemoryContext | None = None,
    context_message: str | None = None,
) -> list[LLMMessage]:
    policy = _system_prompt(conversation)
    if memory_context is not None and memory_context.message is not None:
        policy += " " + MEMORY_CONTEXT_POLICY
    messages = [LLMMessage(role="system", content=policy)]
    if memory_context is not None and memory_context.message is not None:
        messages.append(memory_context.message)
    if context_message:
        messages.append(LLMMessage(role="user", content=context_message))
    history = _bounded_history(history, MAX_PROMPT_CHARACTERS - _prompt_characters(messages))
    for item in history:
        if item.sender_type == SenderType.USER:
            messages.append(LLMMessage(role="user", content=item.content))
        elif item.sender_type == SenderType.ASSISTANT:
            messages.append(LLMMessage(role="assistant", content=item.content))
    if _prompt_characters(messages) > MAX_PROMPT_CHARACTERS:
        raise ContextAssemblyError("Context exceeds the prompt budget.", status_code=422)
    return messages


async def _reconcile_processing_turns(session: AsyncSession, conversation: Conversation) -> None:
    result = await session.execute(
        select(Message)
        .where(
            Message.conversation_id == conversation.id,
            Message.organization_id == conversation.organization_id,
            Message.sender_type == SenderType.ASSISTANT,
            Message.status.in_([MessageStatus.PENDING, MessageStatus.PROCESSING]),
            Message.deleted_at.is_(None),
        )
        .with_for_update()
    )
    cutoff = datetime.now(UTC) - timedelta(seconds=PROCESSING_GRACE_SECONDS)
    for message in result.scalars().all():
        started = message.created_at
        if started is None or started.replace(tzinfo=started.tzinfo or UTC) > cutoff:
            raise HTTPException(
                status_code=409, detail="A reply is still processing. Refresh before sending again."
            )
        message.status = MessageStatus.FAILED
        message.content = ""
        message.content_metadata = {
            "request_id": str(message.id),
            "error": "The interrupted reply expired. Please send a new message.",
        }


async def _finalize_generation(
    session: AsyncSession,
    *,
    conversation_id: UUID,
    organization_id: UUID,
    message_id: UUID,
    message_status: str,
    content: str,
    metadata: dict[str, object],
    rollback: bool = False,
) -> Message:
    async with asyncio.timeout(CLEANUP_TIMEOUT_SECONDS):
        if rollback:
            await session.rollback()
        result = await session.execute(
            update(Message)
            .where(
                Message.id == message_id,
                Message.conversation_id == conversation_id,
                Message.organization_id == organization_id,
                Message.status == MessageStatus.PROCESSING,
                Message.deleted_at.is_(None),
            )
            .values(status=message_status, content=content, content_metadata=metadata)
            .returning(Message)
            .execution_options(populate_existing=True)
        )
        message = result.scalar_one_or_none()
        if message is None:
            raise HTTPException(
                status_code=409, detail="The reply state changed. Refresh the conversation."
            )
        await session.commit()
        return message


async def submit_user_message(
    session: AsyncSession,
    *,
    conversation: Conversation,
    user_id: UUID,
    content: str,
    gateway: LLMGateway,
) -> tuple[Message, Message, str | None]:
    authorized = await get_conversation(session, conversation.id, user_id=user_id, lock=True)
    if authorized is None:
        raise HTTPException(status_code=404, detail="conversation not found")
    conversation = authorized
    if conversation.status != ConversationStatus.ACTIVE:
        raise HTTPException(status_code=409, detail="conversation is archived")
    text = content.strip()
    if not text or len(text) > 32000:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="content is required")

    await _reconcile_processing_turns(session, conversation)
    user_seq = await _next_sequence(session, conversation.id)
    user_message = Message(
        id=uuid4(),
        conversation_id=conversation.id,
        organization_id=conversation.organization_id,
        sender_type=SenderType.USER,
        sender_id=user_id,
        message_type=MessageType.TEXT,
        content=text,
        sequence_number=user_seq,
        status=MessageStatus.COMPLETED,
    )
    assistant_message = Message(
        id=uuid4(),
        conversation_id=conversation.id,
        organization_id=conversation.organization_id,
        sender_type=SenderType.ASSISTANT,
        sender_id=None,
        message_type=MessageType.TEXT,
        content="",
        sequence_number=user_seq + 1,
        status=MessageStatus.PROCESSING,
        content_metadata={"generation_started_at": datetime.now(UTC).isoformat()},
    )
    session.add_all([user_message, assistant_message])
    if not conversation.title:
        conversation.title = text[:80]
    await session.commit()
    await session.refresh(user_message)
    await session.refresh(assistant_message)

    conversation_id = conversation.id
    organization_id = conversation.organization_id
    workspace_id = conversation.workspace_id
    assistant_id = assistant_message.id
    correlation_id = structlog.contextvars.get_contextvars().get("request_id")
    if not isinstance(correlation_id, str):
        correlation_id = str(assistant_id)
    generation_error: str | None = None
    pending_error: BaseException | None = None
    provider_called = False
    response = None
    completed = False
    try:
        async with asyncio.timeout(GENERATION_TIMEOUT_SECONDS):
            history = await list_messages(
                session,
                conversation_id,
                user_id=user_id,
                through_sequence=user_seq,
                limit=MAX_PROMPT_HISTORY_MESSAGES,
            )
            memory_service = MemoryService(session, user_id)
            versions = await memory_service.current_shared_versions(
                workspace_id, history_memory_ids(history), organization_id=organization_id
            )
            # Stale or untracked grounding is removed before any context assembly
            # and before calculating dependencies inherited by the new answer.
            history = filter_stale_memory_history(history, versions)
            context_service = ContextAssemblyService(
                session=session,
                user_id=user_id,
                workspace_id=workspace_id,
                organization_id=organization_id,
                session_factory=session_factory,
            )
            assembled = await context_service.assemble_context(
                conversation_id=conversation_id,
                query=text,
                history_messages=history,
            )
            if (
                assembled.conversation_id != str(conversation_id)
                or assembled.organization_id != str(organization_id)
                or assembled.workspace_id != str(workspace_id)
                or assembled.user_id != str(user_id)
                or assembled.memory_context is None
            ):
                raise ContextAssemblyError("Context not found.", status_code=404)
            memory_context = assembled.memory_context
            context_message = _build_context_message(assembled)
            prefix = _history_to_llm_messages(
                conversation,
                [],
                memory_context=memory_context,
                context_message=context_message,
            )
            history = _bounded_history(history, MAX_PROMPT_CHARACTERS - _prompt_characters(prefix))
            memory_metadata = memory_context.metadata(history)
            if memory_metadata.get("references_complete") is not True:
                raise MemoryError("Memory dependencies are incomplete.", status_code=503)
            dependency_versions = _metadata_dependencies(memory_metadata)
            await _require_current_dependencies(
                memory_service, workspace_id, organization_id, dependency_versions
            )
            context_text = "\n".join(
                message.content for message in prefix if message.role != "system"
            )
            if context_text:
                result = GuardrailsService(build_default_registry()).evaluate_input(
                    context=GuardrailContext(
                        request_id=str(assistant_id),
                        correlation_id=correlation_id,
                        workflow="context_assembly",
                        user_id=str(user_id),
                        organization_id=str(organization_id),
                        workspace_id=str(workspace_id),
                    ),
                    content=context_text,
                    referenced_organization_id=str(organization_id),
                    referenced_workspace_id=str(workspace_id),
                )
                if result.decision != EnforcementDecision.ALLOW:
                    raise ContextAssemblyError("Retrieved context was rejected.", status_code=400)
            request = LLMRequest(
                messages=_history_to_llm_messages(
                    conversation,
                    history,
                    memory_context=memory_context,
                    context_message=context_message,
                ),
                task_type=TaskType.GENERAL,
                organization_id=str(organization_id),
                workspace_id=str(workspace_id),
                request_id=str(assistant_id),
                trace_id=assistant_id.hex,
                correlation_id=correlation_id,
                workflow_id=str(conversation_id),
                user_id=str(user_id),
            )
            await session.commit()
            provider_called = True
            response = await gateway.complete(request)
            if (
                not isinstance(response.content, str)
                or not response.content.strip()
                or len(response.content) > 64000
            ):
                raise InvalidResponseError("Invalid assistant response.")
            # Revalidate after provider latency. Revocation or corrected/deleted
            # memory must not publish an answer assembled from obsolete facts.
            authorized = await get_conversation(
                session, conversation_id, user_id=user_id, lock=True
            )
            if (
                authorized is None
                or authorized.workspace_id != workspace_id
                or authorized.organization_id != organization_id
            ):
                raise HTTPException(status_code=404, detail="conversation not found")
            await _require_current_dependencies(
                memory_service, workspace_id, organization_id, dependency_versions
            )
            assistant_message = await _finalize_generation(
                session,
                conversation_id=conversation_id,
                organization_id=organization_id,
                message_id=assistant_id,
                message_status=MessageStatus.COMPLETED,
                content=response.content,
                metadata={
                    "provider": response.provider,
                    "model": response.model,
                    "request_id": str(assistant_id),
                    "correlation_id": correlation_id,
                    "workflow_id": str(conversation_id),
                    "fallback_used": response.fallback_used,
                    "retries": response.retries,
                    "context_sources": assembled.source_summary,
                    "context_item_count": assembled.item_count,
                    "context_total_characters": assembled.total_characters,
                    "context_failed_sources": [source.value for source in assembled.failed_sources],
                    "memory_context": memory_metadata,
                    "prompt_characters": _prompt_characters(request.messages),
                },
            )
            completed = True
    except asyncio.CancelledError as exc:
        pending_error = exc
        generation_error = "The reply was cancelled. Please refresh the conversation."
    except MemoryError as exc:
        generation_error = "Memory context is temporarily unavailable. Please try again."
        if exc.status_code in {401, 403, 404}:
            pending_error = HTTPException(status_code=404, detail="conversation not found")
    except (ContextAssemblyError, HTTPException) as exc:
        generation_error = "Authorized context is unavailable. Please refresh the conversation."
        if exc.status_code in {401, 403, 404}:
            pending_error = HTTPException(status_code=404, detail="conversation not found")
    except Exception as exc:
        generation_error = public_error_message(exc)
        logger.warning(
            "conversation_generation_failed",
            request_id=str(assistant_id),
            conversation_id=str(conversation_id),
            error_type=type(exc).__name__,
        )

    if not completed:
        cleanup = asyncio.create_task(
            _finalize_generation(
                session,
                conversation_id=conversation_id,
                organization_id=organization_id,
                message_id=assistant_id,
                message_status=MessageStatus.CANCELLED
                if isinstance(pending_error, asyncio.CancelledError)
                else MessageStatus.FAILED,
                content="",
                metadata={"request_id": str(assistant_id), "error": generation_error},
                rollback=True,
            )
        )
        try:
            assistant_message = await asyncio.shield(cleanup)
        except Exception as exc:
            logger.warning(
                "conversation_cleanup_failed",
                request_id=str(assistant_id),
                error_type=type(exc).__name__,
            )
            if pending_error is None:
                pending_error = HTTPException(
                    status_code=503,
                    detail="Reply state could not be saved. Refresh before retrying.",
                )
        finally:
            if not cleanup.done():
                cleanup.cancel()
                await asyncio.gather(cleanup, return_exceptions=True)
    if provider_called and getattr(gateway, "persist", None) is None:
        records = getattr(gateway, "usage_records", [])
        usage_record = next(
            (
                dict(record)
                for record in reversed(records)
                if record.get("request_id") == str(assistant_id)
            ),
            None,
        )
        if usage_record is None:
            usage_record = {
                "request_id": str(assistant_id),
                "provider": response.provider if response else "unknown",
                "model": response.model if response else "unknown",
                "task_type": TaskType.GENERAL.value,
                "input_tokens": response.usage.input_tokens if response else 0,
                "output_tokens": response.usage.output_tokens if response else 0,
                "total_tokens": response.usage.total_tokens if response else 0,
                "retry_count": response.retries if response else 0,
                "fallback_used": response.fallback_used if response else False,
                "usage_reported_by_provider": response.usage.provider_reported
                if response
                else False,
                "latency_ms": response.latency_ms if response else 0,
            }
        usage_record.update(
            organization_id=organization_id,
            workspace_id=workspace_id,
            status="success" if completed else "failed",
        )
        try:
            async with asyncio.timeout(2.0):
                await persist_usage(session, usage_record)
        except Exception as exc:
            logger.warning("llm_usage_persistence_failed", error_type=type(exc).__name__)
            async with asyncio.timeout(CLEANUP_TIMEOUT_SECONDS):
                await session.rollback()
    if pending_error is not None:
        raise pending_error
    async with asyncio.timeout(CLEANUP_TIMEOUT_SECONDS):
        await session.refresh(user_message)
        await session.refresh(conversation)
    return user_message, assistant_message, generation_error


async def _require_current_dependencies(
    service: MemoryService, workspace_id: UUID, organization_id: UUID, dependencies: dict[UUID, int]
) -> None:
    versions = await service.current_shared_versions(
        workspace_id, set(dependencies), organization_id=organization_id
    )
    if any(versions.get(memory_id) != version for memory_id, version in dependencies.items()):
        raise MemoryError(
            "Memory dependencies changed.", status_code=503, code="stale_memory_context"
        )


def _metadata_dependencies(metadata: dict[str, object]) -> dict[UUID, int]:
    references = metadata.get("references")
    if not isinstance(references, list):
        raise MemoryError("Invalid memory dependencies.", status_code=503)
    dependencies: dict[UUID, int] = {}
    for reference in references:
        if (
            not isinstance(reference, dict)
            or not isinstance(reference.get("id"), str)
            or type(reference.get("version")) is not int
            or reference["version"] < 1
        ):
            raise MemoryError("Invalid memory dependencies.", status_code=503)
        try:
            identifier = UUID(reference["id"])
        except ValueError as exc:
            raise MemoryError("Invalid memory dependencies.", status_code=503) from exc
        if identifier in dependencies and dependencies[identifier] != reference["version"]:
            raise MemoryError("Conflicting memory dependencies.", status_code=503)
        dependencies[identifier] = reference["version"]
    return dependencies
