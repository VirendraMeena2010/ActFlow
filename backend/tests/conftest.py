import asyncio
import os
from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine

os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-not-for-production")
os.environ["ACTFLOW_ENV_FILE_DISABLED"] = "1"
os.environ["TESTING"] = "1"
# Application imports require a URL, but must never select an existing database.
os.environ["DATABASE_URL"] = "postgresql+asyncpg://test_disabled@127.0.0.1:1/test_disabled"

from app.db import engine as application_engine  # noqa: E402
from tests.database import (  # noqa: E402
    DATABASE_URL_ENV,
    UnsafeTestDatabaseError,
    isolated_database,
)


@event.listens_for(application_engine.sync_engine, "do_connect")
def refuse_unscoped_application_connection(*_: Any, **__: Any) -> None:
    raise UnsafeTestDatabaseError(
        "Database tests must bind an isolated engine to their application."
    )


@pytest.fixture
def database_engine() -> Iterator[AsyncEngine]:
    if not os.environ.get(DATABASE_URL_ENV):
        pytest.skip(f"Database integration tests require an explicit {DATABASE_URL_ENV}.")
    # NullPool permits the same scoped engine in asyncio.run and TestClient event loops.
    with asyncio.Runner() as runner:
        context = isolated_database()
        engine = runner.run(context.__aenter__())
        try:
            yield engine
        finally:
            runner.run(context.__aexit__(None, None, None))
