"""Store resumable Gmail synchronization continuation state.

Revision ID: b4d8e2f6a1c9
Revises: e9b2c4d6f8a3

A sync reads at most a bounded number of pages per invocation. Before this
revision a read that hit that bound could only decline to advance the checkpoint,
so every retry re-read the same first pages and a mailbox larger than the bound
never progressed past it.

The row now stores the provider's own continuation for the page that was *not*
read, together with the query it belongs to:

* ``continuation_mode`` - ``full`` (a mailbox listing) or ``incremental`` (a
  history query);
* ``continuation_token`` - the provider's ``nextPageToken``;
* ``continuation_cursor`` - the ``startHistoryId`` an incremental token was issued
  against, required to reissue that same query;
* ``continuation_checkpoint`` - the checkpoint the read must commit when it
  completes (for a full listing, the profile ``historyId`` captured before its
  first page, so changes that arrive mid-scan are replayed rather than skipped);
* ``continuation_started_at`` - when the pending read began, used to discard a
  continuation old enough that its token and baseline can no longer be trusted.

The continuation is *not* a checkpoint. Every column is nullable: existing rows
have no pending read and are unaffected. No data migration is needed, and none is
performed.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b4d8e2f6a1c9"
down_revision: str | Sequence[str] | None = "e9b2c4d6f8a3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "gmail_sync_states"
CONSTRAINT = "ck_gmail_sync_states_continuation"
COLUMNS = (
    "continuation_mode",
    "continuation_token",
    "continuation_cursor",
    "continuation_checkpoint",
    "continuation_started_at",
)


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("continuation_mode", sa.String(length=16), nullable=True))
    op.add_column(TABLE, sa.Column("continuation_token", sa.String(length=2048), nullable=True))
    op.add_column(TABLE, sa.Column("continuation_cursor", sa.String(length=128), nullable=True))
    op.add_column(
        TABLE, sa.Column("continuation_checkpoint", sa.String(length=128), nullable=True)
    )
    op.add_column(
        TABLE, sa.Column("continuation_started_at", sa.DateTime(timezone=True), nullable=True)
    )
    # Mode and token are meaningful only together: a pending read without a token
    # (or a token without a mode) could never be resumed and must not exist.
    op.create_check_constraint(
        CONSTRAINT,
        TABLE,
        "(continuation_mode IS NULL AND continuation_token IS NULL) OR "
        "(continuation_mode IN ('full', 'incremental') AND continuation_token IS NOT NULL)",
    )


def downgrade() -> None:
    op.drop_constraint(CONSTRAINT, TABLE, type_="check")
    op.drop_column(TABLE, "continuation_started_at")
    op.drop_column(TABLE, "continuation_checkpoint")
    op.drop_column(TABLE, "continuation_cursor")
    op.drop_column(TABLE, "continuation_token")
    op.drop_column(TABLE, "continuation_mode")
