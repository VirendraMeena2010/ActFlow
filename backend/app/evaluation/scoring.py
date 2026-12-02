"""Memory evaluation scoring functions.

Deterministic scoring functions for evaluating memory quality without
requiring LLM providers or external services. All scores are in the range
[0.0, 1.0] where 1.0 indicates perfect quality.

These scoring functions operate on in-memory representations of memory
records and can be unit-tested offline. They complement the RagasEvaluator
wrapper (app/evaluation/ragas.py) which requires provider credentials.
"""

from __future__ import annotations

from typing import Any

from app.db.models import MemoryRecord
from app.memory.types import MemoryScope, MemoryStatus


def score_memory_conflict_detection(
    records: list[MemoryRecord],
) -> dict[str, Any]:
    """Score whether conflicting memories are detected and flagged.

    Groups records by (memory_type, fact_key) and checks whether records
    with the same fact key but different content have uncertainty markers
    or differing content hashes, indicating conflict detection is working.

    Returns:
        Dict with score (0-1), details, and list of conflicting fact keys.
    """
    if not records:
        return {"score": 1.0, "details": "No records to evaluate.", "conflicting_keys": []}

    # Group by (memory_type, fact_key)
    groups: dict[tuple[str, str | None], list[MemoryRecord]] = {}
    for record in records:
        if record.fact_key is None:
            continue
        key = (record.memory_type, record.fact_key)
        groups.setdefault(key, []).append(record)

    if not groups:
        return {
            "score": 1.0,
            "details": "No fact-keyed records to evaluate for conflicts.",
            "conflicting_keys": [],
        }

    conflicting_keys: list[str] = []
    total_groups = len(groups)
    detected_conflicts = 0

    for (memory_type, fact_key), group in groups.items():
        contents = {record.content for record in group}
        if len(contents) > 1:
            conflicting_keys.append(f"{memory_type}:{fact_key}")
            # Check if any record has uncertainty marking
            for record in group:
                if record.summary and (
                    "conflict" in record.summary.lower() or "uncertain" in record.summary.lower()
                ):
                    detected_conflicts += 1
                    break

    detection_rate = detected_conflicts / max(len(conflicting_keys), 1) if conflicting_keys else 1.0
    coverage_rate = 1.0 - (len(conflicting_keys) / total_groups) if total_groups > 0 else 1.0

    score = (detection_rate * 0.7) + (coverage_rate * 0.3)
    return {
        "score": round(score, 4),
        "details": (
            f"Evaluated {total_groups} fact-key groups; "
            f"{len(conflicting_keys)} conflicting groups detected; "
            f"{detected_conflicts} have uncertainty markers."
        ),
        "conflicting_keys": conflicting_keys,
    }


def score_memory_deduplication(
    records: list[MemoryRecord],
) -> dict[str, Any]:
    """Score whether duplicate memory content is detected.

    Checks for records with identical content hashes but different IDs,
    indicating potential duplicates that should be deduplicated or
    superseded.

    Returns:
        Dict with score (0-1), duplicate count, and details.
    """
    if not records:
        return {"score": 1.0, "details": "No records to evaluate.", "duplicate_count": 0}

    content_hash_groups: dict[str, list[MemoryRecord]] = {}
    for record in records:
        content_hash_groups.setdefault(record.content_hash, []).append(record)

    duplicate_groups = [(h, recs) for h, recs in content_hash_groups.items() if len(recs) > 1]
    duplicate_count = sum(len(recs) - 1 for _, recs in duplicate_groups)

    total_records = len(records)
    unique_records = len(content_hash_groups)
    dedup_rate = unique_records / total_records if total_records > 0 else 1.0

    score = dedup_rate
    return {
        "score": round(score, 4),
        "details": (
            f"{total_records} records, {unique_records} unique content hashes, "
            f"{duplicate_count} potential duplicates."
        ),
        "duplicate_count": duplicate_count,
    }


def score_memory_scope_isolation(
    records: list[MemoryRecord],
    organization_id: str | None = None,
) -> dict[str, Any]:
    """Score whether memory scope boundaries are respected.

    Checks that:
    - Records belong to the expected organization (if organization_id given)
    - Private/Admin-private records have owner_user_id set
    - Workspace/organization records have workspace_id or organization_id set correctly
    - No cross-tenant leakage (records from different orgs mixed together)

    Returns:
        Dict with score (0-1), violation count, and details.
    """
    if not records:
        return {"score": 1.0, "details": "No records to evaluate.", "violation_count": 0}

    violations: list[str] = []

    for record in records:
        # Private/Admin-private records must have an owner
        if record.scope in {MemoryScope.PRIVATE, MemoryScope.ADMIN_PRIVATE}:
            if record.owner_user_id is None:
                violations.append(f"Record {record.id}: {record.scope} scope missing owner_user_id")
            if record.workspace_id is not None:
                violations.append(
                    f"Record {record.id}: {record.scope} scope has unexpected workspace_id"
                )

        # Workspace records must have workspace_id
        if record.scope == MemoryScope.WORKSPACE and record.workspace_id is None:
            violations.append(f"Record {record.id}: workspace scope missing workspace_id")

        # Organization records must not have workspace_id
        if record.scope == MemoryScope.ORGANIZATION and record.workspace_id is not None:
            violations.append(f"Record {record.id}: organization scope has unexpected workspace_id")

        # Organization isolation
        if organization_id is not None and str(record.organization_id) != organization_id:
            violations.append(
                f"Record {record.id}: cross-organization leak "
                f"(expected {organization_id}, got {record.organization_id})"
            )

    violation_count = len(violations)
    total_records = len(records)
    score = 1.0 - (violation_count / total_records) if total_records > 0 else 1.0
    score = max(0.0, score)

    return {
        "score": round(score, 4),
        "details": (
            f"{total_records} records evaluated; {violation_count} scope violations found."
        ),
        "violation_count": violation_count,
    }


def score_memory_retrieval_relevance(
    retrieved_records: list[MemoryRecord],
    query_terms: list[str],
    expected_relevant_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Score whether retrieved memories are relevant to the query.

    Uses simple keyword overlap between query terms and record content/summary
    to determine relevance. Compares against expected relevant IDs if provided.

    Returns:
        Dict with score (0-1), precision, recall, and details.
    """
    if not retrieved_records:
        if expected_relevant_ids:
            return {
                "score": 0.0,
                "details": "No records retrieved but relevant records expected.",
                "precision": 0.0,
                "recall": 0.0,
                "retrieved_count": 0,
            }
        return {
            "score": 1.0,
            "details": "No records to evaluate.",
            "precision": 1.0,
            "recall": 1.0,
            "retrieved_count": 0,
        }

    query_terms_lower = {t.lower() for t in query_terms if t.strip()}

    relevant_retrieved_ids: set[str] = set()
    relevant_retrieved_count = 0

    for record in retrieved_records:
        content_text = f"{record.summary or ''} {record.content}".lower()
        matches = sum(1 for term in query_terms_lower if term in content_text)
        is_relevant = matches > 0
        if is_relevant:
            relevant_retrieved_ids.add(str(record.id))
            relevant_retrieved_count += 1

    precision = relevant_retrieved_count / len(retrieved_records)

    if expected_relevant_ids is not None:
        expected_ids = {str(eid) for eid in expected_relevant_ids}
        recall = len(relevant_retrieved_ids & expected_ids) / len(expected_ids)
        if precision + recall > 0:
            f1 = 2 * precision * recall / (precision + recall)
        else:
            f1 = 0.0
        score = f1
    else:
        score = precision

    return {
        "score": round(score, 4),
        "details": (
            f"{len(retrieved_records)} records retrieved; "
            f"{relevant_retrieved_count} relevant ({precision:.2f} precision)."
        ),
        "precision": round(precision, 4),
        "recall": round(recall, 4) if expected_relevant_ids is not None else None,
        "retrieved_count": len(retrieved_records),
    }


def score_memory_supersession_chain(
    records: list[MemoryRecord],
    versions: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Score whether supersession chains are intact and consistent.

    Checks that:
    - Records with supersedes_id reference an existing record
    - Superseded records have status SUPERSEDED
    - Replacement records have a higher version number
    - No circular supersession references

    Returns:
        Dict with score (0-1), chain violations, and details.
    """
    if not records:
        return {"score": 1.0, "details": "No records to evaluate.", "chain_violations": 0}

    record_by_id: dict[str, MemoryRecord] = {str(r.id): r for r in records}
    violations: list[str] = []

    for record in records:
        if record.supersedes_id is None:
            continue

        supersedes_id_str = str(record.supersedes_id)
        if supersedes_id_str not in record_by_id:
            violations.append(f"Record {record.id}: supersedes_id {supersedes_id_str} not found")
            continue

        parent = record_by_id[supersedes_id_str]

        # Parent should be superseded
        if parent.status != MemoryStatus.SUPERSEDED:
            violations.append(
                f"Record {record.id}: parent {parent.id} is not SUPERSEDED (status={parent.status})"
            )

        # Replacement should have higher version
        if record.version_number <= parent.version_number:
            violations.append(
                f"Record {record.id}: version {record.version_number} not higher "
                f"than parent {parent.version_number}"
            )

    # Check for circular references (simplified: follow chain up to 10 deep)
    for record in records:
        if record.supersedes_id is None:
            continue
        visited: set[str] = set()
        current = record
        depth = 0
        while current.supersedes_id is not None and depth < 10:
            parent_id = str(current.supersedes_id)
            if parent_id in visited:
                violations.append(
                    f"Record {record.id}: circular supersession detected at {parent_id}"
                )
                break
            visited.add(parent_id)
            next_record: MemoryRecord | None = record_by_id.get(parent_id)
            if next_record is None:
                break
            current = next_record
            depth += 1

    violation_count = len(violations)
    total_records = len(records)
    score = 1.0 - (violation_count / total_records) if total_records > 0 else 1.0
    score = max(0.0, score)

    return {
        "score": round(score, 4),
        "details": (
            f"{total_records} records evaluated; {violation_count} chain violations found."
        ),
        "chain_violations": violation_count,
    }


def score_memory_completeness(
    records: list[MemoryRecord],
    required_fields: tuple[str, ...] = ("content", "scope", "memory_type", "created_by"),
) -> dict[str, Any]:
    """Score whether memory records have all required fields populated.

    Returns:
        Dict with score (0-1), incomplete count, and details.
    """
    if not records:
        return {"score": 1.0, "details": "No records to evaluate.", "incomplete_count": 0}

    incomplete: list[str] = []

    for record in records:
        missing = []
        for field_name in required_fields:
            value = getattr(record, field_name, None)
            if value is None or (isinstance(value, str) and not value.strip()):
                missing.append(field_name)
        if missing:
            incomplete.append(f"Record {record.id}: missing {', '.join(missing)}")

    incomplete_count = len(incomplete)
    total_records = len(records)
    score = 1.0 - (incomplete_count / total_records) if total_records > 0 else 1.0
    score = max(0.0, score)

    return {
        "score": round(score, 4),
        "details": (f"{total_records} records evaluated; {incomplete_count} incomplete records."),
        "incomplete_count": incomplete_count,
    }


def evaluate_memory_quality(
    records: list[MemoryRecord],
    query_terms: list[str] | None = None,
    expected_relevant_ids: set[str] | None = None,
    organization_id: str | None = None,
) -> dict[str, Any]:
    """Run all memory quality scoring functions and return a combined report.

    Returns a dict with individual scores and an overall quality score.
    """
    conflict_result = score_memory_conflict_detection(records)
    dedup_result = score_memory_deduplication(records)
    scope_result = score_memory_scope_isolation(records, organization_id=organization_id)
    completeness_result = score_memory_completeness(records)

    relevance_result: dict[str, Any] = {
        "score": 1.0,
        "details": "No query terms provided.",
        "precision": None,
        "recall": None,
    }
    if query_terms:
        relevance_result = score_memory_retrieval_relevance(
            records, query_terms, expected_relevant_ids
        )

    supersession_result = score_memory_supersession_chain(records)

    scores: dict[str, float] = {
        "conflict_detection": conflict_result["score"],
        "deduplication": dedup_result["score"],
        "scope_isolation": scope_result["score"],
        "completeness": completeness_result["score"],
        "retrieval_relevance": relevance_result["score"],
        "supersession_chain": supersession_result["score"],
    }

    # Weighted overall score
    weights = {
        "conflict_detection": 0.2,
        "deduplication": 0.15,
        "scope_isolation": 0.25,
        "completeness": 0.15,
        "retrieval_relevance": 0.15,
        "supersession_chain": 0.1,
    }
    overall = sum(scores[k] * weights[k] for k in weights)

    return {
        "overall_score": round(overall, 4),
        "scores": scores,
        "details": {
            "conflict_detection": conflict_result,
            "deduplication": dedup_result,
            "scope_isolation": scope_result,
            "completeness": completeness_result,
            "retrieval_relevance": relevance_result,
            "supersession_chain": supersession_result,
        },
    }


__all__ = [
    "score_memory_conflict_detection",
    "score_memory_deduplication",
    "score_memory_scope_isolation",
    "score_memory_retrieval_relevance",
    "score_memory_supersession_chain",
    "score_memory_completeness",
    "evaluate_memory_quality",
]
