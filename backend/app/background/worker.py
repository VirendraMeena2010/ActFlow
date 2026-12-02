"""Run the existing ARQ worker as a separate process, never in an API lifespan."""

import asyncio

import structlog

from app.background.settings import arq_worker
from app.db.session import close_db_engine

logger = structlog.get_logger(__name__)


async def main() -> None:
    try:
        await arq_worker.start()
    finally:
        await close_db_engine()


def run_worker() -> None:
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("worker_stopped")
    except Exception as exc:
        logger.error("worker_startup_failed", exception_type=type(exc).__name__)
        raise SystemExit(1) from None


if __name__ == "__main__":
    run_worker()
