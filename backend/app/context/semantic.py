"""Optional semantic retrieval over ActFlow memory.

Wraps LangChain embeddings so ActFlow can rank persistent memory records by
embedding similarity. This is opt-in and falls back to lexical retrieval when
no embedding provider is configured or when the embedding call fails.

Store selection (ADR-003, amended):

* PostgreSQL/pgvector is the **authoritative durable** store, used whenever the
  caller supplies a database session. Results are either real, or an explicit
  "no semantic candidates" - never a substitute from another store.
* The in-memory store is a **development/test adapter**. It is used only when no
  session is supplied (`adapter="in_memory"`), or when a caller that has no
  database explicitly opts in with `allow_in_memory_fallback=True`.
* A durable-store failure is reported as degraded - logged at error level and
  recorded in `last_durable_state` - and yields no semantic items. It never
  silently degrades into in-memory results, which used to make a missing
  migration, a missing extension or a database outage look like a healthy
  semantic search.

Ranking never replaces the authorized record set: the durable query is restricted
to the identifiers the caller has already authorized.
"""

from __future__ import annotations

import asyncio
import hashlib
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import structlog
from langchain_community.embeddings import OpenAIEmbeddings
from langchain_core.documents import Document
from langchain_core.vectorstores import InMemoryVectorStore

from app.context.types import (
    ContextAssemblyConfig,
    ContextItem,
    ContextItemType,
    ContextSource,
)
from app.core.config import get_settings
from app.memory.embeddings import search_embeddings
from app.memory.service import content_fingerprint

logger = structlog.get_logger(__name__)


class LangChainSemanticRetriever:
    """LangChain-backed semantic retriever over persistent memory records.

    Embeddings are cached by content fingerprint so unchanged content is not
    re-embedded. Embedding failures are swallowed and reported as empty
    results so lexical retrieval remains the fallback.
    """

    def __init__(
        self,
        *,
        embeddings: OpenAIEmbeddings | None = None,
        config: ContextAssemblyConfig | None = None,
        allow_in_memory_fallback: bool = False,
    ) -> None:
        self.config = config or ContextAssemblyConfig()
        # Explicit, development-only opt-in: a caller without a working durable
        # store may still ask for the in-memory adapter. Production paths never
        # reach it by accident because the default is False.
        self._allow_in_memory_fallback = allow_in_memory_fallback
        # ``durable`` | ``in_memory`` | ``unavailable`` - the most recent store used.
        self.last_durable_state: str = "unknown"
        settings = get_settings()
        api_key = settings.llm_openai_api_key
        if embeddings is None:
            if not api_key:
                raise ValueError("Embedding provider credentials are not configured.")
            embeddings = OpenAIEmbeddings(  # type: ignore[call-arg]
                model="text-embedding-3-small",
                openai_api_key=api_key,
                base_url=settings.llm_openai_base_url or None,
                request_timeout=settings.llm_timeout_seconds,
                max_retries=settings.llm_max_retries,
            )
        self._embeddings = embeddings
        self._lock = asyncio.Lock()
        self._embedding_cache: dict[str, list[float]] = {}
        self._cache_max = 2000

    def _record_to_document(self, record: Any) -> Document:
        metadata = {
            "id": str(record.id),
            "version": record.version_number,
            "category": str(record.memory_type),
            "scope": str(record.scope),
            "source_type": str(record.source_type),
            "verification": record.verification_status,
            "fact_key": record.fact_key or "",
        }
        return Document(
            page_content=record.content,
            metadata=metadata,
        )

    def _record_to_item(self, record: Any, score: float, now: datetime) -> ContextItem:
        """Build a context item from the authoritative record, not from the vector store."""
        return ContextItem(
            source=ContextSource.PERSISTENT_MEMORY,
            item_type=ContextItemType.MEMORY,
            id=str(record.id),
            title=str(record.memory_type),
            content=record.content,
            relevance_score=float(score),
            updated_at=now,
            status="active",
            metadata={
                "memory_type": str(record.memory_type),
                "scope": str(record.scope),
                "verification": record.verification_status,
                "fact_key": record.fact_key or None,
                "semantic": True,
                "durable": True,
            },
            content_fingerprint=content_fingerprint(record.content),
        )

    async def _retrieve_durable(
        self,
        session: Any,
        records: list[Any],
        query: str,
        *,
        limit: int,
        min_score: float,
        now: datetime,
    ) -> list[ContextItem] | None:
        """Rank the supplied authorized records with durable pgvector embeddings.

        Returns ``None`` only when the durable path is *unavailable*, which is
        distinct from an empty list ("the store answered and nothing matched").
        The query is restricted to the caller's own authorized record
        identifiers, so a private record belonging to another user can never
        become a candidate.
        """
        vector = await self._embed_query(query)
        if vector is None:
            # No query embedding: nothing can be ranked, and this is not a store
            # failure. An empty result lets the caller fall back to lexical
            # retrieval without pretending the durable store is broken.
            self.last_durable_state = "no_query_embedding"
            return []
        try:
            # A savepoint contains a missing table or extension without
            # invalidating the caller's surrounding transaction.
            async with session.begin_nested():
                matches = await search_embeddings(
                    session,
                    query_vector=vector,
                    limit=limit,
                    record_ids=[record.id for record in records],
                )
        except Exception as exc:
            logger.error(
                "durable_semantic_retrieval_unavailable",
                exception_type=type(exc).__name__,
            )
            self.last_durable_state = "unavailable"
            return None
        authorized = {str(record.id): record for record in records}
        items: list[ContextItem] = []
        for match in matches:
            record = authorized.get(str(match.memory_record_id))
            if record is None or match.score < min_score:
                continue
            items.append(self._record_to_item(record, match.score, now))
        self.last_durable_state = "durable"
        return items

    def _document_to_item(
        self, doc: Document, score: float, now: datetime
    ) -> ContextItem:
        meta = doc.metadata or {}
        return ContextItem(
            source=ContextSource.PERSISTENT_MEMORY,
            item_type=ContextItemType.MEMORY,
            id=meta.get("id") or str(uuid4()),
            title=str(meta.get("category", "memory")),
            content=doc.page_content,
            relevance_score=float(score),
            updated_at=now,
            status="active",
            metadata={
                "memory_type": meta.get("category"),
                "scope": meta.get("scope"),
                "verification": meta.get("verification"),
                "fact_key": meta.get("fact_key") or None,
                "semantic": True,
            },
            content_fingerprint=content_fingerprint(doc.page_content),
        )

    async def _embed_query(self, query: str) -> list[float] | None:
        """Embed a single query, with cache lookup."""
        fp = hashlib.sha256(query.encode("utf-8")).hexdigest()
        cached = self._embedding_cache.get(fp)
        if cached is not None:
            return cached
        try:
            vector = await self._embeddings.aembed_query(query)
        except Exception:
            return None
        if len(self._embedding_cache) >= self._cache_max:
            self._embedding_cache.clear()
        self._embedding_cache[fp] = vector
        return vector

    async def _embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed documents, using cache where available."""
        vectors: list[list[float] | None] = [None] * len(texts)
        missing: list[int] = []
        for i, text in enumerate(texts):
            fp = hashlib.sha256(text.encode("utf-8")).hexdigest()
            cached = self._embedding_cache.get(fp)
            if cached is not None:
                vectors[i] = cached
            else:
                missing.append(i)
        if missing:
            try:
                missing_vectors = await self._embeddings.aembed_documents(
                    [texts[i] for i in missing]
                )
            except Exception:
                missing_vectors = []
            for idx, vec in zip(missing, missing_vectors, strict=False):
                vectors[idx] = vec
                fp = hashlib.sha256(texts[idx].encode("utf-8")).hexdigest()
                if len(self._embedding_cache) >= self._cache_max:
                    self._embedding_cache.clear()
                self._embedding_cache[fp] = vec
        return [v if v is not None else [] for v in vectors]

    async def retrieve_with_records(
        self,
        records: list[Any],
        query: str,
        *,
        limit: int = 10,
        min_score: float = 0.65,
        now: datetime | None = None,
        session: Any | None = None,
    ) -> list[ContextItem]:
        """Retrieve semantically relevant items from authoritative records.

        Args:
            records: Current memory records from PostgreSQL (the source of
                truth). Durable embeddings are bound to these records; when the
                in-memory store is used it is rebuilt from them each call so
                semantic results never diverge from authoritative state.
            query: User query text.
            limit: Maximum items to return.
            min_score: Minimum cosine similarity score (0-1).
            now: Reference time for item timestamps.
            session: Optional database session enabling durable pgvector
                retrieval. When absent or unusable the in-memory store is used.

        Returns ranked ContextItem results. Empty on any embedding failure
        so callers fall back to lexical retrieval.
        """
        if not records or not query or not query.strip():
            return []
        now = now or datetime.now(UTC)
        if session is not None:
            durable = await self._retrieve_durable(
                session,
                records,
                query,
                limit=limit,
                min_score=min_score,
                now=now,
            )
            if durable is not None:
                return durable
            # The durable store failed. Returning in-memory results here would
            # make a missing migration or a database outage indistinguishable
            # from a healthy search, so it only happens on explicit opt-in.
            self.last_durable_state = "unavailable"
            if not self._allow_in_memory_fallback:
                return []
        self.last_durable_state = "in_memory"
        try:
            docs = [self._record_to_document(r) for r in records]
            vectors = await self._embed_documents([d.page_content for d in docs])
            store = InMemoryVectorStore(self._embeddings)
            store.store = {
                str(i): {
                    "id": str(i),
                    "vector": vectors[i],
                    "text": docs[i].page_content,
                    "metadata": docs[i].metadata,
                }
                for i in range(len(docs))
            }
            results = await store.asimilarity_search_with_score(
                query=query, k=limit
            )
        except Exception:
            return []
        items: list[ContextItem] = []
        for doc, score in results:
            if score < min_score:
                continue
            items.append(self._document_to_item(doc, score, now))
        items.sort(key=lambda it: -it.relevance_score)
        return items
