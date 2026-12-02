"""Durable pgvector embeddings for memory records (ADR-003).

PostgreSQL with the ``vector`` extension is the authoritative vector store.
Embeddings are a *retrieval representation* only: ``memory_records`` remains the
single source of truth, every candidate is re-checked against the authorized
record rows, and a record with no usable embedding is simply absent from the
semantic candidates rather than being silently mistranslated.

Properties enforced here:

* an embedding is stored only at the exact version and content fingerprint it
  was generated for, so a stale write can never resurrect outdated content;
* search joins ``memory_records`` and applies the version/fingerprint match,
  liveness, tenant scope, and an explicit authorized-identifier filter in SQL;
* embedding generation and storage are best-effort: a provider or database
  failure never fails a memory write and never raises past this module.

No full email or conversation content is stored here — only the memory record's
own text, which the user authored or confirmed.
"""

from __future__ import annotations

import asyncio
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import structlog
from sqlalchemy import bindparam, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings

logger = structlog.get_logger(__name__)

EMBEDDING_MODEL = "text-embedding-3-small"
EMBEDDING_DIMENSIONS = 1536
MAX_EMBEDDING_TEXT_CHARACTERS = 8000
MAX_SEARCH_RESULTS = 100
MAX_SCOPED_RECORD_IDS = 500

TABLE = "memory_record_embeddings"


class EmbeddingError(RuntimeError):
    """An embedding cannot be represented or persisted safely."""


@dataclass(frozen=True)
class EmbeddingMatch:
    """One durable similarity result."""

    memory_record_id: UUID
    version_number: int
    score: float


def validate_embedding(vector: object) -> list[float]:
    """Return a finite, correctly dimensioned dense vector or raise."""
    if not isinstance(vector, (list, tuple)):
        raise EmbeddingError("An embedding must be a sequence of numbers.")
    if len(vector) != EMBEDDING_DIMENSIONS:
        raise EmbeddingError(
            f"An embedding must have exactly {EMBEDDING_DIMENSIONS} dimensions."
        )
    values: list[float] = []
    for value in vector:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise EmbeddingError("An embedding must contain only numbers.")
        number = float(value)
        if not math.isfinite(number):
            raise EmbeddingError("An embedding must contain only finite numbers.")
        values.append(number)
    return values


def vector_literal(vector: object) -> str:
    """Render a validated vector in pgvector's textual input form."""
    return "[" + ",".join(repr(value) for value in validate_embedding(vector)) + "]"


def record_fingerprint(record: Any) -> str:
    """Return the stored content fingerprint an embedding is bound to."""
    fingerprint = getattr(record, "content_hash", None)
    if not isinstance(fingerprint, str) or not fingerprint:
        raise EmbeddingError("A memory record without a content fingerprint cannot be indexed.")
    return fingerprint


async def store_embedding(
    session: AsyncSession,
    record: Any,
    vector: object,
    *,
    model: str = EMBEDDING_MODEL,
) -> bool:
    """Upsert the embedding for a memory record at its current version.

    A write is ignored when a newer version is already stored, which is what
    keeps a slow, concurrent embedding from overwriting fresher content.
    """
    literal = vector_literal(vector)
    fingerprint = record_fingerprint(record)
    version = getattr(record, "version_number", None)
    if type(version) is not int or version < 1:
        raise EmbeddingError("A memory record without a positive version cannot be indexed.")
    statement = text(
        f"""
        INSERT INTO {TABLE}
            (id, memory_record_id, version_number, content_fingerprint, model, embedding)
        VALUES
            (:id, :memory_record_id, :version_number, :content_fingerprint, :model,
             CAST(:embedding AS vector))
        ON CONFLICT (memory_record_id) DO UPDATE SET
            version_number = EXCLUDED.version_number,
            content_fingerprint = EXCLUDED.content_fingerprint,
            model = EXCLUDED.model,
            embedding = EXCLUDED.embedding,
            updated_at = now()
        WHERE {TABLE}.version_number <= EXCLUDED.version_number
        RETURNING memory_record_id
        """
    )
    result = await session.execute(
        statement,
        {
            "id": str(uuid4()),
            "memory_record_id": str(record.id),
            "version_number": version,
            "content_fingerprint": fingerprint,
            "model": model,
            "embedding": literal,
        },
    )
    return result.scalar_one_or_none() is not None


async def delete_embedding(session: AsyncSession, record_id: UUID) -> bool:
    """Remove the embedding for a memory record. Idempotent."""
    result = await session.execute(
        text(f"DELETE FROM {TABLE} WHERE memory_record_id = :memory_record_id"),
        {"memory_record_id": str(record_id)},
    )
    return bool(getattr(result, "rowcount", 0))


async def search_embeddings(
    session: AsyncSession,
    *,
    query_vector: object,
    limit: int = 10,
    record_ids: Sequence[UUID] | None = None,
    organization_id: UUID | None = None,
    workspace_id: UUID | None = None,
    now: datetime | None = None,
) -> list[EmbeddingMatch]:
    """Rank durably persisted memory embeddings by cosine similarity.

    The caller must supply an authorization scope: either the identifiers of
    records it has already authorized, or the organization (and optionally the
    workspace) it is acting for. Tenant filtering happens in SQL against
    ``memory_records``; it is never applied only in Python.
    """
    if type(limit) is not int or not 1 <= limit <= MAX_SEARCH_RESULTS:
        raise EmbeddingError("Invalid embedding search limit.")
    scoped_ids: list[str] | None = None
    if record_ids is not None:
        scoped_ids = [str(record_id) for record_id in record_ids]
        if len(scoped_ids) > MAX_SCOPED_RECORD_IDS:
            raise EmbeddingError("Too many memory records were supplied for semantic ranking.")
        if not scoped_ids:
            return []
    if scoped_ids is None and organization_id is None:
        raise EmbeddingError("An authorization scope is required for embedding search.")

    literal = vector_literal(query_vector)
    conditions = [
        "e.version_number = r.version_number",
        "e.content_fingerprint = r.content_hash",
        "r.deleted_at IS NULL",
        "r.status = 'active'",
        "r.valid_from <= :now",
        "(r.valid_until IS NULL OR r.valid_until > :now)",
    ]
    parameters: dict[str, Any] = {
        "embedding": literal,
        "limit": limit,
        "now": now or datetime.now(UTC),
    }
    if organization_id is not None:
        conditions.append("r.organization_id = :organization_id")
        parameters["organization_id"] = str(organization_id)
    if workspace_id is not None:
        conditions.append("r.workspace_id = :workspace_id")
        parameters["workspace_id"] = str(workspace_id)
    if scoped_ids is not None:
        conditions.append("r.id::text IN :record_ids")
        parameters["record_ids"] = scoped_ids

    sql = f"""
        SELECT e.memory_record_id,
               e.version_number,
               1 - (e.embedding <=> CAST(:embedding AS vector)) AS score
        FROM {TABLE} e
        JOIN memory_records r ON r.id = e.memory_record_id
        WHERE {" AND ".join(conditions)}
        ORDER BY e.embedding <=> CAST(:embedding AS vector)
        LIMIT :limit
    """
    statement = text(sql)
    if scoped_ids is not None:
        statement = statement.bindparams(bindparam("record_ids", expanding=True))
    rows = (await session.execute(statement, parameters)).all()
    matches: list[EmbeddingMatch] = []
    for row in rows:
        score = row[2]
        if not isinstance(score, (int, float)) or not math.isfinite(float(score)):
            continue
        matches.append(
            EmbeddingMatch(
                memory_record_id=row[0],
                version_number=int(row[1]),
                score=max(0.0, min(1.0, float(score))),
            )
        )
    return matches


_embedder: Any | None = None
_embedder_lock = asyncio.Lock()


def _build_embedder() -> Any | None:
    settings = get_settings()
    if not settings.llm_openai_api_key:
        return None
    from langchain_community.embeddings import OpenAIEmbeddings

    return OpenAIEmbeddings(  # type: ignore[call-arg]
        model=EMBEDDING_MODEL,
        openai_api_key=settings.llm_openai_api_key,
        base_url=settings.llm_openai_base_url or None,
        request_timeout=settings.llm_timeout_seconds,
        max_retries=settings.llm_max_retries,
    )


async def get_embedder() -> Any | None:
    """Return the shared embedding provider, or None when it is not configured."""
    global _embedder
    if _embedder is not None:
        return _embedder
    async with _embedder_lock:
        if _embedder is None:
            _embedder = _build_embedder()
    return _embedder


async def generate_embedding(content: str) -> list[float] | None:
    """Embed memory content, returning None when the provider is unavailable.

    A missing provider, a timeout, a provider error, and an unusable vector are
    all reported as None so the caller can leave the record non-indexed instead
    of failing the memory write.
    """
    normalized = " ".join(str(content).split())
    if not normalized:
        return None
    embedder = await get_embedder()
    if embedder is None:
        return None
    try:
        vector = await embedder.aembed_query(normalized[:MAX_EMBEDDING_TEXT_CHARACTERS])
    except Exception as exc:
        logger.warning("memory_embedding_generation_failed", exception_type=type(exc).__name__)
        return None
    try:
        return validate_embedding(vector)
    except EmbeddingError as exc:
        logger.warning("memory_embedding_invalid", reason=str(exc))
        return None


__all__ = [
    "EMBEDDING_DIMENSIONS",
    "EMBEDDING_MODEL",
    "EmbeddingError",
    "EmbeddingMatch",
    "MAX_SEARCH_RESULTS",
    "delete_embedding",
    "generate_embedding",
    "get_embedder",
    "record_fingerprint",
    "search_embeddings",
    "store_embedding",
    "validate_embedding",
    "vector_literal",
]
