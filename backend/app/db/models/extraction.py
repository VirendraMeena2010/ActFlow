import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.db.models.conversation import Conversation, Message


class WorkExtractionSuggestion(Base, TimestampMixin):
    __tablename__ = "work_extraction_suggestions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "organization_id"],
            ["workspaces.id", "workspaces.organization_id"],
            ondelete="RESTRICT",
            name="fk_extraction_suggestions_workspace_scope",
        ),
        ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["message_id"], ["messages.id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        CheckConstraint("kind IN ('task', 'commitment')", name="ck_extraction_suggestions_kind"),
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'dismissed')",
            name="ck_extraction_suggestions_status",
        ),
        CheckConstraint(
            "proposed_priority IN ('low', 'medium', 'high', 'urgent')",
            name="ck_extraction_suggestions_priority",
        ),
        CheckConstraint("version_number >= 1", name="ck_extraction_suggestions_version"),
        CheckConstraint(
            "(kind <> 'task') OR (proposed_owner_id IS NULL)",
            name="ck_extraction_suggestions_task_fields",
        ),
        CheckConstraint(
            "(kind <> 'commitment') OR (proposed_assigned_to IS NULL)",
            name="ck_extraction_suggestions_commitment_fields",
        ),
        Index(
            "ix_extraction_suggestions_org_workspace_status",
            "organization_id",
            "workspace_id",
            "status",
            "created_at",
        ),
        Index("ix_extraction_suggestions_conversation", "conversation_id"),
        Index("ix_extraction_suggestions_message", "message_id"),
        Index("ix_extraction_suggestions_created_by", "created_by"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, index=True
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
    )
    message_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("messages.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="pending", server_default="pending"
    )
    proposed_title: Mapped[str] = mapped_column(String(255), nullable=False)
    proposed_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    proposed_priority: Mapped[str] = mapped_column(
        String(32), nullable=False, default="medium", server_default="medium"
    )
    proposed_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    proposed_assigned_to: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    proposed_owner_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    proposed_committed_to: Mapped[str | None] = mapped_column(String(240), nullable=True)
    evidence_quote: Mapped[str | None] = mapped_column(Text, nullable=True)
    model_output: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    version_number: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )

    conversation: Mapped["Conversation"] = relationship()
    message: Mapped["Message"] = relationship()
