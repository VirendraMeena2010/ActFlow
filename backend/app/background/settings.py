"""ARQ configuration using its supported worker, retry, and serialization APIs."""

import asyncio
import json
import os
import signal
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from arq import cron
from arq.connections import ArqRedis, RedisSettings
from arq.worker import Worker, func

from app.background.jobs import (
    process_extraction,
    sync_all_email_records,
    sync_calendar_job,
    sync_email_records_job,
    sync_gmail_job,
)
from app.core.config import Settings, get_settings
from app.infrastructure.redis import RedisClient

QUEUE_NAME = "actflow:jobs:v1"


def _safe_exception(value: object) -> dict[str, str]:
    if isinstance(value, BaseException):
        return {"error_type": type(value).__name__}
    raise TypeError("Unsupported queue value")


def serialize_job(value: dict[str, Any]) -> bytes:
    payload = json.dumps(value, default=_safe_exception, allow_nan=False).encode("utf-8")
    if len(payload) > 65536:
        raise ValueError("Queue payload exceeds its size limit")
    return payload


def deserialize_job(value: bytes) -> dict[str, Any]:
    if len(value) > 65536:
        raise ValueError("Queue payload exceeds its size limit")
    parsed = json.loads(value)
    if not isinstance(parsed, dict):
        raise ValueError("Queue payload must be an object")
    return parsed


def queue_client(client: RedisClient, settings: Settings) -> ArqRedis:
    """Share the existing byte-decoding pool, rather than create per-request pools."""
    return ArqRedis(
        pool_or_conn=client.pool,
        job_serializer=serialize_job,
        job_deserializer=deserialize_job,
        default_queue_name=QUEUE_NAME,
        expires_extra_ms=settings.background_result_ttl * 1000,
    )


@asynccontextmanager
async def get_redis_pool(settings: Settings | None = None) -> AsyncIterator[ArqRedis]:
    config = settings or get_settings()
    client = RedisClient(
        url=config.redis_url,
        max_connections=config.redis_max_connections,
        socket_connect_timeout=config.redis_socket_timeout,
        socket_timeout=config.redis_socket_timeout,
    )
    try:
        await client.initialize(required=True)
        queue = queue_client(client, config)
        try:
            yield queue
        finally:
            await queue.aclose(close_connection_pool=False)
    finally:
        await client.close()


async def startup(ctx: dict[str, Any]) -> None:
    if "session_factory" not in ctx:
        from app.db.session import session_factory

        ctx["session_factory"] = session_factory
    ctx.setdefault("max_tries", get_settings().background_max_tries)


class _RedisSettingsDescriptor:
    """Resolve ARQ Redis settings lazily and fail loudly when misconfigured.

    Importing the application must not require Redis. A worker that actually
    needs the queue resolves its connection settings on first access and raises
    a clear configuration error when REDIS_URL is absent.
    """

    def __get__(self, instance: object, owner: type | None = None) -> RedisSettings:
        config = get_settings()
        if not config.redis_url:
            raise RuntimeError(
                "REDIS_URL is required to run background jobs. "
                "Set REDIS_URL and REDIS_ENABLED=true."
            )
        redis_settings = RedisSettings.from_dsn(config.redis_url)
        redis_settings.ssl_check_hostname = redis_settings.ssl
        redis_settings.conn_timeout = max(1, int(config.redis_socket_timeout))
        redis_settings.max_connections = config.redis_max_connections
        return redis_settings


class JobSettings:
    """Settings consumed by the ARQ CLI, including its native health check."""

    settings = get_settings()
    functions = [
        func(process_extraction, name="process_extraction"),
        func(sync_gmail_job, name="sync_gmail_job"),
        func(sync_calendar_job, name="sync_calendar_job"),
        func(sync_email_records_job, name="sync_email_records_job"),
        func(sync_all_email_records, name="sync_all_email_records"),
    ]
    # Conservative periodic email synchronization (DEC-PROD-005 stays open).
    # Removing this single entry disables the schedule without touching the
    # on-demand read path, so the choice is reversible.
    cron_jobs = [
        cron(sync_all_email_records, minute=set(range(0, 60, 15)), run_at_startup=False)
    ]
    redis_settings = _RedisSettingsDescriptor()
    on_startup = startup
    queue_name = QUEUE_NAME
    max_jobs = settings.background_max_jobs
    max_tries = settings.background_max_tries
    job_timeout = settings.background_job_timeout
    keep_result = settings.background_result_ttl
    job_completion_wait = 30
    health_check_interval = 10
    log_results = False
    job_serializer = serialize_job
    job_deserializer = deserialize_job


class ArqWorker:
    def __init__(self, settings: Settings | None = None, *, ctx: dict[str, Any] | None = None):
        self.settings = settings or get_settings()
        self.ctx = ctx or {}
        self.worker: Worker | None = None

    async def start(self, *, burst: bool = False) -> None:
        async with get_redis_pool(self.settings) as pool:
            worker = Worker(
                functions=[
                    func(process_extraction, name="process_extraction"),
                    func(sync_gmail_job, name="sync_gmail_job"),
                    func(sync_calendar_job, name="sync_calendar_job"),
                    func(sync_email_records_job, name="sync_email_records_job"),
                    func(sync_all_email_records, name="sync_all_email_records"),
                ],
                cron_jobs=JobSettings.cron_jobs,
                redis_pool=pool,
                queue_name=QUEUE_NAME,
                on_startup=startup,
                ctx=self.ctx,
                burst=burst,
                max_jobs=self.settings.background_max_jobs,
                max_tries=self.settings.background_max_tries,
                job_timeout=self.settings.background_job_timeout,
                keep_result=self.settings.background_result_ttl,
                job_completion_wait=30,
                health_check_interval=10,
                handle_signals=os.name != "nt",
                log_results=False,
                job_serializer=serialize_job,
                job_deserializer=deserialize_job,
            )
            self.worker = worker
            try:
                await worker.async_run()
            finally:
                try:
                    async with asyncio.timeout(35.0):
                        await worker.close()
                finally:
                    self.worker = None

    async def stop(self) -> None:
        worker = self.worker
        if worker is not None and worker.main_task is not None:
            worker.handle_sig_wait_for_completion(signal.SIGTERM)
            async with asyncio.timeout(35.0):
                await asyncio.gather(worker.main_task, return_exceptions=True)


arq_worker = ArqWorker()
