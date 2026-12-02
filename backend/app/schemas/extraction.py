from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    model_validator,
)

from app.domains.extraction import ExtractionKind, ExtractionStatus
from app.domains.work import WorkPriority
from app.schemas.work import CommittedTo, WorkDescription, WorkTitle


def require_iso_timestamp(value: object) -> object:
    if isinstance(value, datetime):
        return value
    if not isinstance(value, str) or "t" not in value.lower():
        raise ValueError("a timezone-aware ISO timestamp is required")
    return value


ExtractionTimestamp = Annotated[AwareDatetime, BeforeValidator(require_iso_timestamp)]


class ExtractionItem(BaseModel):
    """A single validated extraction proposal emitted by the model."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["task", "commitment"]
    title: WorkTitle
    description: WorkDescription | None = None
    priority: WorkPriority = WorkPriority.MEDIUM
    due_at: ExtractionTimestamp | None = None
    assigned_to: UUID | None = None
    owner_id: UUID | None = None
    committed_to: CommittedTo | None = None
    evidence_quote: str | None = None

    @model_validator(mode="after")
    def validate_kind_fields(self) -> "ExtractionItem":
        if self.kind == "task" and self.owner_id is not None:
            raise ValueError("owner_id is not valid for a task extraction")
        if self.kind == "commitment" and self.assigned_to is not None:
            raise ValueError("assigned_to is not valid for a commitment extraction")
        if self.kind == "commitment" and self.owner_id is None:
            self.owner_id = self.owner_id  # kept explicit; service fills creator when missing
        return self


class ExtractionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ExtractionItem] = Field(default_factory=list)


class ExtractionSuggestionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    workspace_id: UUID
    conversation_id: UUID
    message_id: UUID
    kind: ExtractionKind
    status: ExtractionStatus
    proposed_title: str
    proposed_description: str | None
    proposed_priority: WorkPriority
    proposed_due_at: datetime | None
    proposed_assigned_to: UUID | None
    proposed_owner_id: UUID | None
    proposed_committed_to: str | None
    evidence_quote: str | None
    decided_at: datetime | None
    decided_by: UUID | None
    version_number: int
    created_at: datetime
    updated_at: datetime


class ExtractRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: UUID


class ExtractResponse(BaseModel):
    suggestions: list[ExtractionSuggestionResponse]
    extracted_at: datetime


class SuggestionEditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1, strict=True)
    title: WorkTitle | None = None
    description: WorkDescription | None = None
    priority: WorkPriority | None = None
    due_at: ExtractionTimestamp | None = None
    assigned_to: UUID | None = None
    owner_id: UUID | None = None
    committed_to: CommittedTo | None = None


class ApproveResponse(BaseModel):
    kind: ExtractionKind
    record_id: UUID
    suggestion_id: UUID
