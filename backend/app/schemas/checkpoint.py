"""Schemas for LangGraph checkpoint management."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CheckpointInfo(BaseModel):
    """Metadata about a stored checkpoint."""

    model_config = ConfigDict(extra="forbid")

    thread_id: str = Field(min_length=1, max_length=255)
    checkpoint_id: str | None = Field(default=None, max_length=255)
    organization_id: UUID
    workspace_id: UUID
    user_id: UUID
    created_at: str | None = Field(default=None, description="ISO-8601 timestamp")
    checkpoint_type: Literal["checkpoint", "write"] = Field(default="checkpoint")


class CheckpointListResponse(BaseModel):
    """Paginated list of checkpoints for a thread."""

    model_config = ConfigDict(extra="forbid")

    thread_id: str
    organization_id: UUID
    workspace_id: UUID
    user_id: UUID
    items: list[CheckpointInfo]
    total: int


class CheckpointResumeRequest(BaseModel):
    """Request to resume a workflow from a checkpoint."""

    model_config = ConfigDict(extra="forbid")

    thread_id: str = Field(min_length=1, max_length=255)
    organization_id: UUID
    workspace_id: UUID
    user_id: UUID


class CheckpointStatusResponse(BaseModel):
    """Status of a checkpoint."""

    model_config = ConfigDict(extra="forbid")

    thread_id: str
    organization_id: UUID
    workspace_id: UUID
    user_id: UUID
    exists: bool
    checkpoint_id: str | None = Field(default=None)
    status: Literal["pending", "completed", "rejected", "failed", "unknown"]
    error: str | None = Field(default=None)


__all__ = [
    "CheckpointInfo",
    "CheckpointListResponse",
    "CheckpointResumeRequest",
    "CheckpointStatusResponse",
]
