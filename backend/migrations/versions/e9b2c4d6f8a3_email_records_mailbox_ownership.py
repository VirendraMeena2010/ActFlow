"""Key email records by mailbox so one mailbox cannot take another's row.

Revision ID: e9b2c4d6f8a3
Revises: d7f9a1c3e5b2

``(organization_id, gmail_id)`` was too coarse: a message exchanged between two
colleagues in one organization carries the same Gmail message id in both mailboxes,
so an upsert from either side rewrote ``user_id`` and the other mailbox lost the
record. The key becomes ``(organization_id, user_id, gmail_id)``.

``user_id`` becomes NOT NULL because it is now part of the record's identity. Rows
with a NULL owner cannot be attributed to any mailbox: every read path already
filters on ``user_id``, so such rows are unreachable and are removed here rather
than guessed at. The user foreign key changes from SET NULL to CASCADE for the same
reason - a NOT NULL column cannot be nulled when a user is deleted.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e9b2c4d6f8a3"
down_revision: str | Sequence[str] | None = "d7f9a1c3e5b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "email_records"
OLD_UNIQUE = "uq_email_records_org_gmail"
NEW_UNIQUE = "uq_email_records_org_user_gmail"
USER_FK = "fk_email_records_user_id_users"


def upgrade() -> None:
    # Unreachable rows (no mailbox owner) must go before the column becomes required.
    op.execute(f"DELETE FROM {TABLE} WHERE user_id IS NULL")
    op.drop_constraint(OLD_UNIQUE, TABLE, type_="unique")
    op.drop_constraint(USER_FK, TABLE, type_="foreignkey")
    op.create_foreign_key(USER_FK, TABLE, "users", ["user_id"], ["id"], ondelete="CASCADE")
    op.alter_column(TABLE, "user_id", existing_type=sa.Uuid(), nullable=False)
    op.create_unique_constraint(NEW_UNIQUE, TABLE, ["organization_id", "user_id", "gmail_id"])


def downgrade() -> None:
    op.drop_constraint(NEW_UNIQUE, TABLE, type_="unique")
    op.alter_column(TABLE, "user_id", existing_type=sa.Uuid(), nullable=True)
    op.drop_constraint(USER_FK, TABLE, type_="foreignkey")
    op.create_foreign_key(USER_FK, TABLE, "users", ["user_id"], ["id"], ondelete="SET NULL")
    op.create_unique_constraint(OLD_UNIQUE, TABLE, ["organization_id", "gmail_id"])
