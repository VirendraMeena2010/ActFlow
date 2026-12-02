from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from app.memory.service import content_fingerprint, validate_validity
from app.memory.types import MemoryError
from app.schemas.memory import MemoryCreateRequest, MemorySearchRequest, MemoryUpdateRequest

WORKSPACE_ID = "adfd3d8e-8e25-47bd-9148-1644d6a0ca43"


def test_creation_is_explicit_and_private_by_default() -> None:
    request = MemoryCreateRequest(
        workspace_id=WORKSPACE_ID,
        memory_type="business_knowledge",
        content="  Acme sells software.  ",
    )
    assert request.scope == "private"
    assert request.content == "Acme sells software."


@pytest.mark.parametrize(
    "overrides",
    [
        {"content": "   "},
        {"content": "x" * 4001},
        {"memory_type": "ephemeral_context"},
        {"scope": "all_users"},
        {"verification_status": "user_confirmed"},
        {"status": "active"},
        {"owner_user_id": WORKSPACE_ID},
        {"fact_key": "Bad Topic Key"},
        {"valid_until": "2027-01-01T10:00:00"},
    ],
)
def test_creation_rejects_invalid_or_authority_fields(overrides: dict[str, object]) -> None:
    values = {"workspace_id": WORKSPACE_ID, "memory_type": "business_knowledge", "content": "Fact"}
    values.update(overrides)
    with pytest.raises(ValidationError):
        MemoryCreateRequest.model_validate(values)


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"content": None, "change_reason": "Correction"},
        {"content": "New fact"},
        {"summary": None},
        {"status": "superseded"},
        {"status": None},
        {"fact_key": "new-key"},
        {"scope": "organization"},
        {"expected_version": "1"},
    ],
)
def test_changes_require_valid_fields_version_and_explicit_correction_reason(
    changes: dict[str, object],
) -> None:
    with pytest.raises(ValidationError):
        MemoryUpdateRequest.model_validate({"expected_version": 1, **changes})


def test_exclusion_and_explicit_optional_field_clearing_are_supported() -> None:
    assert MemoryUpdateRequest(expected_version=1, status="excluded").status == "excluded"
    correction = MemoryUpdateRequest(
        expected_version=2, summary=None, change_reason="Remove summary"
    )
    assert "summary" in correction.model_fields_set
    assert correction.summary is None


def test_duplicates_are_normalized_without_changing_authoritative_text() -> None:
    assert content_fingerprint("Concise EMAIL replies") == content_fingerprint(
        " concise\nemail  replies "
    )
    assert content_fingerprint("Concise replies") != content_fingerprint("Detailed replies")


def test_recent_operations_requires_explicit_bounded_validity() -> None:
    now = datetime.now(UTC)
    validate_validity("recent_operations", now + timedelta(days=7), now)
    validate_validity("business_knowledge", None, now)
    for expiry in (None, now, now - timedelta(seconds=1), now + timedelta(days=15)):
        with pytest.raises(MemoryError):
            validate_validity("recent_operations", expiry, now)
    with pytest.raises(MemoryError):
        validate_validity("business_knowledge", datetime(2027, 1, 1), now)


@pytest.mark.parametrize("query,limit", [("   ", 10), ("x" * 1001, 10), ("Acme", 0), ("Acme", 21)])
def test_search_is_bounded(query: str, limit: int) -> None:
    with pytest.raises(ValidationError):
        MemorySearchRequest(workspace_id=WORKSPACE_ID, query=query, limit=limit)


@pytest.mark.parametrize("scope", ["admin_private", "organization"])
def test_explicit_organization_only_creation_is_supported(scope: str) -> None:
    request = MemoryCreateRequest(
        organization_id=WORKSPACE_ID,
        scope=scope,
        memory_type="business_knowledge",
        content="Organization fact",
    )
    assert request.workspace_id is None
    assert str(request.organization_id) == WORKSPACE_ID
    assert request.scope == scope


@pytest.mark.parametrize(
    "values",
    [
        {},
        {"organization_id": WORKSPACE_ID},
        {"organization_id": WORKSPACE_ID, "scope": "private"},
        {"organization_id": WORKSPACE_ID, "scope": "workspace"},
        {"organization_id": WORKSPACE_ID, "scope": "employee_private"},
        {"organization_id": WORKSPACE_ID, "scope": "workspace_shared"},
        {"organization_id": WORKSPACE_ID, "scope": "org_shared"},
        {
            "organization_id": WORKSPACE_ID,
            "scope": "admin_private",
            "source_message_id": WORKSPACE_ID,
        },
    ],
)
def test_creation_does_not_infer_scopes_or_workspace_provenance(values: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        MemoryCreateRequest.model_validate(
            {"memory_type": "business_knowledge", "content": "Fact", **values}
        )


@pytest.mark.parametrize("scope", [None, "admin_private", "organization"])
def test_organization_only_search_has_explicit_supported_scopes(scope: str | None) -> None:
    request = MemorySearchRequest(organization_id=WORKSPACE_ID, scope=scope, query="Fact")
    assert request.workspace_id is None


@pytest.mark.parametrize("scope", ["private", "workspace", "employee_private", "all"])
def test_organization_only_search_rejects_employee_or_unknown_scopes(scope: str) -> None:
    with pytest.raises(ValidationError):
        MemorySearchRequest(organization_id=WORKSPACE_ID, scope=scope, query="Fact")
