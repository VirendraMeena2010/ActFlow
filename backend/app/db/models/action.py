"""Database models for controlled action execution and approval lifecycle.

Implements AC-ACTION-001 through AC-ACTION-008:

* ActionProposal: a proposed external action awaiting review/approval
* ActionExecution: tracking of execution attempts and outcomes

Every state transition is audited. Proposals cannot be executed without prior
approval. Approval binds the exact parameters that may be executed.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class ActionProposal(Base, TimestampMixin):
    """A proposed controlled action awaiting review and approval.

    Lifecycle:
        pending → approved → executing → completed/failed
        pending → rejected
        pending → expired (if not acted upon before expires_at)
    """

    __tablename__ = "action_proposals"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'executing', "
            "'completed', 'failed', 'uncertain', 'expired')",
            name="ck_action_proposals_status",
        ),
        # Every status reachable only after an approval must carry it, not just
        # ``approved`` itself; otherwise executing/completed rows are rejected.
        CheckConstraint(
            "(status IN ('approved', 'executing', 'completed', 'failed', 'uncertain')) = "
            "(approved_by IS NOT NULL AND approved_at IS NOT NULL)",
            name="ck_action_proposals_approval",
        ),
        CheckConstraint(
            "(status IN ('completed', 'failed', 'uncertain')) = (executed_at IS NOT NULL)",
            name="ck_action_proposals_execution",
        ),
        # Implication, not equality: only ``executing`` forbids a completion
        # timestamp. Plain ``approved`` rows have one too few, not one too many.
        CheckConstraint(
            "status <> 'executing' OR executed_at IS NULL",
            name="ck_action_proposals_executing",
        ),
        Index("ix_action_proposals_org_status", "organization_id", "status", "created_at"),
        Index("ix_action_proposals_user", "user_id", "status", "created_at"),
        Index("ix_action_proposals_action_type", "action_type", "status"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    workspace_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True), nullable=True
    )
    user_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    action_type: Mapped[str] = mapped_column(String(100), nullable=False)
    action_parameters: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )  # proposed parameters
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="pending", server_default="pending"
    )
    approval_required: Mapped[bool] = mapped_column(
        nullable=False, default=True, server_default="true"
    )
    approved_by: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # The exact parameters approved for execution. May differ from proposed parameters.
    approval_parameters: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    # Tamper-evident hash of the approved parameters; execution refuses to run
    # when the stored binding no longer matches what was approved.
    approval_binding_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    execution_result: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    version_number: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )

    @property
    def is_terminal(self) -> bool:
        return self.status in {"completed", "failed", "rejected", "expired"}

    @property
    def is_expired(self) -> bool:
        if self.expires_at is None:
            return False
        return datetime.now().astimezone() > self.expires_at


class ActionExecution(Base, TimestampMixin):
    """Tracking of execution attempts for an approved action proposal.

    Each execution attempt is recorded separately to support idempotency
    checking and reconciliation of uncertain outcomes.
    """

    __tablename__ = "action_executions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('started', 'completed', 'failed', 'timeout', 'uncertain')",
            name="ck_action_executions_status",
        ),
        Index("ix_action_executions_proposal", "action_proposal_id", "created_at"),
        # Reconciliation must search the mailbox that actually sent the message,
        # so the executing identity is recorded rather than re-derived later.
        Index("ix_action_executions_integration", "integration_id"),
        # Durable idempotency: the execution key is derived from the proposal and
        # its approval binding, so a repeated execute attempt cannot create a
        # second record for the same approved parameters.
        Index("uq_action_executions_idempotency_key", "idempotency_key", unique=True),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    action_proposal_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("action_proposals.id", ondelete="CASCADE"),
        nullable=False,
    )
    execution_attempt: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="started", server_default="started"
    )
    execution_result: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Durable proof of *which* mailbox performed the execution. Both columns are
    # nullable so legacy rows load, but reconciliation refuses to guess: without
    # a recorded owner it fails safe instead of searching the caller's mailbox.
    execution_user_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    integration_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("google_integrations.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
