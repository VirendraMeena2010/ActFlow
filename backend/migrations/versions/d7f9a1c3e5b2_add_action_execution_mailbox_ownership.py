"""Record which mailbox performed an action execution (reconciliation ownership).

Revision ID: d7f9a1c3e5b2
Revises: c6e8f0a2b4d1

Reconciliation must search the Gmail mailbox that actually sent a message. Before
this revision the execution record did not identify that mailbox, so a search
could run against whichever account the reconciling user happened to have
connected, reporting a sent message as absent.

Both columns are nullable so existing rows load unchanged. They are intentionally
*not* backfilled: ownership cannot be invented for historical executions, and the
reconciliation path refuses to guess when either column is NULL. Rediscovering an
owner would require an assumption about which account sent a past message, which
this migration deliberately does not make.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d7f9a1c3e5b2"
down_revision: str | Sequence[str] | None = "c6e8f0a2b4d1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "action_executions"
USER_FK = "fk_action_executions_execution_user_id_users"
INTEGRATION_FK = "fk_action_executions_integration_id_google_integrations"
INTEGRATION_INDEX = "ix_action_executions_integration"


def upgrade() -> None:
    op.add_column(
        TABLE,
        sa.Column("execution_user_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.add_column(
        TABLE,
        sa.Column("integration_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    # SET NULL keeps audit history if the user or integration is later removed;
    # reconciliation then fails safe rather than searching an arbitrary mailbox.
    op.create_foreign_key(
        USER_FK, TABLE, "users", ["execution_user_id"], ["id"], ondelete="SET NULL"
    )
    op.create_foreign_key(
        INTEGRATION_FK,
        TABLE,
        "google_integrations",
        ["integration_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(INTEGRATION_INDEX, TABLE, ["integration_id"])


def downgrade() -> None:
    op.drop_index(INTEGRATION_INDEX, table_name=TABLE)
    op.drop_constraint(INTEGRATION_FK, TABLE, type_="foreignkey")
    op.drop_constraint(USER_FK, TABLE, type_="foreignkey")
    op.drop_column(TABLE, "integration_id")
    op.drop_column(TABLE, "execution_user_id")
