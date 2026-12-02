"""Run the real API in an owned test schema without external model calls."""

import argparse
import asyncio
import os
from collections.abc import Awaitable, Callable
from typing import Any

os.environ["DATABASE_URL"] = "postgresql+asyncpg://test_disabled@127.0.0.1:1/test_disabled"
os.environ["JWT_SECRET_KEY"] = "controlled-e2e-secret-not-for-production"
os.environ["TESTING"] = "1"

import uvicorn  # noqa: E402
from fastapi import Request, Response  # noqa: E402
from sqlalchemy import event  # noqa: E402

from app.db import engine as application_engine  # noqa: E402
from app.llm.factory import get_llm_gateway  # noqa: E402
from app.llm.types import LLMRequest, LLMResponse  # noqa: E402
from app.main import create_application  # noqa: E402
from tests.database import UnsafeTestDatabaseError, bind_database, isolated_database  # noqa: E402


@event.listens_for(application_engine.sync_engine, "do_connect")
def refuse_default_engine(*_: Any, **__: Any) -> None:
    raise UnsafeTestDatabaseError("Controlled E2E must use its owned database schema.")


class ControlledGateway:
    async def complete(self, request: LLMRequest) -> LLMResponse:
        return LLMResponse(
            content="Controlled E2E response. External model calls are disabled.",
            model="controlled-e2e",
            provider="test_double",
            request_id=request.request_id,
        )


async def serve(port: int) -> None:
    async with isolated_database(migrate=True) as engine:
        application = bind_database(create_application(), engine)
        gateway = ControlledGateway()
        application.dependency_overrides[get_llm_gateway] = lambda: gateway
        schema = engine.sync_engine.get_execution_options()["schema_translate_map"][None]

        @application.middleware("http")
        async def controlled_headers(
            request: Request, call_next: Callable[[Request], Awaitable[Response]]
        ) -> Response:
            response = await call_next(request)
            response.headers["X-Actflow-Test-Schema"] = schema
            response.headers["X-Actflow-External-Models"] = "disabled"
            return response

        server = uvicorn.Server(uvicorn.Config(application, host="127.0.0.1", port=port))
        await server.serve()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18027)
    arguments = parser.parse_args()
    if not 1024 <= arguments.port <= 65535:
        parser.error("Use an unprivileged local port between 1024 and 65535.")
    asyncio.run(serve(arguments.port))
