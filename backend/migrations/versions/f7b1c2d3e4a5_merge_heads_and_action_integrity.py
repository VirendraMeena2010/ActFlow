"""Merge migration heads and repair action-execution persistence.

Merges the two divergent heads (``d5e6f7a8b9c0`` checkpoint tables and
``e5f6a7b8c9d0`` employee password fields) and fixes the controlled-action
tables so they can actually store the lifecycle the service implements:

* ``action_parameters``, ``approval_parameters``, ``execution_result`` and
  ``action_executions.execution_result`` were ``TEXT`` while the application
  assigned dictionaries; they become ``JSONB`` with existing text converted.
  Unparseable legacy text is preserved as an empty object/null rather than
  aborting the upgrade, because the previous columns had no format contract.
* adds ``approval_binding_hash`` so a changed approval binding is detectable.
* adds the ``uncertain`` proposal status so an unconfirmed external side effect
  is recorded as such instead of being reported as success or failure.
* repairs ``ck_action_proposals_approval`` and ``ck_action_proposals_executing``.
  The original definitions only permitted approval metadata to exist while the
  proposal was still ``approved`` and required ``executed_at`` to be null for
  every non-``executing`` row, which made the documented lifecycle
  (pending -> approved -> executing -> completed/failed/uncertain) impossible to
  persist.
* makes the execution idempotency key unique so a repeated execution attempt
  for the same approved parameters cannot create a second durable record.

Downgrade note: the pre-merge constraints cannot represent an executed
proposal, so the downgrade refuses to run while any proposal is ``executing``,
``completed``, ``failed`` or ``uncertain`` instead of silently rewriting
business state.

Revision ID: f7b1c2d3e4a5
Revises: d5e6f7a8b9c0, e5f6a7b8c9d0
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f7b1c2d3e4a5"
down_revision: str | Sequence[str] | None = ("d5e6f7a8b9c0", "e5f6a7b8c9d0")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_OLD_PROPOSAL_STATUS = (
    "status IN ('pending', 'approved', 'rejected', 'executing', "
    "'completed', 'failed', 'expired')"
)
_NEW_PROPOSAL_STATUS = (
    "status IN ('pending', 'approved', 'rejected', 'executing', "
    "'completed', 'failed', 'uncertain', 'expired')"
)

# Statuses that must carry the approval authorising the external action.
_APPROVED_LIFECYCLE = "('approved', 'executing', 'completed', 'failed', 'uncertain')"

_OLD_APPROVAL_CHECK = (
    "(status = 'approved') = (approved_by IS NOT NULL AND approved_at IS NOT NULL)"
)
_NEW_APPROVAL_CHECK = (
    f"(status IN {_APPROVED_LIFECYCLE}) = "
    "(approved_by IS NOT NULL AND approved_at IS NOT NULL)"
)

_OLD_EXECUTING_CHECK = (
    "(status = 'executing') = (executed_at IS NULL AND approved_by IS NOT NULL)"
)
# Implication form: an executing proposal has no completion timestamp, while
# every other status may or may not have one (see the execution constraint).
_NEW_EXECUTING_CHECK = "status <> 'executing' OR executed_at IS NULL"

_OLD_EXECUTED_CHECK = "(status IN ('completed', 'failed')) = (executed_at IS NOT NULL)"
_NEW_EXECUTED_CHECK = (
    "(status IN ('completed', 'failed', 'uncertain')) = (executed_at IS NOT NULL)"
)

_IDEMPOTENCY_INDEX = "uq_action_executions_idempotency_key"

_UNEXECUTED_STATUSES = ("executing", "completed", "failed", "uncertain")

# Tolerates legacy TEXT values that were never valid JSON. Dropped again once
# the columns are converted so the application schema is unchanged.
_JSONB_HELPER = """
CREATE FUNCTION actflow_migration_to_jsonb(value text, fallback jsonb)
RETURNS jsonb AS $$
BEGIN
    IF value IS NULL OR btrim(value) = '' THEN
        RETURN fallback;
    END IF;
    RETURN value::jsonb;
EXCEPTION WHEN others THEN
    RETURN fallback;
END;
$$ LANGUAGE plpgsql
"""


def _to_jsonb(table: str, column: str, *, default_object: bool) -> None:
    fallback = "'{}'::jsonb" if default_object else "NULL::jsonb"
    # PostgreSQL cannot automatically cast an existing text column default
    # (e.g. '{}') to jsonb during ALTER COLUMN ... TYPE jsonb. Drop the
    # default first, convert the column, then restore a jsonb-typed default.
    op.execute(sa.text(f"ALTER TABLE {table} ALTER COLUMN {column} DROP DEFAULT"))
    op.execute(
        sa.text(
            f"ALTER TABLE {table} ALTER COLUMN {column} TYPE jsonb USING "
            f"actflow_migration_to_jsonb({column}::text, {fallback})"
        )
    )
    if default_object:
        op.execute(
            sa.text(f"ALTER TABLE {table} ALTER COLUMN {column} SET DEFAULT '{{}}'::jsonb")
        )


def upgrade() -> None:
    op.execute(_JSONB_HELPER)
    _to_jsonb("action_proposals", "action_parameters", default_object=True)
    _to_jsonb("action_proposals", "approval_parameters", default_object=False)
    _to_jsonb("action_proposals", "execution_result", default_object=False)
    _to_jsonb("action_executions", "execution_result", default_object=False)
    op.execute(sa.text("DROP FUNCTION actflow_migration_to_jsonb(text, jsonb)"))

    op.add_column(
        "action_proposals",
        sa.Column("approval_binding_hash", sa.String(length=64), nullable=True),
    )

    for name, condition in (
        ("ck_action_proposals_status", _NEW_PROPOSAL_STATUS),
        ("ck_action_proposals_approval", _NEW_APPROVAL_CHECK),
        ("ck_action_proposals_execution", _NEW_EXECUTED_CHECK),
        ("ck_action_proposals_executing", _NEW_EXECUTING_CHECK),
    ):
        op.drop_constraint(name, "action_proposals", type_="check")
        op.create_check_constraint(name, "action_proposals", condition)

    op.create_index(
        _IDEMPOTENCY_INDEX,
        "action_executions",
        ["idempotency_key"],
        unique=True,
    )


def downgrade() -> None:
    # Offline (``--sql``) rendering has no data to inspect; the guard applies to
    # real downgrades only.
    if not op.get_context().as_sql:
        executed = op.get_bind().execute(
            sa.text(
                "SELECT count(*) FROM action_proposals WHERE status IN "
                "('executing', 'completed', 'failed', 'uncertain')"
            )
        ).scalar()
        if executed:
            raise RuntimeError(
                "Downgrade refused: the pre-merge constraints reject executed "
                f"action proposals and {executed} exist. Resolve or archive them first."
            )

    op.drop_index(_IDEMPOTENCY_INDEX, table_name="action_executions")

    for name, condition in (
        ("ck_action_proposals_executing", _OLD_EXECUTING_CHECK),
        ("ck_action_proposals_execution", _OLD_EXECUTED_CHECK),
        ("ck_action_proposals_approval", _OLD_APPROVAL_CHECK),
        ("ck_action_proposals_status", _OLD_PROPOSAL_STATUS),
    ):
        op.drop_constraint(name, "action_proposals", type_="check")
        op.create_check_constraint(name, "action_proposals", condition)

    op.drop_column("action_proposals", "approval_binding_hash")

    for table, column in (
        ("action_executions", "execution_result"),
        ("action_proposals", "execution_result"),
        ("action_proposals", "approval_parameters"),
        ("action_proposals", "action_parameters"),
    ):
        op.alter_column(
            table,
            column,
            existing_type=postgresql.JSONB(),
            type_=sa.Text(),
            postgresql_using=f"{column}::text",
            existing_nullable=True,
        )
