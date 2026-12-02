"""Add LangGraph checkpoint tables for durable workflow state.

Creates the ``checkpoints``, ``checkpoint_writes``, and ``checkpoint_migrations``
tables in a dedicated schema (``actflow_checkpoints`` by default) for use by
``langgraph_checkpoint.postgres.AsyncPostgresSaver``.

These tables store LangGraph workflow checkpoints, enabling durable
interruption, resumption, and cross-restart state recovery. They are separate
from ActFlow business tables and contain no business data—only serialized
LangGraph checkpoint state keyed by thread ID.

The thread ID is a SHA-256 hash of ``organization_id:workspace_id:user_id:
thread_id`` (see ``app.llm.langgraph_workflows.ExtractionWorkflow._config``),
which provides tenant isolation at the table-row level.

No data is backfilled. Existing tables are unaffected.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d5e6f7a8b9c0"
down_revision: str | None = "d4e5f6a7b8c9"
branch_labels: str | None = None
depends_on: str | None = None

SCHEMA = "actflow_checkpoints"
TABLE_PREFIX = "actflow_"


def upgrade() -> None:
    op.execute(f'CREATE SCHEMA IF NOT EXISTS {SCHEMA}')

    op.create_table(
        f"{TABLE_PREFIX}checkpoints",
        sa.Column("thread_id", sa.String(255), nullable=False),
        sa.Column("checkpoint_ns", sa.String(255), nullable=False, server_default=""),
        sa.Column("checkpoint_id", sa.String(255), nullable=False),
        sa.Column("parent_checkpoint_id", sa.String(255), nullable=True),
        sa.Column("type", sa.String(64), nullable=False),
        sa.Column("checkpoint", postgresql.JSONB(), nullable=False),
        sa.Column("metadata", postgresql.JSONB(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("thread_id", "checkpoint_ns", "checkpoint_id"),
        schema=SCHEMA,
    )

    op.create_table(
        f"{TABLE_PREFIX}checkpoint_writes",
        sa.Column("thread_id", sa.String(255), nullable=False),
        sa.Column("checkpoint_ns", sa.String(255), nullable=False, server_default=""),
        sa.Column("checkpoint_id", sa.String(255), nullable=False),
        sa.Column("task_id", sa.String(255), nullable=False),
        sa.Column("idx", sa.Integer(), nullable=False),
        sa.Column("channel", sa.String(255), nullable=False),
        sa.Column("type", sa.String(64), nullable=False),
        sa.Column("value", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("thread_id", "checkpoint_ns", "checkpoint_id", "task_id", "idx"),
        schema=SCHEMA,
    )

    op.create_table(
        f"{TABLE_PREFIX}checkpoint_migrations",
        sa.Column("version", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("version"),
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_table(f"{TABLE_PREFIX}checkpoint_migrations", schema=SCHEMA)
    op.drop_table(f"{TABLE_PREFIX}checkpoint_writes", schema=SCHEMA)
    op.drop_table(f"{TABLE_PREFIX}checkpoints", schema=SCHEMA)
    op.execute(f'DROP SCHEMA IF EXISTS {SCHEMA}')
