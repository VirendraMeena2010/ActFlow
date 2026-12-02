"""Static, unit and database-gated tests for durable ARQ job records."""

from __future__ import annotations

import ast
import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from functools import wraps
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import CheckConstraint, ForeignKeyConstraint, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.schema import CreateTable

from app.background import client, jobs
from app.db.models import BackgroundJobRun, Organization, User, Workspace
from app.services import background_jobs

VERSIONS = Path(__file__).resolve().parents[2] / "migrations" / "versions"
MIGRATION = VERSIONS / "f8c2d4e6a9b1_add_background_job_runs.py"


def _async_test(function):
    @wraps(function)
    def run(*args, **kwargs):
        return asyncio.run(function(*args, **kwargs))

    return run


def _metadata(path: Path) -> dict[str, object]:
    tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
    found: dict[str, object] = {}
    for node in tree.body:
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if node.target.id in {"revision", "down_revision", "branch_labels", "depends_on"}:
                found[node.target.id] = ast.literal_eval(node.value)
    return found


def test_model_columns_constraints_indexes_and_foreign_key_policy():
    table = BackgroundJobRun.__table__
    assert set(table.c.keys()) == {
        "id", "function_name", "organization_id", "workspace_id", "user_id", "status",
        "attempt_count", "enqueued_at", "started_at", "finished_at", "error_class",
        "created_at", "updated_at", "deleted_at",
    }
    assert table.c.id.primary_key
    assert table.c.workspace_id.nullable and table.c.user_id.nullable
    assert not table.c.organization_id.nullable
    assert table.c.enqueued_at.server_default is not None
    assert table.c.started_at.nullable and table.c.finished_at.nullable
    assert table.c.error_class.type.length == 128
    checks = {
        constraint.name: str(constraint.sqltext)
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
    }
    assert checks["ck_background_job_runs_status"] == (
        "status IN ('queued', 'in_progress', 'succeeded', 'failed')"
    )
    assert checks["ck_background_job_runs_attempt_count"] == "attempt_count >= 0"
    foreign_keys = [
        constraint
        for constraint in table.constraints
        if isinstance(constraint, ForeignKeyConstraint)
    ]
    assert any(
        [element.parent.name for element in item.elements] == ["workspace_id", "organization_id"]
        and item.ondelete == "RESTRICT"
        for item in foreign_keys
    )
    assert {
        item.elements[0].parent.name: item.ondelete
        for item in foreign_keys
        if len(item.elements) == 1
    } == {"organization_id": "RESTRICT", "user_id": "RESTRICT"}
    assert {index.name for index in table.indexes} == {
        "ix_background_job_runs_org_workspace_status", "ix_background_job_runs_status_enqueued",
    }
    sql = str(CreateTable(table).compile(dialect=postgresql.dialect()))
    assert "PRIMARY KEY (id)" in sql
    assert "FOREIGN KEY(workspace_id, organization_id)" in sql


def test_migration_extends_current_head_and_has_reversible_static_operations():
    assert _metadata(MIGRATION) == {
        "revision": "f8c2d4e6a9b1",
        "down_revision": "f7b1c2d3e4a5",
        "branch_labels": None,
        "depends_on": None,
    }
    scripts = ScriptDirectory.from_config(Config(str(VERSIONS.parents[1] / "alembic.ini")))
    heads = scripts.get_heads()
    # Exactly one head may exist; later migrations chain on top of this one, so
    # the assertion is that this revision is an ancestor of the single head.
    assert len(heads) == 1
    assert "f8c2d4e6a9b1" in {revision.revision for revision in scripts.walk_revisions()}
    tree = ast.parse(MIGRATION.read_text(encoding="utf-8-sig"))
    functions = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)}
    assert {"upgrade", "downgrade"}.issubset(functions)
    calls = {
        node.func.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
    }
    assert {"create_table", "create_index", "drop_index", "drop_table"}.issubset(calls)


def test_error_class_sanitization_discards_messages_payloads_and_invalid_values():
    assert background_jobs._error_class("DatabaseError") == "DatabaseError"
    assert background_jobs._error_class("provider.Error_2") == "provider.Error_2"
    assert background_jobs._error_class(
        "DatabaseError: password=value; payload=private"
    ) == "UnknownError"
    assert background_jobs._error_class("private-provider-response") == "UnknownError"
    assert background_jobs._error_class(None) is None


class _Result:
    def __init__(self, value=None):
        self.value = value

    def scalar_one_or_none(self):
        return self.value


class _RecordSession:
    def __init__(self, *, insert_result=None, existing=None, update_result=None):
        self.insert_result = insert_result
        self.existing = existing
        self.update_result = update_result
        self.calls = []
        self.commit = AsyncMock()
        self.rollback = AsyncMock()

    async def execute(self, statement):
        self.calls.append(statement)
        return _Result(self.update_result if self.update_result is not None else self.insert_result)

    async def scalar(self, statement):
        self.calls.append(statement)
        return self.existing


@_async_test
async def test_record_enqueued_inserts_once_and_duplicate_identity_is_verified():
    org, workspace, user = uuid4(), uuid4(), uuid4()
    now = datetime.now(UTC)
    session = _RecordSession(insert_result="job-1")
    assert await background_jobs.record_enqueued(
        session, job_id="job-1", function_name="process_extraction", organization_id=org,
        workspace_id=workspace, user_id=user, enqueued_at=now,
    ) is True
    assert session.commit.await_count == 1
    statement = session.calls[0]
    assert statement.compile(dialect=postgresql.dialect()).params["status"] == "queued"
    assert statement.compile(dialect=postgresql.dialect()).params["attempt_count"] == 0

    existing = SimpleNamespace(
        function_name="process_extraction",
        organization_id=org,
        workspace_id=workspace,
        user_id=user,
    )
    duplicate = _RecordSession(insert_result=None, existing=existing)
    assert await background_jobs.record_enqueued(
        duplicate, job_id="job-1", function_name="process_extraction", organization_id=org,
        workspace_id=workspace, user_id=user,
    ) is False
    assert duplicate.commit.await_count == 1

    conflict = _RecordSession(
        insert_result=None,
        existing=SimpleNamespace(
            function_name="process_extraction",
            organization_id=uuid4(),
            workspace_id=workspace,
            user_id=user,
        ),
    )
    with pytest.raises(ValueError, match="different durable job identity"):
        await background_jobs.record_enqueued(
            conflict, job_id="job-1", function_name="process_extraction", organization_id=org,
            workspace_id=workspace, user_id=user,
        )
    conflict.rollback.assert_awaited_once()


@_async_test
async def test_in_progress_uses_arq_attempt_and_never_inserts_missing_job():
    org, workspace, user = uuid4(), uuid4(), uuid4()
    session = _RecordSession(update_result="job-2")
    assert await background_jobs.mark_in_progress(
        session, job_id="job-2", function_name="process_extraction", organization_id=org,
        workspace_id=workspace, user_id=user, attempt=3,
    ) is True
    compiled = session.calls[0].compile(dialect=postgresql.dialect())
    assert 3 in compiled.params.values()
    assert "greatest" in str(compiled).lower()
    assert "status IN" in str(compiled)

    missing = _RecordSession(update_result=None)
    assert await background_jobs.mark_in_progress(
        missing, job_id="missing", function_name="process_extraction", organization_id=org,
        workspace_id=workspace, user_id=user, attempt=1,
    ) is False
    assert len(missing.calls) == 1
    with pytest.raises(ValueError, match="positive integer"):
        await background_jobs.mark_in_progress(
            _RecordSession(), job_id="job-2", function_name="process_extraction",
            organization_id=org, workspace_id=workspace, user_id=user, attempt=0,
        )


@pytest.mark.parametrize("status,error_class", [("succeeded", None), ("failed", "DatabaseError")])
@_async_test
async def test_terminal_updates_are_scoped_and_store_only_error_class(status, error_class):
    org, workspace, user = uuid4(), uuid4(), uuid4()
    session = _RecordSession(update_result="job-3")
    assert await background_jobs.mark_finished(
        session, job_id="job-3", function_name="process_extraction", organization_id=org,
        workspace_id=workspace, user_id=user, status=status, error_class=error_class,
    ) is True
    compiled = session.calls[0].compile(dialect=postgresql.dialect())
    assert compiled.params["status"] == status
    assert compiled.params["error_class"] == error_class
    sql = str(compiled)
    assert "organization_id" in sql and "workspace_id" in sql and "user_id" in sql
    assert "status IN" in sql


@_async_test
async def test_terminal_validation_sanitizes_error_and_duplicate_updates_are_noops():
    org, user = uuid4(), uuid4()
    session = _RecordSession(update_result="job-4")
    await background_jobs.mark_finished(
        session, job_id="job-4", function_name="process_extraction", organization_id=org,
        workspace_id=None, user_id=user, status="failed", error_class="SecretError: token=private",
    )
    compiled = session.calls[0].compile(dialect=postgresql.dialect())
    assert compiled.params["error_class"] == "UnknownError"
    assert "private" not in str(session.calls[0])

    terminal = _RecordSession(update_result=None)
    assert await background_jobs.mark_finished(
        terminal, job_id="job-4", function_name="process_extraction", organization_id=org,
        workspace_id=None, user_id=user, status="succeeded",
    ) is False
    late = _RecordSession(update_result=None)
    assert await background_jobs.mark_in_progress(
        late, job_id="job-4", function_name="process_extraction", organization_id=org,
        workspace_id=None, user_id=user, attempt=5,
    ) is False
    with pytest.raises(ValueError, match="succeeded or failed"):
        await background_jobs.mark_finished(
            _RecordSession(), job_id="job-4", function_name="process_extraction",
            organization_id=org, workspace_id=None, user_id=user, status="in_progress",
        )


@_async_test
async def test_enqueue_recording_happens_after_enqueue_and_reports_untracked_failure(monkeypatch):
    org, workspace_id, user = uuid4(), uuid4(), uuid4()
    workspace = SimpleNamespace(id=workspace_id, organization_id=org)
    service = SimpleNamespace(
        user_id=user,
        session=SimpleNamespace(get=AsyncMock(return_value=None)),
        validate_request=AsyncMock(return_value=workspace),
    )
    queue = SimpleNamespace(enqueue_job=AsyncMock(return_value=object()))
    order = []

    async def enqueue(*args, **kwargs):
        order.append("enqueue")
        return object()

    async def record(*args, **kwargs):
        order.append("record")
        assert kwargs["job_id"] == str(expected_id)
        assert kwargs["organization_id"] == org and kwargs["workspace_id"] == workspace_id

    monkeypatch.setattr(client, "record_enqueued", record)
    queue.enqueue_job.side_effect = enqueue
    idempotency = uuid4()
    conversation_id = uuid4()
    expected_id = client.uuid5(
        client.NAMESPACE_URL,
        f"actflow:extraction:v1:{org}:{workspace_id}:{user}:{conversation_id}:{idempotency}",
    )
    monkeypatch.setattr(
        client,
        "job_status",
        AsyncMock(return_value=client.ExtractionJobResponse(job_id=expected_id, status="queued")),
    )
    response = await client.enqueue_extraction(
        service,
        queue,
        client.QueueExtractionRequest(conversation_id=conversation_id, workspace_id=workspace_id),
        idempotency,
    )
    assert response.job_id == expected_id
    assert order == ["enqueue", "record"]

    service.validate_request.reset_mock(return_value=True)
    queue.enqueue_job.side_effect = None
    queue.enqueue_job.return_value = None
    monkeypatch.setattr(
        client, "record_enqueued", AsyncMock(side_effect=RuntimeError("db failure"))
    )
    with pytest.raises(client.HTTPException) as failure:
        await client.enqueue_extraction(
            service,
            queue,
            client.QueueExtractionRequest(
                conversation_id=conversation_id, workspace_id=workspace_id
            ),
            idempotency,
        )
    assert failure.value.status_code == 503
    assert "queued but durable tracking is unavailable" in failure.value.detail


@_async_test
async def test_enqueue_record_is_not_attempted_when_arq_enqueue_fails(monkeypatch):
    service = SimpleNamespace(
        user_id=uuid4(), session=SimpleNamespace(get=AsyncMock(return_value=None)),
        validate_request=AsyncMock(
            return_value=SimpleNamespace(id=uuid4(), organization_id=uuid4())
        ),
    )
    queue = SimpleNamespace(enqueue_job=AsyncMock(side_effect=client.RedisError("offline")))
    record = AsyncMock()
    monkeypatch.setattr(client, "record_enqueued", record)
    with pytest.raises(client.HTTPException) as failure:
        await client.enqueue_extraction(
            service, queue,
            client.QueueExtractionRequest(conversation_id=uuid4(), workspace_id=uuid4()), uuid4(),
        )
    assert failure.value.status_code == 503
    record.assert_not_awaited()


@_async_test
async def test_worker_retries_without_terminal_mark_and_marks_terminal_failure_safely(monkeypatch):
    job_id, org, workspace, user, conversation = (uuid4() for _ in range(5))
    session = MagicMock()
    session.scalar = AsyncMock(return_value=True)
    session.get = AsyncMock(return_value=None)

    @asynccontextmanager
    async def factory():
        yield session

    service = SimpleNamespace(
        validate_request=AsyncMock(return_value=SimpleNamespace(organization_id=org)),
        extract_suggestions=AsyncMock(
            side_effect=jobs.ExtractionError(
                "synthetic private payload", status_code=503, code="retry"
            )
        ),
    )
    monkeypatch.setattr(jobs, "ExtractionService", MagicMock(return_value=service))
    started = AsyncMock(return_value=True)
    finished = AsyncMock(return_value=True)
    monkeypatch.setattr(jobs, "_mark_extraction_started", started)
    monkeypatch.setattr(jobs, "_mark_extraction_finished", finished)
    ctx = {"job_id": str(job_id), "session_factory": factory, "job_try": 1, "max_tries": 2}
    with pytest.raises(jobs.Retry):
        await jobs.process_extraction(ctx, str(conversation), str(workspace), str(user))
    started.assert_awaited_once()
    finished.assert_not_awaited()

    ctx["job_try"] = 2
    with pytest.raises(jobs.ExtractionJobFailed) as failure:
        await jobs.process_extraction(ctx, str(conversation), str(workspace), str(user))
    assert "synthetic private payload" not in str(failure.value)
    finished.assert_awaited_once()
    assert finished.await_args.kwargs["status"] == "failed"
    assert finished.await_args.kwargs["error_class"] == "ExtractionError"


@_async_test
async def test_worker_success_marks_record_succeeded_and_keeps_existing_audit_receipt(monkeypatch):
    job_id, org, workspace, user, conversation = (uuid4() for _ in range(5))
    session = MagicMock()
    session.scalar = AsyncMock(return_value=True)
    session.get = AsyncMock(return_value=None)
    session.commit = AsyncMock()

    @asynccontextmanager
    async def factory():
        yield session

    suggestions = [SimpleNamespace(id=uuid4())]
    service = SimpleNamespace(
        validate_request=AsyncMock(return_value=SimpleNamespace(organization_id=org)),
        extract_suggestions=AsyncMock(return_value=suggestions),
    )
    monkeypatch.setattr(jobs, "ExtractionService", MagicMock(return_value=service))
    started, finished = AsyncMock(return_value=True), AsyncMock(return_value=True)
    monkeypatch.setattr(jobs, "_mark_extraction_started", started)
    monkeypatch.setattr(jobs, "_mark_extraction_finished", finished)
    result = await jobs.process_extraction(
        {"job_id": str(job_id), "session_factory": factory, "job_try": 1},
        str(conversation), str(workspace), str(user),
    )
    assert result["status"] == "completed"
    started.assert_awaited_once()
    finished.assert_awaited_once()
    assert finished.await_args.kwargs["status"] == "succeeded"
    event = session.add.call_args.args[0]
    assert event.event_type == jobs.COMPLETION_EVENT
    assert event.organization_id == org and event.actor_user_id == user
    assert event.details["result"] == result


@_async_test
async def test_database_gated_lifecycle_constraints_and_isolation(database_engine):
    factory = async_sessionmaker(database_engine, expire_on_commit=False)
    org_a = Organization(name="Job A", slug=f"job-a-{uuid4().hex}")
    org_b = Organization(name="Job B", slug=f"job-b-{uuid4().hex}")
    user = User(
        email=f"job-{uuid4().hex}@example.com",
        password_hash="hash",
        display_name="Job",
        status="active",
    )
    workspace = Workspace(
        organization=org_a, workspace_type="general", status="active", timezone="UTC"
    )
    async with factory() as session:
        session.add_all([org_a, org_b, user, workspace])
        await session.flush()
        job_id = f"arq-{uuid4()}"
        assert await background_jobs.record_enqueued(
            session, job_id=job_id, function_name="process_extraction", organization_id=org_a.id,
            workspace_id=workspace.id, user_id=user.id,
        )
        assert not await background_jobs.record_enqueued(
            session, job_id=job_id, function_name="process_extraction", organization_id=org_a.id,
            workspace_id=workspace.id, user_id=user.id,
        )
        assert await background_jobs.mark_in_progress(
            session, job_id=job_id, organization_id=org_a.id, workspace_id=workspace.id,
            user_id=user.id, attempt=2,
        )
        assert not await background_jobs.mark_finished(
            session, job_id=job_id, function_name="process_extraction",
            organization_id=org_b.id, workspace_id=workspace.id,
            user_id=user.id, status="failed", error_class="ValueError",
        )
        assert await background_jobs.mark_finished(
            session, job_id=job_id, function_name="process_extraction",
            organization_id=org_a.id, workspace_id=workspace.id,
            user_id=user.id, status="failed", error_class="ValueError: private message",
        )
        assert not await background_jobs.mark_in_progress(
            session, job_id=job_id, organization_id=org_a.id, workspace_id=workspace.id,
            user_id=user.id, attempt=3,
        )
        stored = await session.get(BackgroundJobRun, job_id)
        assert stored is not None and stored.status == "failed"
        assert stored.attempt_count == 2 and stored.error_class == "UnknownError"
        nullable_id = f"arq-{uuid4()}"
        assert await background_jobs.record_enqueued(
            session, job_id=nullable_id, function_name="generic_job", organization_id=org_a.id,
            workspace_id=None, user_id=None,
        )
        nullable = await session.get(BackgroundJobRun, nullable_id)
        assert nullable is not None and nullable.workspace_id is None and nullable.user_id is None
        with pytest.raises(Exception):
            await session.execute(
                text("UPDATE background_job_runs SET status='invalid' WHERE id=:id"),
                {"id": nullable_id},
            )
            await session.commit()
        await session.rollback()
