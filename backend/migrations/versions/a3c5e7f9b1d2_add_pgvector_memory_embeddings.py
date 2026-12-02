"""Persist memory embeddings in PostgreSQL using pgvector (ADR-003).

Revision ID: a3c5e7f9b1d2
Revises: f8c2d4e6a9b1

Embeddings are a retrieval representation derived from ``memory_records``; the
relational rows remain authoritative. The unique memory-record foreign key and
the version/fingerprint columns let the repository refuse stale writes.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a3c5e7f9b1d2"
down_revision: str | Sequence[str] | None = "f8c2d4e6a9b1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EMBEDDING_DIMENSIONS = 1536
TABLE = "memory_record_embeddings"
VECTOR_INDEX = "ix_memory_record_embeddings_vector"


def _require_pgvector() -> None:
    """Enable pgvector or fail loudly; another store is never substituted."""
    try:
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    except Exception as exc:  # noqa: BLE001 - re-raised with an actionable message
        raise RuntimeError(
            "pgvector is required for durable memory embeddings but could not be "
            "enabled on this database. Install the pgvector extension (for example "
            "`apt install postgresql-16-pgvector`) or have an administrator run "
            "`CREATE EXTENSION vector` before applying this migration. ActFlow will "
            "not silently fall back to a different persistent vector store."
        ) from exc


def upgrade() -> None:
    _require_pgvector()
    op.create_table(
        TABLE,
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("memory_record_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("content_fingerprint", sa.String(length=64), nullable=False),
        sa.Column(
            "model",
            sa.String(length=100),
            server_default="text-embedding-3-small",
            nullable=False,
        ),
        sa.Column("embedding", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("version_number > 0", name="ck_memory_embeddings_version_positive"),
        sa.ForeignKeyConstraint(
            ["memory_record_id"],
            ["memory_records.id"],
            name="fk_memory_embeddings_memory_record_id_memory_records",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_memory_record_embeddings"),
        sa.UniqueConstraint("memory_record_id", name="uq_memory_embeddings_memory_record"),
    )
    # The column is declared as Text for portability and retyped here so that the
    # DDL works without a pgvector SQLAlchemy type on the migration path.
    op.execute(
        f"ALTER TABLE {TABLE} ALTER COLUMN embedding TYPE vector({EMBEDDING_DIMENSIONS}) "
        "USING embedding::vector"
    )
    op.execute(
        f"CREATE INDEX {VECTOR_INDEX} ON {TABLE} "
        "USING hnsw (embedding vector_cosine_ops)"
    )
    op.create_index(
        "ix_memory_embeddings_fingerprint",
        TABLE,
        ["content_fingerprint"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_memory_embeddings_fingerprint", table_name=TABLE)
    op.execute(f"DROP INDEX IF EXISTS {VECTOR_INDEX}")
    op.drop_table(TABLE)
