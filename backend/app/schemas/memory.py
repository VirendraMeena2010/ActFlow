from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from app.memory.types import MemoryScope, MemoryStatus, MemoryType

MemoryContent = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
]
ChangeReason = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
]
Summary = Annotated[str, StringConstraints(strip_whitespace=True, max_length=240)]
FactKey = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[a-z0-9][a-z0-9._/-]*$"
    ),
]


class MemoryCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: UUID | None = None
    organization_id: UUID | None = None
    scope: MemoryScope = MemoryScope.PRIVATE
    memory_type: MemoryType
    content: MemoryContent
    summary: Summary | None = None
    fact_key: FactKey | None = None
    source_message_id: UUID | None = None
    valid_until: AwareDatetime | None = None

    @model_validator(mode="after")
    def validate_context(self) -> Self:
        if self.workspace_id is None:
            if self.organization_id is None:
                raise ValueError("an organization or workspace context is required")
            if self.scope not in {MemoryScope.ADMIN_PRIVATE, MemoryScope.ORGANIZATION}:
                raise ValueError("this memory scope requires a workspace context")
            if self.source_message_id is not None:
                raise ValueError("conversation sources require a workspace context")
        return self


class MemoryUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1, strict=True)
    content: MemoryContent | None = None
    summary: Summary | None = None
    status: Literal["active", "excluded"] | None = None
    valid_until: AwareDatetime | None = None
    change_reason: ChangeReason | None = None

    @model_validator(mode="after")
    def validate_changes(self) -> Self:
        changes = self.model_fields_set & {"content", "summary", "status", "valid_until"}
        if not changes:
            raise ValueError("at least one supported memory change is required")
        if ("content" in changes and self.content is None) or (
            "status" in changes and self.status is None
        ):
            raise ValueError("content and status cannot be null")
        if changes & {"content", "summary"} and self.change_reason is None:
            raise ValueError("a change reason is required for a correction")
        return self


class MemorySupersedeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1, strict=True)
    content: MemoryContent
    summary: Summary | None = None
    source_message_id: UUID | None = None
    valid_until: AwareDatetime | None = None
    change_reason: ChangeReason


class MemorySearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: UUID | None = None
    organization_id: UUID | None = None
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
    memory_type: MemoryType | None = None
    scope: MemoryScope | None = None
    source_type: Literal["user_input", "conversation"] | None = None
    updated_since: AwareDatetime | None = None
    limit: int = Field(default=10, ge=1, le=20, strict=True)

    @model_validator(mode="after")
    def validate_context(self) -> Self:
        if self.workspace_id is None:
            if self.organization_id is None:
                raise ValueError("an organization or workspace context is required")
            if self.scope not in {None, MemoryScope.ADMIN_PRIVATE, MemoryScope.ORGANIZATION}:
                raise ValueError("this memory scope requires a workspace context")
        return self


class MemoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    workspace_id: UUID | None
    owner_user_id: UUID | None
    created_by: UUID
    scope: MemoryScope
    memory_type: MemoryType
    content: str
    summary: str | None
    fact_key: str | None
    source_type: str
    source_reference: str | None
    verification_status: str
    status: MemoryStatus
    valid_from: datetime
    valid_until: datetime | None
    created_at: datetime
    updated_at: datetime
    version_number: int
    supersedes_id: UUID | None
    can_edit: bool
    is_current: bool


class MemoryVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    version_number: int
    content_snapshot: str
    summary_snapshot: str | None
    change_type: str
    change_reason: str | None
    changed_by: UUID | None
    created_at: datetime


class MemoryDetailResponse(MemoryResponse):
    versions: list[MemoryVersionResponse]
    versions_total: int


class MemoryListResponse(BaseModel):
    items: list[MemoryResponse]
    total: int
    limit: int
    offset: int


class ScoredMemoryResponse(BaseModel):
    memory: MemoryResponse
    score: float


class MemorySearchResponse(BaseModel):
    items: list[ScoredMemoryResponse]
    method: Literal["lexical"] = "lexical"
