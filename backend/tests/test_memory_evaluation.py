"""Unit tests for memory evaluation scoring functions.

Deterministic scoring; no LLM provider, database, or external service required.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from app.db.models import MemoryRecord
from app.evaluation.scoring import (
    evaluate_memory_quality,
    score_memory_completeness,
    score_memory_conflict_detection,
    score_memory_deduplication,
    score_memory_retrieval_relevance,
    score_memory_scope_isolation,
    score_memory_supersession_chain,
)
from app.memory.types import MemoryScope, MemoryStatus, MemoryType


def _make_record(
    id: UUID | None = None,
    organization_id: UUID | None = None,
    workspace_id: UUID | None = None,
    owner_user_id: UUID | None = None,
    scope: str = MemoryScope.ORGANIZATION,
    memory_type: str = MemoryType.RECENT_OPERATIONS,
    content: str = "test content",
    content_hash: str | None = None,
    summary: str | None = None,
    fact_key: str | None = None,
    source_type: str = "user_input",
    source_reference: str | None = None,
    verification_status: str = "user_confirmed",
    status: str = MemoryStatus.ACTIVE,
    version_number: int = 1,
    valid_from: datetime | None = None,
    valid_until: datetime | None = None,
    supersedes_id: UUID | None = None,
    created_by: UUID | None = None,
) -> MemoryRecord:
    now = datetime.now(UTC)
    return MemoryRecord(
        id=id or uuid4(),
        organization_id=organization_id or uuid4(),
        workspace_id=workspace_id,
        owner_user_id=owner_user_id,
        scope=scope,
        memory_type=memory_type,
        content=content,
        content_hash=content_hash or f"hash-{id or uuid4()}",
        summary=summary,
        fact_key=fact_key,
        source_type=source_type,
        source_reference=source_reference,
        verification_status=verification_status,
        status=status,
        version_number=version_number,
        valid_from=valid_from or now,
        valid_until=valid_until,
        supersedes_id=supersedes_id,
        created_by=created_by or uuid4(),
    )


class TestConflictDetection:
    def test_no_records(self):
        result = score_memory_conflict_detection([])
        assert result["score"] == 1.0

    def test_no_fact_keys(self):
        records = [_make_record(fact_key=None)]
        result = score_memory_conflict_detection(records)
        assert result["score"] == 1.0

    def test_single_record_no_conflict(self):
        records = [_make_record(fact_key="budget-2026")]
        result = score_memory_conflict_detection(records)
        assert result["score"] == 1.0
        assert result["conflicting_keys"] == []

    def test_conflicting_facts_detected(self):
        records = [
            _make_record(
                id=uuid4(), fact_key="budget-2026", content="Budget is $50K",
                memory_type=MemoryType.RECENT_OPERATIONS,
            ),
            _make_record(
                id=uuid4(), fact_key="budget-2026", content="Budget is $100K",
                memory_type=MemoryType.RECENT_OPERATIONS,
            ),
        ]
        result = score_memory_conflict_detection(records)
        assert result["score"] < 1.0
        # Conflicting keys are stored as "memory_type:fact_key"
        assert any("budget-2026" in key for key in result["conflicting_keys"])

    def test_identical_facts_no_conflict(self):
        records = [
            _make_record(
                id=uuid4(), fact_key="budget-2026", content="Budget is $50K",
                memory_type=MemoryType.RECENT_OPERATIONS,
            ),
            _make_record(
                id=uuid4(), fact_key="budget-2026", content="Budget is $50K",
                memory_type=MemoryType.RECENT_OPERATIONS,
            ),
        ]
        result = score_memory_conflict_detection(records)
        assert result["score"] == 1.0


class TestDeduplication:
    def test_no_records(self):
        result = score_memory_deduplication([])
        assert result["score"] == 1.0
        assert result["duplicate_count"] == 0

    def test_all_unique(self):
        records = [
            _make_record(id=uuid4(), content="content A", content_hash="hash-A"),
            _make_record(id=uuid4(), content="content B", content_hash="hash-B"),
        ]
        result = score_memory_deduplication(records)
        assert result["score"] == 1.0
        assert result["duplicate_count"] == 0

    def test_duplicates_detected(self):
        records = [
            _make_record(id=uuid4(), content="same", content_hash="hash-X"),
            _make_record(id=uuid4(), content="same", content_hash="hash-X"),
            _make_record(id=uuid4(), content="unique", content_hash="hash-Y"),
        ]
        result = score_memory_deduplication(records)
        assert result["score"] < 1.0
        assert result["duplicate_count"] == 1


class TestScopeIsolation:
    def test_no_records(self):
        result = score_memory_scope_isolation([])
        assert result["score"] == 1.0

    def test_all_private_have_owners(self):
        records = [
            _make_record(
                id=uuid4(), scope=MemoryScope.PRIVATE, owner_user_id=uuid4(),
                workspace_id=None,
            ),
            _make_record(
                id=uuid4(), scope=MemoryScope.ADMIN_PRIVATE, owner_user_id=uuid4(),
                workspace_id=None,
            ),
        ]
        result = score_memory_scope_isolation(records)
        assert result["score"] == 1.0
        assert result["violation_count"] == 0

    def test_private_without_owner(self):
        records = [
            _make_record(
                id=uuid4(), scope=MemoryScope.PRIVATE, owner_user_id=None,
                workspace_id=None,
            ),
        ]
        result = score_memory_scope_isolation(records)
        assert result["score"] < 1.0
        assert result["violation_count"] == 1

    def test_org_isolation(self):
        org_a = uuid4()
        org_b = uuid4()
        records = [
            _make_record(id=uuid4(), organization_id=org_a, scope=MemoryScope.ORGANIZATION),
            _make_record(id=uuid4(), organization_id=org_b, scope=MemoryScope.ORGANIZATION),
        ]
        result = score_memory_scope_isolation(records, organization_id=str(org_a))
        assert result["score"] < 1.0
        assert result["violation_count"] == 1


class TestRetrievalRelevance:
    def test_no_records(self):
        result = score_memory_retrieval_relevance([], ["budget"])
        assert result["score"] == 1.0
        assert result["retrieved_count"] == 0

    def test_relevant_records(self):
        records = [
            _make_record(
                id=uuid4(), content="Please review the Q3 budget by Friday.",
                fact_key="budget-review",
            ),
        ]
        result = score_memory_retrieval_relevance(records, ["budget", "review"])
        assert result["score"] > 0.5
        assert result["precision"] > 0

    def test_irrelevant_records(self):
        records = [
            _make_record(
                id=uuid4(), content="The weather is nice today.",
                fact_key="weather",
            ),
        ]
        result = score_memory_retrieval_relevance(records, ["budget", "review"])
        assert result["score"] == 0.0
        assert result["precision"] == 0.0

    def test_with_expected_ids(self):
        relevant_id = uuid4()
        irrelevant_id = uuid4()
        records = [
            _make_record(id=relevant_id, content="Budget review needed.",
                         fact_key="budget"),
            _make_record(id=irrelevant_id, content="Weather update.",
                         fact_key="weather"),
        ]
        # Only pass relevant records as retrieved
        result = score_memory_retrieval_relevance(
            [records[0]], ["budget"], expected_relevant_ids={relevant_id}
        )
        assert result["precision"] == 1.0
        assert result["recall"] == 1.0
        assert result["score"] == 1.0


class TestSupersessionChain:
    def test_no_records(self):
        result = score_memory_supersession_chain([])
        assert result["score"] == 1.0

    def test_no_supersession(self):
        records = [
            _make_record(id=uuid4(), status=MemoryStatus.ACTIVE, supersedes_id=None),
        ]
        result = score_memory_supersession_chain(records)
        assert result["score"] == 1.0
        assert result["chain_violations"] == 0

    def test_valid_supersession(self):
        parent = _make_record(
            id=uuid4(), status=MemoryStatus.SUPERSEDED, version_number=1,
        )
        child = _make_record(
            id=uuid4(), status=MemoryStatus.ACTIVE, version_number=2,
            supersedes_id=parent.id,
        )
        result = score_memory_supersession_chain([parent, child])
        assert result["score"] == 1.0
        assert result["chain_violations"] == 0

    def test_parent_not_superseded(self):
        parent = _make_record(
            id=uuid4(), status=MemoryStatus.ACTIVE, version_number=1,
        )
        child = _make_record(
            id=uuid4(), status=MemoryStatus.ACTIVE, version_number=2,
            supersedes_id=parent.id,
        )
        result = score_memory_supersession_chain([parent, child])
        assert result["score"] < 1.0
        assert result["chain_violations"] == 1

    def test_child_version_not_higher(self):
        parent = _make_record(
            id=uuid4(), status=MemoryStatus.SUPERSEDED, version_number=3,
        )
        child = _make_record(
            id=uuid4(), status=MemoryStatus.ACTIVE, version_number=2,
            supersedes_id=parent.id,
        )
        result = score_memory_supersession_chain([parent, child])
        assert result["score"] < 1.0
        assert result["chain_violations"] == 1

    def test_missing_parent(self):
        child = _make_record(
            id=uuid4(), status=MemoryStatus.ACTIVE, version_number=2,
            supersedes_id=uuid4(),  # non-existent parent
        )
        result = score_memory_supersession_chain([child])
        assert result["score"] < 1.0
        assert result["chain_violations"] == 1


class TestCompleteness:
    def test_no_records(self):
        result = score_memory_completeness([])
        assert result["score"] == 1.0

    def test_all_complete(self):
        records = [
            _make_record(
                id=uuid4(), content="test", scope=MemoryScope.ORGANIZATION,
                memory_type=MemoryType.RECENT_OPERATIONS, created_by=uuid4(),
            ),
        ]
        result = score_memory_completeness(records)
        assert result["score"] == 1.0

    def test_missing_fields(self):
        # MemoryRecord always has content, scope, memory_type, created_by set in our helper
        # Test with custom required fields that are missing
        record = _make_record(
            id=uuid4(), content="", summary="", valid_until=None,
        )
        result = score_memory_completeness(
            [record], required_fields=("content", "summary", "valid_until")
        )
        assert result["score"] < 1.0
        assert result["incomplete_count"] == 1


class TestEvaluateMemoryQuality:
    def test_no_records(self):
        result = evaluate_memory_quality([])
        assert result["overall_score"] == 1.0
        assert "scores" in result
        assert "details" in result

    def test_all_good(self):
        records = [
            _make_record(
                id=uuid4(), content="Budget review needed by Friday.",
                fact_key="budget-review", scope=MemoryScope.ORGANIZATION,
                memory_type=MemoryType.RECENT_OPERATIONS,
            ),
        ]
        result = evaluate_memory_quality(
            records, query_terms=["budget", "review"],
            expected_relevant_ids={str(records[0].id)},
        )
        assert result["overall_score"] > 0.5
        assert 0.0 <= result["overall_score"] <= 1.0


class TestMemoryRecordCreation:
    def test_record_has_required_fields(self):
        record = _make_record()
        assert record.id is not None
        assert record.organization_id is not None
        assert record.content == "test content"
        assert record.scope == MemoryScope.ORGANIZATION
        assert record.memory_type == MemoryType.RECENT_OPERATIONS
        assert record.status == MemoryStatus.ACTIVE
