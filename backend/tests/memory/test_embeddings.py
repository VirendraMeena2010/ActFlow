"""Tests for durable pgvector memory embeddings (NX-05-01).

Offline coverage pins dimension validation, fingerprints, version/staleness
guards, SQL authorization scoping, and provider-failure behaviour. The durable
storage/search/isolation/persistence cases are database-gated and skip locally
without a controlled PostgreSQL and the pgvector extension.
"""

from __future__ import annotations

import asyncio
import math
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.memory import embeddings as module
from app.memory.embeddings import (
    EMBEDDING_DIMENSIONS,
    EmbeddingError,
    delete_embedding,
    generate_embedding,
    record_fingerprint,
    search_embeddings,
    store_embedding,
    validate_embedding,
    vector_literal,
)


def _vector(value: float = 0.01) -> list[float]:
    return [value] * EMBEDDING_DIMENSIONS


def _record(**overrides):
    values = {
        "id": uuid4(),
        "content": "Founder prefers written updates.",
        "content_hash": "a" * 64,
        "version_number": 2,
        "memory_type": "founder_profile",
        "scope": "organization",
        "source_type": "user_input",
        "verification_status": "user_confirmed",
        "fact_key": None,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


class _Result:
    def __init__(self, *, row=None, rows=None, rowcount=0) -> None:
        self._row = row
        self._rows = rows or []
        self.rowcount = rowcount

    def scalar_one_or_none(self):
        return self._row

    def all(self):
        return self._rows


class _Savepoint:
    """Async savepoint double that records how it was closed."""

    def __init__(self, session: _Session) -> None:
        self.session = session

    async def __aenter__(self):
        self.session.savepoints += 1
        return self

    async def __aexit__(self, exc_type, *_rest):
        if exc_type is not None:
            self.session.savepoint_rollbacks += 1
        return False


class _Session:
    def __init__(self, result: _Result | None = None) -> None:
        self.result = result or _Result()
        self.executed: list[tuple[str, dict | None]] = []
        self.commits = 0
        self.rollbacks = 0
        self.savepoints = 0
        self.savepoint_rollbacks = 0

    def begin_nested(self):
        return _Savepoint(self)

    async def execute(self, statement, parameters=None):
        self.executed.append((str(statement), parameters))
        return self.result

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1


class TestVectorValidation:
    def test_accepts_a_correctly_dimensioned_vector(self):
        assert len(validate_embedding(_vector())) == EMBEDDING_DIMENSIONS

    @pytest.mark.parametrize("size", [0, 1, EMBEDDING_DIMENSIONS - 1, EMBEDDING_DIMENSIONS + 1])
    def test_rejects_wrong_dimensions(self, size):
        with pytest.raises(EmbeddingError):
            validate_embedding([0.0] * size)

    def test_rejects_non_numeric_components(self):
        vector = _vector()
        vector[3] = "0.5"  # type: ignore[call-overload]
        with pytest.raises(EmbeddingError):
            validate_embedding(vector)

    def test_rejects_booleans(self):
        vector = _vector()
        vector[0] = True  # type: ignore[call-overload]
        with pytest.raises(EmbeddingError):
            validate_embedding(vector)

    @pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
    def test_rejects_non_finite_components(self, value):
        vector = _vector()
        vector[0] = value
        with pytest.raises(EmbeddingError):
            validate_embedding(vector)

    def test_rejects_non_sequences(self):
        with pytest.raises(EmbeddingError):
            validate_embedding("not-a-vector")


class TestVectorLiteral:
    def test_renders_pgvector_text_form(self):
        vector = _vector(0.25)
        vector[0], vector[1], vector[2] = 0.5, -1.0, 2
        literal = vector_literal(vector)
        assert literal.startswith("[") and literal.endswith("]")
        assert literal.startswith("[0.5,-1.0,2.0,0.25,")
        assert literal.count(",") == EMBEDDING_DIMENSIONS - 1

    def test_refuses_to_render_an_invalid_vector(self):
        with pytest.raises(EmbeddingError):
            vector_literal([0.1, 0.2])


class TestFingerprints:
    def test_uses_the_stored_content_fingerprint(self):
        record = _record(content_hash="b" * 64)
        assert record_fingerprint(record) == "b" * 64

    @pytest.mark.parametrize("value", [None, "", 42])
    def test_requires_a_fingerprint(self, value):
        with pytest.raises(EmbeddingError):
            record_fingerprint(_record(content_hash=value))


class TestStoreEmbedding:
    def test_upserts_the_current_version_and_fingerprint(self):
        record = _record(version_number=7)
        session = _Session(_Result(row=record.id))

        stored = asyncio.run(store_embedding(session, record, _vector()))

        assert stored is True
        sql, parameters = session.executed[0]
        assert "INSERT INTO memory_record_embeddings" in sql
        assert "ON CONFLICT (memory_record_id) DO UPDATE" in sql
        assert "memory_record_embeddings.version_number <= EXCLUDED.version_number" in sql
        assert parameters["version_number"] == 7
        assert parameters["content_fingerprint"] == record.content_hash
        assert parameters["memory_record_id"] == str(record.id)
        assert parameters["embedding"].startswith("[")

    def test_a_stale_write_is_reported_as_not_applied(self):
        record = _record(version_number=3)
        session = _Session(_Result(row=None))
        assert asyncio.run(store_embedding(session, record, _vector())) is False

    def test_rejects_a_record_without_a_positive_version(self):
        session = _Session()
        with pytest.raises(EmbeddingError):
            asyncio.run(store_embedding(session, _record(version_number=0), _vector()))
        assert session.executed == []

    def test_rejects_an_invalid_vector_before_touching_the_database(self):
        session = _Session()
        with pytest.raises(EmbeddingError):
            asyncio.run(store_embedding(session, _record(), [0.1]))
        assert session.executed == []


class TestDeleteEmbedding:
    def test_deletes_by_record_id(self):
        record_id = uuid4()
        session = _Session(_Result(rowcount=1))

        assert asyncio.run(delete_embedding(session, record_id)) is True
        sql, parameters = session.executed[0]
        assert sql.strip().startswith("DELETE FROM memory_record_embeddings")
        assert parameters == {"memory_record_id": str(record_id)}

    def test_is_idempotent_when_nothing_matches(self):
        session = _Session(_Result(rowcount=0))
        assert asyncio.run(delete_embedding(session, uuid4())) is False


class TestSearchEmbeddings:
    def test_requires_an_authorization_scope(self):
        session = _Session()
        with pytest.raises(EmbeddingError):
            asyncio.run(search_embeddings(session, query_vector=_vector()))
        assert session.executed == []

    @pytest.mark.parametrize("limit", [0, -1, module.MAX_SEARCH_RESULTS + 1])
    def test_rejects_out_of_range_limits(self, limit):
        with pytest.raises(EmbeddingError):
            asyncio.run(
                search_embeddings(
                    _Session(), query_vector=_vector(), limit=limit, organization_id=uuid4()
                )
            )

    def test_empty_authorized_scope_returns_no_candidates_without_a_query(self):
        session = _Session()
        matches = asyncio.run(
            search_embeddings(session, query_vector=_vector(), record_ids=[])
        )
        assert matches == []
        assert session.executed == []

    def test_scope_filters_are_applied_in_sql(self):
        organization_id = uuid4()
        workspace_id = uuid4()
        session = _Session(_Result(rows=[]))

        asyncio.run(
            search_embeddings(
                session,
                query_vector=_vector(),
                limit=5,
                organization_id=organization_id,
                workspace_id=workspace_id,
            )
        )

        sql, parameters = session.executed[0]
        assert "JOIN memory_records r ON r.id = e.memory_record_id" in sql
        assert "e.version_number = r.version_number" in sql
        assert "e.content_fingerprint = r.content_hash" in sql
        assert "r.deleted_at IS NULL" in sql
        assert "r.status = 'active'" in sql
        assert "r.organization_id = :organization_id" in sql
        assert "r.workspace_id = :workspace_id" in sql
        assert "ORDER BY e.embedding <=> CAST(:embedding AS vector)" in sql
        assert parameters["organization_id"] == str(organization_id)
        assert parameters["workspace_id"] == str(workspace_id)
        assert parameters["limit"] == 5

    def test_authorized_record_ids_are_applied_in_sql(self):
        record_ids = [uuid4(), uuid4()]
        session = _Session(_Result(rows=[]))

        asyncio.run(
            search_embeddings(session, query_vector=_vector(), record_ids=record_ids)
        )

        sql, parameters = session.executed[0]
        assert "r.id::text IN " in sql
        assert parameters["record_ids"] == [str(value) for value in record_ids]

    def test_workspace_scope_is_optional(self):
        session = _Session(_Result(rows=[]))
        asyncio.run(
            search_embeddings(session, query_vector=_vector(), organization_id=uuid4())
        )
        sql, parameters = session.executed[0]
        assert "r.workspace_id" not in sql
        assert "workspace_id" not in parameters

    def test_matches_are_mapped_and_scores_clamped(self):
        record_id = uuid4()
        session = _Session(
            _Result(
                rows=[
                    (record_id, 4, 0.82),
                    (uuid4(), 1, 1.5),
                    (uuid4(), 1, -0.2),
                    (uuid4(), 1, float("nan")),
                ]
            )
        )

        matches = asyncio.run(
            search_embeddings(
                session, query_vector=_vector(), record_ids=[record_id], organization_id=None
            )
        )

        assert len(matches) == 3
        assert matches[0].memory_record_id == record_id
        assert matches[0].version_number == 4
        assert matches[0].score == pytest.approx(0.82)
        assert matches[1].score == 1.0
        assert matches[2].score == 0.0

    def test_too_many_authorized_identifiers_is_rejected(self):
        with pytest.raises(EmbeddingError):
            asyncio.run(
                search_embeddings(
                    _Session(),
                    query_vector=_vector(),
                    record_ids=[uuid4() for _ in range(module.MAX_SCOPED_RECORD_IDS + 1)],
                )
            )


class TestGenerateEmbedding:
    def test_returns_none_without_a_configured_provider(self, monkeypatch):
        async def _no_embedder():
            return None

        monkeypatch.setattr(module, "get_embedder", _no_embedder)
        assert asyncio.run(generate_embedding("Content")) is None

    def test_returns_none_for_empty_content(self, monkeypatch):
        async def _embedder():
            raise AssertionError("empty content must not reach the provider")

        monkeypatch.setattr(module, "get_embedder", _embedder)
        assert asyncio.run(generate_embedding("   ")) is None

    def test_provider_failure_is_swallowed(self, monkeypatch):
        class _Failing:
            async def aembed_query(self, _text):
                raise TimeoutError("provider timeout")

        async def _embedder():
            return _Failing()

        monkeypatch.setattr(module, "get_embedder", _embedder)
        assert asyncio.run(generate_embedding("Content")) is None

    def test_an_invalid_returned_vector_is_swallowed(self, monkeypatch):
        class _Short:
            async def aembed_query(self, _text):
                return [0.1, 0.2]

        async def _embedder():
            return _Short()

        monkeypatch.setattr(module, "get_embedder", _embedder)
        assert asyncio.run(generate_embedding("Content")) is None

    def test_a_configured_provider_returns_a_vector(self, monkeypatch):
        class _Working:
            async def aembed_query(self, _text):
                return _vector()

        async def _embedder():
            return _Working()

        monkeypatch.setattr(module, "get_embedder", _embedder)
        vector = asyncio.run(generate_embedding("Content"))
        assert vector is not None and len(vector) == EMBEDDING_DIMENSIONS


class TestDurableRetrieval:
    def _retriever(self, monkeypatch, *, vector=None, matches=None, error=None):
        from app.context import semantic as semantic_module

        async def _query_vector(_query):
            return vector

        async def _search(*_args, **_kwargs):
            if error is not None:
                raise error
            return matches or []

        monkeypatch.setattr(
            semantic_module.LangChainSemanticRetriever,
            "_embed_query",
            lambda self, query: _query_vector(query),
        )
        monkeypatch.setattr(semantic_module, "search_embeddings", _search)
        retriever = object.__new__(semantic_module.LangChainSemanticRetriever)
        retriever.config = SimpleNamespace()
        return retriever

    class _NestedSession:
        def __init__(self) -> None:
            self.entered = 0

        def begin_nested(self):
            self.entered += 1
            return self

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    def test_missing_query_embedding_is_not_a_store_failure(self, monkeypatch):
        retriever = self._retriever(monkeypatch, vector=None)
        result = asyncio.run(
            retriever._retrieve_durable(
                self._NestedSession(),
                [_record()],
                "query",
                limit=5,
                min_score=0.0,
                now=datetime.now(UTC),
            )
        )
        # An empty result (not None): the store was never consulted, so nothing
        # was proven broken.
        assert result == []
        assert retriever.last_durable_state == "no_query_embedding"

    def test_search_failure_falls_back_without_killing_the_transaction(self, monkeypatch):
        retriever = self._retriever(monkeypatch, vector=_vector(), error=RuntimeError("no table"))
        session = self._NestedSession()
        result = asyncio.run(
            retriever._retrieve_durable(
                session,
                [_record()],
                "query",
                limit=5,
                min_score=0.0,
                now=datetime.now(UTC),
            )
        )
        assert result is None
        assert session.entered == 1
        assert retriever.last_durable_state == "unavailable"

    def test_no_matches_is_an_empty_durable_result(self, monkeypatch):
        retriever = self._retriever(monkeypatch, vector=_vector(), matches=[])
        result = asyncio.run(
            retriever._retrieve_durable(
                self._NestedSession(),
                [_record()],
                "query",
                limit=5,
                min_score=0.0,
                now=datetime.now(UTC),
            )
        )
        # The store answered; the answer was "nothing". That is not a fallback.
        assert result == []
        assert retriever.last_durable_state == "durable"

    def test_matches_are_limited_to_authorized_records(self, monkeypatch):
        from app.memory.embeddings import EmbeddingMatch

        authorized = _record()
        foreign = _record()
        retriever = self._retriever(
            monkeypatch,
            vector=_vector(),
            matches=[
                EmbeddingMatch(authorized.id, authorized.version_number, 0.9),
                EmbeddingMatch(foreign.id, foreign.version_number, 0.99),
            ],
        )
        items = asyncio.run(
            retriever._retrieve_durable(
                self._NestedSession(),
                [authorized],
                "query",
                limit=5,
                min_score=0.0,
                now=datetime.now(UTC),
            )
        )
        assert items is not None
        assert [item.id for item in items] == [str(authorized.id)]
        assert items[0].content == authorized.content

    def test_items_below_the_score_threshold_are_excluded(self, monkeypatch):
        from app.memory.embeddings import EmbeddingMatch

        authorized = _record()
        retriever = self._retriever(
            monkeypatch,
            vector=_vector(),
            matches=[EmbeddingMatch(authorized.id, authorized.version_number, 0.4)],
        )
        items = asyncio.run(
            retriever._retrieve_durable(
                self._NestedSession(),
                [authorized],
                "query",
                limit=5,
                min_score=0.65,
                now=datetime.now(UTC),
            )
        )
        assert items == []


class TestEmbeddingWritePath:
    def test_a_failed_embedding_does_not_fail_the_memory_write(self, monkeypatch):
        from app.memory.service import MemoryService

        session = _Session()
        service = MemoryService(session, uuid4())
        record = _record()

        async def _boom(_content):
            raise RuntimeError("provider exploded")

        monkeypatch.setattr("app.memory.service.generate_embedding", _boom)
        asyncio.run(service._refresh_embedding(record))
        assert session.commits == 0
        # A post-commit failure must never roll back the caller's session.
        assert session.rollbacks == 0

    def test_no_provider_means_no_embedding_write(self, monkeypatch):
        from app.memory.service import MemoryService

        session = _Session()
        service = MemoryService(session, uuid4())

        async def _none(_content):
            return None

        monkeypatch.setattr("app.memory.service.generate_embedding", _none)
        asyncio.run(service._refresh_embedding(_record()))
        assert session.executed == []
        assert session.commits == 0

    def test_a_generated_embedding_is_stored(self, monkeypatch):
        from app.memory.service import MemoryService

        session = _Session(_Result(row=uuid4()))
        service = MemoryService(session, uuid4())

        async def _vector_for(_content):
            return _vector()

        monkeypatch.setattr("app.memory.service.generate_embedding", _vector_for)
        asyncio.run(service._refresh_embedding(_record()))
        assert len(session.executed) == 1
        assert session.commits == 1
        # The write is isolated in a savepoint that was released, not rolled back.
        assert session.savepoints == 1
        assert session.savepoint_rollbacks == 0

    def test_a_failed_embedding_write_rolls_back_only_its_savepoint(self, monkeypatch):
        from app.memory.service import MemoryService

        session = _Session()
        service = MemoryService(session, uuid4())

        async def _vector_for(_content):
            return _vector()

        async def _store_fails(*_args, **_kwargs):
            raise RuntimeError("no vector extension")

        monkeypatch.setattr("app.memory.service.generate_embedding", _vector_for)
        monkeypatch.setattr("app.memory.service.store_embedding", _store_fails)

        asyncio.run(service._refresh_embedding(_record()))

        assert session.savepoints == 1
        assert session.savepoint_rollbacks == 1
        assert session.rollbacks == 0
        assert session.commits == 0


class TestStoreSelection:
    """M-4: pgvector is authoritative; in-memory is an explicit adapter."""

    def _retriever(self, monkeypatch, *, durable, allow_in_memory=False):
        from app.context import semantic as semantic_module

        retriever = object.__new__(semantic_module.LangChainSemanticRetriever)
        retriever.config = SimpleNamespace()
        retriever._allow_in_memory_fallback = allow_in_memory
        retriever.last_durable_state = "unknown"

        async def _retrieve_durable(*_args, **_kwargs):
            return durable

        monkeypatch.setattr(retriever, "_retrieve_durable", _retrieve_durable)
        return retriever

    def test_a_durable_failure_yields_no_semantic_items_by_default(self, monkeypatch):
        retriever = self._retriever(monkeypatch, durable=None)

        result = asyncio.run(
            retriever.retrieve_with_records([_record()], "query", session=object())
        )

        assert result == []
        # The in-memory adapter must not paper over a database/store failure.
        assert retriever.last_durable_state == "unavailable"

    def test_an_explicit_development_opt_in_uses_the_adapter(self, monkeypatch):
        retriever = self._retriever(monkeypatch, durable=None, allow_in_memory=True)

        def _adapter_used(_records):
            raise RuntimeError("in-memory adapter selected")

        monkeypatch.setattr(retriever, "_record_to_document", _adapter_used)

        result = asyncio.run(
            retriever.retrieve_with_records([_record()], "query", session=object())
        )

        assert result == []
        assert retriever.last_durable_state == "in_memory"

    def test_no_session_selects_the_adapter(self, monkeypatch):
        retriever = self._retriever(monkeypatch, durable=None)

        def _adapter_used(_records):
            raise RuntimeError("in-memory adapter selected")

        monkeypatch.setattr(retriever, "_record_to_document", _adapter_used)

        asyncio.run(retriever.retrieve_with_records([_record()], "query"))

        assert retriever.last_durable_state == "in_memory"

    def test_an_empty_durable_result_is_not_a_fallback(self, monkeypatch):
        retriever = self._retriever(monkeypatch, durable=[])
        retriever.last_durable_state = "durable"

        def _adapter_used(_records):
            raise RuntimeError("in-memory adapter must not be used")

        monkeypatch.setattr(retriever, "_record_to_document", _adapter_used)

        result = asyncio.run(
            retriever.retrieve_with_records([_record()], "query", session=object())
        )

        assert result == []
        assert retriever.last_durable_state == "durable"


class TestEmbeddingsDatabaseGated:
    """Controlled PostgreSQL + pgvector coverage. Skipped otherwise."""

    @staticmethod
    def _pgvector_available(engine) -> bool:
        from sqlalchemy import text

        async def _check():
            from sqlalchemy.ext.asyncio import async_sessionmaker

            factory = async_sessionmaker(engine, expire_on_commit=False)
            async with factory() as session:
                return await session.scalar(
                    text("SELECT count(*) FROM pg_extension WHERE extname = 'vector'")
                )

        return bool(asyncio.run(_check()))

    def test_storage_search_isolation_and_persistence(self, database_engine):
        from sqlalchemy import text
        from sqlalchemy.ext.asyncio import async_sessionmaker

        from app.db.models import MemoryRecord, Organization, User

        if not self._pgvector_available(database_engine):
            pytest.skip("pgvector is not installed on the controlled test database.")

        async def seed():
            factory = async_sessionmaker(database_engine, expire_on_commit=False)
            async with factory() as session:
                org = Organization(name="Embed Org", slug=f"embed-{uuid4().hex}")
                other = Organization(name="Other Embed", slug=f"other-{uuid4().hex}")
                session.add_all([org, other])
                await session.flush()
                actor = User(
                    email=f"embed-{uuid4().hex}@example.com",
                    password_hash="hash",
                    display_name="Actor",
                    status="active",
                )
                session.add(actor)
                await session.flush()
                from hashlib import sha256

                records = []
                for org_id, content in (
                    (org.id, "Quarterly revenue grew."),
                    (org.id, "Hiring plan approved."),
                    (other.id, "Other tenant secret."),
                ):
                    record = MemoryRecord(
                        organization_id=org_id,
                        created_by=actor.id,
                        scope="organization",
                        memory_type="business_knowledge",
                        content=content,
                        content_hash=sha256(content.encode()).hexdigest(),
                        source_type="user_input",
                        verification_status="user_confirmed",
                        status="active",
                        version_number=1,
                    )
                    session.add(record)
                    records.append(record)
                await session.flush()
                await session.commit()
                return org.id, records

        org_id, records = asyncio.run(seed())
        mine, second, foreign = records

        async def store():
            factory = async_sessionmaker(database_engine, expire_on_commit=False)
            async with factory() as session:
                await store_embedding(session, mine, _vector(0.5))
                await store_embedding(session, second, _vector(-0.5))
                await store_embedding(session, foreign, _vector(0.5))
                await session.commit()

        asyncio.run(store())

        async def search():
            factory = async_sessionmaker(database_engine, expire_on_commit=False)
            async with factory() as session:
                return await search_embeddings(
                    session,
                    query_vector=_vector(0.5),
                    limit=10,
                    organization_id=org_id,
                )

        matches = asyncio.run(search())
        ids = {match.memory_record_id for match in matches}
        assert mine.id in ids
        assert foreign.id not in ids

        async def explicit_scope():
            factory = async_sessionmaker(database_engine, expire_on_commit=False)
            async with factory() as session:
                return await search_embeddings(
                    session,
                    query_vector=_vector(0.5),
                    limit=10,
                    record_ids=[second.id],
                )

        scoped = asyncio.run(explicit_scope())
        assert [match.memory_record_id for match in scoped] == [second.id]

        async def bump_version():
            factory = async_sessionmaker(database_engine, expire_on_commit=False)
            async with factory() as session:
                record = await session.get(MemoryRecord, mine.id)
                record.version_number = 2
                await session.commit()

        asyncio.run(bump_version())
        # The stored embedding now lags the authoritative version, so it must not
        # be offered as a candidate until it is refreshed.
        assert mine.id not in {match.memory_record_id for match in asyncio.run(search())}

        async def dedupe():
            factory = async_sessionmaker(database_engine, expire_on_commit=False)
            async with factory() as session:
                record = await session.get(MemoryRecord, mine.id)
                await store_embedding(session, record, _vector(0.5))
                await store_embedding(session, record, _vector(0.6))
                await session.commit()
                return await session.scalar(
                    text(
                        "SELECT count(*) FROM memory_record_embeddings "
                        "WHERE memory_record_id = :id"
                    ),
                    {"id": str(mine.id)},
                )

        assert asyncio.run(dedupe()) == 1

        async def remove():
            factory = async_sessionmaker(database_engine, expire_on_commit=False)
            async with factory() as session:
                await delete_embedding(session, mine.id)
                await session.commit()
                return await session.scalar(
                    text(
                        "SELECT count(*) FROM memory_record_embeddings "
                        "WHERE memory_record_id = :id"
                    ),
                    {"id": str(mine.id)},
                )

        assert asyncio.run(remove()) == 0
