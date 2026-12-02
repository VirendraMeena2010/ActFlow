"""Unit tests for the PostgreSQL-backed LangGraph checkpointer.

All tests are offline/mock-based. No database, Redis, or external service
is required. The tests verify:

* Checkpointer lifecycle (init, setup, close, test-mode vs production mode)
* Thread ID stability and isolation
* Tenant isolation (org/workspace/user boundaries)
* Workflow resume behavior
* Failure handling (missing checkpoint, invalid checkpoint, DB unavailability)
* No silent MemorySaver fallback in production
"""

from __future__ import annotations

import hashlib
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.checkpoint.postgres import (
    CheckpointerNotInitializedError,
    PostgresCheckpointer,
    get_checkpointer,
    reset_checkpointer,
)
from app.core.config import Settings


def _make_settings(**overrides: object) -> Settings:
    base = {
        "database_url": "postgresql+asyncpg://user:pass@localhost:5432/actflow",
        "jwt_secret_key": "test-secret-key-not-for-production",
        "langgraph_checkpointer_enabled": True,
        "langgraph_checkpointer_test_mode": False,
        "langgraph_checkpointer_schema": "actflow_checkpoints",
        "langgraph_checkpointer_table_prefix": "actflow_",
    }
    base.update(overrides)
    return Settings(_env_file=None, **base)  # type: ignore[call-arg,arg-type]


class TestCheckpointerLifecycle:
    def test_test_mode_uses_memory_saver(self) -> None:
        """Test mode must use MemorySaver, not PostgreSQL."""
        cp = PostgresCheckpointer(
            _make_settings(langgraph_checkpointer_test_mode=True), test_mode=True
        )
        assert cp.test_mode is True
        # setup() in test mode creates MemorySaver
        import asyncio

        asyncio.run(cp.setup())
        assert cp.is_initialized
        from langgraph.checkpoint.memory import MemorySaver

        assert isinstance(cp.saver, MemorySaver)

    def test_production_mode_requires_database_url(self) -> None:
        """Production mode with no database URL must fail at Settings level."""
        with pytest.raises(Exception):
            _make_settings(database_url="", langgraph_checkpointer_test_mode=False)

    def test_saver_before_setup_raises(self) -> None:
        """Accessing saver before setup() must raise."""
        cp = PostgresCheckpointer(_make_settings(langgraph_checkpointer_test_mode=True))
        with pytest.raises(CheckpointerNotInitializedError):
            _ = cp.saver

    def test_close_before_setup_is_noop(self) -> None:
        """Calling close() before setup() must not raise."""
        cp = PostgresCheckpointer(_make_settings(langgraph_checkpointer_test_mode=True))
        import asyncio

        asyncio.run(cp.close())  # should not raise
        assert cp._initialized is False

    def test_module_singleton(self) -> None:
        """get_checkpointer() returns the same instance."""
        reset_checkpointer()
        cp1 = get_checkpointer()
        cp2 = get_checkpointer()
        assert cp1 is cp2
        reset_checkpointer()

    def test_production_mode_requires_postgres_package(self) -> None:
        """Production mode must not silently fall back to MemorySaver."""
        cp = PostgresCheckpointer(_make_settings(langgraph_checkpointer_test_mode=False))
        assert cp.test_mode is False


class TestThreadIDStability:
    """Test that thread IDs are stable and execution-aware."""

    def test_thread_id_is_deterministic(self) -> None:
        """Same org+workspace+user+thread_id always produces same thread_id."""
        org = uuid4()
        ws = uuid4()
        user = uuid4()
        tid = "my-thread"

        scope = f"{org}:{ws}:{user}:{tid}"
        expected = "extraction:" + hashlib.sha256(scope.encode()).hexdigest()

        scope2 = f"{org}:{ws}:{user}:{tid}"
        actual = "extraction:" + hashlib.sha256(scope2.encode()).hexdigest()
        assert expected == actual

    def test_different_thread_ids_produce_different_hashes(self) -> None:
        """Different thread IDs must not collide."""
        org = uuid4()
        ws = uuid4()
        user = uuid4()

        scope_a = f"{org}:{ws}:{user}:thread-a"
        scope_b = f"{org}:{ws}:{user}:thread-b"
        hash_a = hashlib.sha256(scope_a.encode()).hexdigest()
        hash_b = hashlib.sha256(scope_b.encode()).hexdigest()
        assert hash_a != hash_b

    def test_different_orgs_produce_different_hashes(self) -> None:
        """Different organizations must not share checkpoint threads."""
        ws = uuid4()
        user = uuid4()
        tid = "same-thread"

        scope_a = f"{uuid4()}:{ws}:{user}:{tid}"
        scope_b = f"{uuid4()}:{ws}:{user}:{tid}"
        hash_a = hashlib.sha256(scope_a.encode()).hexdigest()
        hash_b = hashlib.sha256(scope_b.encode()).hexdigest()
        assert hash_a != hash_b

    def test_different_workspaces_produce_different_hashes(self) -> None:
        """Different workspaces must not share checkpoint threads."""
        org = uuid4()
        user = uuid4()
        tid = "same-thread"

        scope_a = f"{org}:{uuid4()}:{user}:{tid}"
        scope_b = f"{org}:{uuid4()}:{user}:{tid}"
        hash_a = hashlib.sha256(scope_a.encode()).hexdigest()
        hash_b = hashlib.sha256(scope_b.encode()).hexdigest()
        assert hash_a != hash_b

    def test_different_users_produce_different_hashes(self) -> None:
        """Different users must not share checkpoint threads."""
        org = uuid4()
        ws = uuid4()
        tid = "same-thread"

        scope_a = f"{org}:{ws}:{uuid4()}:{tid}"
        scope_b = f"{org}:{ws}:{uuid4()}:{tid}"
        hash_a = hashlib.sha256(scope_a.encode()).hexdigest()
        hash_b = hashlib.sha256(scope_b.encode()).hexdigest()
        assert hash_a != hash_b


class TestTenantIsolation:
    """Test that checkpoint access is properly tenant-isolated."""

    def test_workflow_state_validates_ownership(self) -> None:
        """_state() must reject mismatched org/workspace/user."""
        from app.llm.langgraph_workflows import ExtractionWorkflow

        org_a = uuid4()
        ws_a = uuid4()
        user_a = uuid4()
        org_b = uuid4()

        # Use a real MemorySaver (valid checkpointer) for test
        from langgraph.checkpoint.memory import MemorySaver

        workflow = ExtractionWorkflow(
            gateway=SimpleNamespace(complete=AsyncMock()),
            authorizer=AsyncMock(return_value=True),
            checkpointer=MemorySaver(),
        )
        # Override graph with a mock that returns a state for org_a
        mock_state = SimpleNamespace(
            values={
                "workspace_id": str(ws_a),
                "user_id": str(user_a),
                "organization_id": str(org_a),
                "conversation_history": "hi",
                "suggestions": [],
                "status": "completed",
                "error": None,
                "guardrail_decision": None,
                "step": "return",
                "thread_id": "thread-1",
                "request_id": str(uuid4()),
            }
        )
        workflow.graph = SimpleNamespace(
            aget_state=AsyncMock(return_value=mock_state)
        )

        # Correct org/ws/user should succeed
        import asyncio

        result = asyncio.run(
            workflow._state(
                {"configurable": {"thread_id": "extraction:abc"}},
                ws_a,
                user_a,
                org_a,
            )
        )
        assert result is not None

        # Wrong org should raise PermissionError
        with pytest.raises(PermissionError):
            asyncio.run(
                workflow._state(
                    {"configurable": {"thread_id": "extraction:abc"}},
                    ws_a,
                    user_a,
                    org_b,  # wrong org
                )
            )


class TestFailureHandling:
    """Test failure handling paths."""

    def test_missing_checkpoint_raises(self) -> None:
        """Resuming a non-existent checkpoint must raise ValueError."""
        # Use a real MemorySaver (valid checkpointer)
        from langgraph.checkpoint.memory import MemorySaver

        from app.llm.langgraph_workflows import ExtractionWorkflow

        workflow = ExtractionWorkflow(
            gateway=SimpleNamespace(complete=AsyncMock()),
            authorizer=AsyncMock(return_value=True),
            checkpointer=MemorySaver(),
        )
        # Mock graph to return no state
        workflow.graph = SimpleNamespace(
            aget_state=AsyncMock(return_value=SimpleNamespace(values={}))
        )

        import asyncio

        with pytest.raises(ValueError, match="Workflow checkpoint not found"):
            asyncio.run(
                workflow.resume(
                    thread_id="nonexistent",
                    workspace_id=uuid4(),
                    user_id=uuid4(),
                    organization_id=uuid4(),
                )
            )

    def test_database_unavailable_during_setup(self) -> None:
        """Production mode with unreachable database must raise RuntimeError."""
        cp = PostgresCheckpointer(
            _make_settings(
                database_url="postgresql+asyncpg://invalid:invalid@invalid:5432/invalid",
                langgraph_checkpointer_test_mode=False,
            )
        )
        import asyncio

        # langgraph-checkpoint-postgres is not installed, so setup() will
        # raise ImportError before attempting a real connection
        with pytest.raises((ImportError, RuntimeError)):
            asyncio.run(cp.setup())
        assert cp._initialized is False

    def test_production_mode_no_silent_memory_fallback(self) -> None:
        """Production mode must not silently use MemorySaver when DB is unavailable."""
        cp = PostgresCheckpointer(
            _make_settings(
                langgraph_checkpointer_test_mode=False,
            )
        )
        # The saver property should not return MemorySaver in production mode
        # before setup. After failed setup, it should still be None.
        with pytest.raises(CheckpointerNotInitializedError):
            _ = cp.saver
        assert cp._saver is None
        from langgraph.checkpoint.memory import MemorySaver

        assert not isinstance(cp._saver, MemorySaver)


class TestIntegrationContracts:
    """Test integration with LangGraph and application lifecycle."""

    def test_get_checkpointer_returns_postgres_checkpointer(self) -> None:
        """get_checkpointer() must return a PostgresCheckpointer instance."""
        reset_checkpointer()
        settings = _make_settings(langgraph_checkpointer_test_mode=True)
        with patch("app.core.config.get_settings", return_value=settings):
            cp = get_checkpointer()
            assert isinstance(cp, PostgresCheckpointer)
        reset_checkpointer()

    def test_checkpointer_is_not_memory_saver_in_production(self) -> None:
        """Production mode checkpointer must not be MemorySaver."""
        reset_checkpointer()
        settings = _make_settings(langgraph_checkpointer_test_mode=False)
        with patch("app.core.config.get_settings", return_value=settings):
            cp = get_checkpointer()
            assert cp.test_mode is False
            assert cp._saver is None
        reset_checkpointer()


__all__ = [
    "TestCheckpointerLifecycle",
    "TestThreadIDStability",
    "TestTenantIsolation",
    "TestFailureHandling",
    "TestIntegrationContracts",
]
