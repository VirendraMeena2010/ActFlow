from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_workspace_access
from app.db import get_db_session
from app.db.models import Conversation, Message, User, Workspace
from app.llm.factory import get_llm_gateway
from app.llm.gateway import LLMGateway
from app.schemas.conversation import (
    ConversationCreateRequest,
    ConversationResponse,
    MessageCreateRequest,
    MessageResponse,
    MessageSubmitResponse,
)
from app.services.conversation import (
    create_conversation,
    get_conversation,
    list_conversations,
    list_messages,
    submit_user_message,
)

router = APIRouter(tags=["Conversations"])


def _conversation_response(conversation: Conversation) -> ConversationResponse:
    return ConversationResponse(
        id=str(conversation.id),
        organization_id=str(conversation.organization_id),
        workspace_id=str(conversation.workspace_id),
        daily_workspace_id=(
            str(conversation.daily_workspace_id) if conversation.daily_workspace_id else None
        ),
        created_by=str(conversation.created_by) if conversation.created_by else None,
        title=conversation.title,
        conversation_type=conversation.conversation_type,
        origin=conversation.origin,
        status=conversation.status,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
    )


def _message_response(message: Message) -> MessageResponse:
    return MessageResponse(
        id=str(message.id),
        conversation_id=str(message.conversation_id),
        organization_id=str(message.organization_id),
        sender_type=message.sender_type,
        sender_id=str(message.sender_id) if message.sender_id else None,
        message_type=message.message_type,
        content=message.content,
        sequence_number=message.sequence_number,
        status=message.status,
        created_at=message.created_at,
        content_metadata=message.content_metadata,
    )


async def _require_conversation_access(
    conversation_id: UUID,
    current_user: User,
    session: AsyncSession,
) -> tuple[Conversation, Workspace]:
    conversation = await get_conversation(session, conversation_id, user_id=current_user.id)
    if conversation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="conversation not found")
    workspace = await require_workspace_access(
        workspace_id=conversation.workspace_id, current_user=current_user, session=session
    )
    return conversation, workspace


@router.post(
    "/conversations",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_workspace_conversation(
    payload: ConversationCreateRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ConversationResponse:
    workspace = await require_workspace_access(
        workspace_id=payload.workspace_id, current_user=current_user, session=session
    )
    conversation = await create_conversation(
        session,
        workspace=workspace,
        created_by=current_user.id,
        title=payload.title,
        conversation_type=payload.conversation_type,
        daily_workspace_id=payload.daily_workspace_id,
    )
    return _conversation_response(conversation)


@router.get("/conversations", response_model=list[ConversationResponse])
async def list_workspace_conversations(
    workspace_id: UUID = Query(...),
    conversation_type: Literal["general", "daily_user", "daily_system"] | None = Query(
        default=None
    ),
    daily_workspace_id: UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[ConversationResponse]:
    workspace = await require_workspace_access(
        workspace_id=workspace_id, current_user=current_user, session=session
    )
    conversations = await list_conversations(
        session,
        workspace_id=workspace.id,
        user_id=current_user.id,
        conversation_type=conversation_type,
        daily_workspace_id=daily_workspace_id,
    )
    return [_conversation_response(item) for item in conversations]


@router.get("/conversations/{conversation_id}", response_model=ConversationResponse)
async def get_conversation_detail(
    conversation_id: UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> ConversationResponse:
    conversation, _workspace = await _require_conversation_access(
        conversation_id, current_user, session
    )
    return _conversation_response(conversation)


@router.get("/conversations/{conversation_id}/messages", response_model=list[MessageResponse])
async def get_conversation_messages(
    conversation_id: UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[MessageResponse]:
    conversation, _workspace = await _require_conversation_access(
        conversation_id, current_user, session
    )
    messages = await list_messages(session, conversation.id, user_id=current_user.id)
    return [_message_response(item) for item in messages]


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=MessageSubmitResponse,
    status_code=status.HTTP_201_CREATED,
)
async def submit_conversation_message(
    conversation_id: UUID,
    payload: MessageCreateRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
    gateway: LLMGateway = Depends(get_llm_gateway),
) -> MessageSubmitResponse:
    conversation, _workspace = await _require_conversation_access(
        conversation_id, current_user, session
    )
    user_message, assistant_message, generation_error = await submit_user_message(
        session,
        conversation=conversation,
        user_id=current_user.id,
        content=payload.content,
        gateway=gateway,
    )
    return MessageSubmitResponse(
        conversation_id=str(conversation.id),
        user_message=_message_response(user_message),
        assistant_message=_message_response(assistant_message),
        generation_error=generation_error,
    )
