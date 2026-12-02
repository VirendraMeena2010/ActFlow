from datetime import datetime
from typing import Any, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ConversationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workspace_id: UUID
    title: str | None = Field(default=None, max_length=255)
    conversation_type: Literal["general", "daily_user"] = "general"
    daily_workspace_id: UUID | None = None

    @model_validator(mode="after")
    def validate_environment(self) -> Self:
        if (self.conversation_type == "general") != (self.daily_workspace_id is None):
            raise ValueError(
                "General threads have no day; Daily threads require an explicit day ID"
            )
        return self


class ConversationResponse(BaseModel):
    id: str
    organization_id: str
    workspace_id: str
    daily_workspace_id: str | None
    created_by: str | None
    title: str | None
    conversation_type: str
    origin: str
    status: str
    created_at: datetime
    updated_at: datetime


class MessageCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str = Field(min_length=1, max_length=32000)


class MessageResponse(BaseModel):
    id: str
    conversation_id: str
    organization_id: str
    sender_type: str
    sender_id: str | None
    message_type: str
    content: str
    sequence_number: int
    status: str
    created_at: datetime
    content_metadata: dict[str, Any] | None = None


class MessageSubmitResponse(BaseModel):
    conversation_id: str
    user_message: MessageResponse
    assistant_message: MessageResponse
    generation_error: str | None = None
