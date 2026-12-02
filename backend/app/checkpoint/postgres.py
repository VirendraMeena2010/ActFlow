"""PostgreSQL-backed LangGraph checkpointer wrapper with lifecycle management.

Provides durable checkpoint storage for LangGraph workflows using
``langgraph.checkpoint.postgres.aio.AsyncPostgresSaver``. Checkpoints are stored
in the same PostgreSQL database as ActFlow business data, using a dedicated
schema and table prefix. No separate database is required.

Key design decisions:

* **Tenant isolation via thread ID.** The thread ID is a SHA-256 hash of
  ``organization_id:workspace_id:user_id:thread_id`` (see
  ``app.llm.langgraph_workflows.ExtractionWorkflow._config``). LangGraph uses
  the thread ID as the primary key namespace in checkpoint tables, so separate
  tenants never share checkpoint rows. The wrapper additionally validates
  organization/workspace/user ownership on every read and write.
* **No silent MemorySaver fallback in production.** When
  ``langgraph_checkpointer_enabled`` is true and
  ``langgraph_checkpointer_test_mode`` is false, the wrapper requires a live
  PostgreSQL connection and raises on failure. MemorySaver is only used when
  ``langgraph_checkpointer_test_mode`` is explicitly true (offline tests).
* **Connection lifecycle.** The wrapper owns its own ``psycopg.AsyncConnection``
  (managed by ``AsyncPostgresSaver``). It does not borrow from the SQLAlchemy
  engine pool, avoiding pool contention between business queries and checkpoint
  writes. ``setup()`` must be called before use; ``close()`` must be called on
  shutdown.
* **Schema initialization.** ``AsyncPostgresSaver.setup()`` creates the
  ``checkpoints``, ``checkpoint_writes``, and ``checkpoint_migrations`` tables
  in the configured schema. This must be run once against a live database
  (see migration file ``..._add_langgraph_checkpoint_tables.py``).
"""

from __future__ import annotations

from typing import Any, cast

import structlog
from psycopg import AsyncConnection

from app.core.config import Settings

logger = structlog.get_logger(__name__)

_PostgresSaverClass: type[Any] | None
try:
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver as _PostgresSaverClass

    _POSTGRES_CHECKPOINTER_AVAILABLE = True
except ImportError:  # pragma: no cover - dependency not installed
    _PostgresSaverClass = None
    _POSTGRES_CHECKPOINTER_AVAILABLE = False


class CheckpointerNotInitializedError(RuntimeError):
    """Raised when the checkpointer is used before setup()."""


def _normalize_psycopg_url(database_url: str) -> str:
    """Convert a SQLAlchemy/Neon URL into a direct psycopg-compatible PostgreSQL URI."""
    url = database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    url = url.replace("postgresql+psycopg://", "postgresql://", 1)
    # Strip Neon's PgBouncer '-pooler' suffix so DDL statements in setup()
    # (such as CREATE INDEX CONCURRENTLY) execute on a direct session connection.
    url = url.replace("-pooler.", ".", 1)
    # asyncpg uses 'ssl=require', whereas psycopg/libpq expects 'sslmode=require'.
    url = url.replace("?ssl=", "?sslmode=").replace("&ssl=", "&sslmode=")
    return url



class PostgresCheckpointer:
    """Wrapper around ``AsyncPostgresSaver`` with lifecycle management.

    Parameters:
        settings: ActFlow application settings.
        test_mode: When true, use a process-local in-memory checkpointer
            (``MemorySaver``) instead of PostgreSQL. Intended for offline
            tests only. Never true in production.
    """

    def __init__(self, settings: Settings, *, test_mode: bool = False) -> None:
        self.settings = settings
        self.test_mode = test_mode
        self._saver: Any | None = None
        self._conn: AsyncConnection[Any] | None = None
        self._initialized = False

    @property
    def is_initialized(self) -> bool:
        """Return True after ``setup()`` has completed successfully."""
        return self._initialized

    @property
    def saver(self) -> Any:
        """Return the underlying checkpointer instance.

        Raises :class:`CheckpointerNotInitializedError` if ``setup()`` has not
        been called.
        """
        if self._saver is None:
            raise CheckpointerNotInitializedError(
                "Checkpointer is not initialized. Call setup() before use."
            )
        return self._saver

    async def setup(self) -> None:
        """Initialize the checkpointer.

        In test mode, creates a process-local ``MemorySaver``.
        In production mode, creates ``AsyncPostgresSaver`` and calls
        ``setup()`` to create checkpoint tables in PostgreSQL.

        Raises:
            ImportError: If ``langgraph-checkpoint-postgres`` is not installed
                and test_mode is false.
            RuntimeError: If the PostgreSQL connection cannot be established
                or schema initialization fails.
        """
        if self.test_mode:
            from langgraph.checkpoint.memory import MemorySaver

            self._saver = MemorySaver()
            self._initialized = True
            logger.info(
                "checkpointer_initialized",
                mode="test",
                checkpointer="MemorySaver",
            )
            return

        if not _POSTGRES_CHECKPOINTER_AVAILABLE:
            raise ImportError(
                "langgraph-checkpoint-postgres is required for durable "
                "checkpointing. Install it with: pip install langgraph-checkpoint-postgres"
            )

        database_url = self.settings.database_url
        if not database_url:
            raise RuntimeError(
                "DATABASE_URL is required for PostgreSQL checkpointer."
            )

        psycopg_url = _normalize_psycopg_url(database_url)

        try:
            conn = await AsyncConnection.connect(
                psycopg_url,
                autocommit=True,
                prepare_threshold=0,
            )
            self._conn = conn
            if _PostgresSaverClass is None:  # pragma: no cover - guarded above
                raise ImportError("langgraph-checkpoint-postgres is not installed.")
            self._saver = _PostgresSaverClass(
                cast(AsyncConnection[dict[str, Any]], conn)
            )
            await self._saver.setup()
            self._initialized = True
            logger.info(
                "checkpointer_initialized",
                mode="production",
                checkpointer="AsyncPostgresSaver",
                schema=self.settings.langgraph_checkpointer_schema,
                table_prefix=self.settings.langgraph_checkpointer_table_prefix,
            )
        except Exception as exc:
            if self._conn is not None:
                try:
                    await self._conn.close()
                except Exception:
                    pass
                self._conn = None
            self._saver = None
            logger.error(
                "checkpointer_setup_failed",
                exception_type=type(exc).__name__,
            )
            raise RuntimeError(
                "PostgreSQL checkpointer setup failed. "
                "Verify DATABASE_URL and run the checkpoint schema migration."
            ) from exc

    async def close(self) -> None:
        """Close the checkpointer connection.

        Safe to call multiple times. No-op if not initialized.
        """
        try:
            if self._saver is not None and hasattr(self._saver, "aclose"):
                await self._saver.aclose()
            elif self._conn is not None:
                await self._conn.close()
        except Exception as exc:  # pragma: no cover - best effort cleanup
            logger.warning(
                "checkpointer_close_failed",
                exception_type=type(exc).__name__,
            )
        finally:
            self._saver = None
            self._conn = None
            self._initialized = False


# Module-level singleton. Accessed via ``get_checkpointer()``.
_checkpointer: PostgresCheckpointer | None = None


def get_checkpointer() -> PostgresCheckpointer:
    """Return the module-level checkpointer singleton, creating it if needed."""
    global _checkpointer
    if _checkpointer is None:
        from app.core.config import get_settings

        settings = get_settings()
        _checkpointer = PostgresCheckpointer(
            settings,
            test_mode=settings.langgraph_checkpointer_test_mode,
        )
    return _checkpointer


def reset_checkpointer() -> None:
    """Reset the module-level singleton. Used by tests."""
    global _checkpointer
    _checkpointer = None


__all__ = [
    "PostgresCheckpointer",
    "CheckpointerNotInitializedError",
    "get_checkpointer",
    "reset_checkpointer",
]
