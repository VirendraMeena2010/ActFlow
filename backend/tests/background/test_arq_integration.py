"""Real ARQ integration tests against an isolated Redis instance.

Uses a real ARQ Worker and real Redis (127.0.0.1:16379, db 5) -- no mocks.
The existing ARQ configuration, worker, serializers, queue name and job
registration are reused from app.background.settings and app.background.jobs.

Required environment variables:
  ACTFLOW_TEST_REDIS_RUN_ID   Redis SERVER run_id (from INFO SERVER)
  ACTFLOW_TEST_REDIS_MARKER   ownership marker written to Redis
  ACTFLOW_ENV_FILE_DISABLED=1
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import uuid4

import pytest
from arq import Retry
from arq.connections import ArqRedis
from arq.jobs import Job
from arq.worker import Worker, func
from redis.asyncio import Redis as RawRedis

from app.background.jobs import process_extraction
from app.background.settings import (
    QUEUE_NAME,
    deserialize_job,
    queue_client,
    serialize_job,
    startup,
)
from app.core.config import Settings
from app.infrastructure.redis import RedisClient

TEST_REDIS_DB = 5
TEST_REDIS_URL = f"redis://127.0.0.1:16379/{TEST_REDIS_DB}"


async def _safe_close(worker: Worker) -> None:
    """Close a worker, tolerating ARQ's Windows-only SIGUSR1 close path.

    arq's Worker.close() calls signal.SIGUSR1 when signal handling is disabled,
    but SIGUSR1 does not exist on Windows. The application shutdown path
    (ArqWorker.stop) uses signal.SIGTERM instead and is unaffected. This is a
    test-harness workaround for an ARQ-on-Windows limitation, not an application
    code change.
    """
    try:
        await worker.close()
    except AttributeError:
        pass




def _require_env() -> tuple[str, str]:
    run_id = os.environ.get("ACTFLOW_TEST_REDIS_RUN_ID", "")
    marker = os.environ.get("ACTFLOW_TEST_REDIS_MARKER", "")
    if not run_id or not marker:
        pytest.skip(
            "ACTFLOW_TEST_REDIS_RUN_ID and ACTFLOW_TEST_REDIS_MARKER must be set "
            "for real ARQ integration tests against an owned Redis instance."
        )
    return run_id, marker


def _settings() -> Settings:
    return Settings(
        _env_file=None,
        jwt_secret_key="test-only-arq-integration-signing-key",
        redis_url=TEST_REDIS_URL,
        testing=True,
        background_jobs_enabled=True,
        background_max_jobs=2,
        background_max_tries=3,
        background_job_timeout=1,
        background_result_ttl=60,
        redis_max_connections=5,
        redis_socket_timeout=2,
    )


async def _assert_owned(run_id: str, marker: str) -> None:
    raw = RawRedis.from_url(TEST_REDIS_URL, socket_timeout=2, socket_connect_timeout=2)
    try:
        info = await raw.info("server")
        assert info["run_id"] == run_id, "Redis run id does not match the owned server."
        assert int(info["tcp_port"]) == 16379, "Redis is not listening on port 16379."
        owner_key = "actflow:infra:owner:" + marker
        await raw.set(owner_key, marker)
        stored = await raw.get(owner_key)
        assert stored == marker.encode(), "Redis ownership marker could not be written."
    finally:
        await raw.aclose()


@asynccontextmanager
async def _queue() -> AsyncIterator[ArqRedis]:
    client = RedisClient(
        url=TEST_REDIS_URL,
        max_connections=5,
        socket_connect_timeout=2,
        socket_timeout=2,
    )
    await client.initialize(required=True)
    queue = queue_client(client, _settings())
    try:
        yield queue
    finally:
        await queue.aclose(close_connection_pool=False)
        await client.close()


async def _run_worker(
    functions,
    jobs,
    *,
    max_tries: int = 3,
    job_timeout: int = 1,
) -> list[Job]:
    client = RedisClient(
        url=TEST_REDIS_URL,
        max_connections=5,
        socket_connect_timeout=2,
        socket_timeout=2,
    )
    await client.initialize(required=True)
    queue = queue_client(client, _settings())
    worker = Worker(
        functions=[func(f, name=f.__name__) for f in functions],
        redis_pool=queue,
        queue_name=QUEUE_NAME,
        on_startup=startup,
        ctx={},
        burst=True,
        max_jobs=2,
        max_tries=max_tries,
        job_timeout=job_timeout,
        keep_result=60,
        job_completion_wait=30,
        handle_signals=False,
        log_results=False,
        job_serializer=serialize_job,
        job_deserializer=deserialize_job,
    )
    enqueued: list[Job] = []
    for job_name, kwargs, job_id in jobs:
        job = await queue.enqueue_job(job_name, _job_id=job_id, **kwargs)
        enqueued.append(job)
    await worker.async_run()
    await _safe_close(worker)
    await queue.aclose(close_connection_pool=False)
    await client.close()
    return enqueued


# --- test job functions (module-level so ARQ can reference them) ---

async def good_job(ctx: dict) -> dict:
    return {"status": "ok", "value": 42}


async def always_fail_job(ctx: dict):
    raise ValueError("this job always fails")


async def retry_then_succeed_job(ctx: dict) -> dict:
    try_count = int(ctx.get("job_try", 1))
    if try_count < 2:
        raise Retry(defer=0)
    return {"status": "succeeded_after_retry", "tries": try_count}


async def always_retry_job(ctx: dict):
    raise Retry(defer=0)


async def slow_job(ctx: dict):
    import asyncio as _asyncio

    await _asyncio.sleep(10)
    return {"status": "too slow"}


def test_process_extraction_job_is_registered():
    from app.background.settings import JobSettings

    names = [f.name for f in JobSettings.functions]
    assert "process_extraction" in names
    assert JobSettings.queue_name == QUEUE_NAME


def test_worker_starts_and_shuts_down_against_real_redis():
    run_id, marker = _require_env()

    async def run():
        await _assert_owned(run_id, marker)
        client = RedisClient(
            url=TEST_REDIS_URL,
            max_connections=5,
            socket_connect_timeout=2,
            socket_timeout=2,
        )
        await client.initialize(required=True)
        assert client.is_initialized is True
        assert await client.health_check() is True
        queue = queue_client(client, _settings())
        try:
            worker = Worker(
                functions=[func(process_extraction, name="process_extraction")],
                redis_pool=queue,
                queue_name=QUEUE_NAME,
                on_startup=startup,
                ctx={},
                burst=True,
                max_jobs=2,
                max_tries=3,
                job_timeout=1,
                keep_result=60,
                job_completion_wait=30,
                handle_signals=False,
                log_results=False,
                job_serializer=serialize_job,
                job_deserializer=deserialize_job,
            )
            assert "process_extraction" in worker.functions
            await worker.async_run()
            await _safe_close(worker)
        finally:
            await queue.aclose(close_connection_pool=False)
            await client.close()

    asyncio.run(run())


def test_worker_discovers_registered_job():
    run_id, marker = _require_env()

    async def run():
        await _assert_owned(run_id, marker)
        async with _queue() as queue:
            client = RedisClient(
                url=TEST_REDIS_URL,
                max_connections=5,
                socket_connect_timeout=2,
                socket_timeout=2,
            )
            await client.initialize(required=True)
            try:
                worker = Worker(
                    functions=[func(process_extraction, name="process_extraction")],
                    redis_pool=queue,
                    queue_name=QUEUE_NAME,
                    on_startup=startup,
                    ctx={},
                    burst=True,
                    max_jobs=2,
                    max_tries=3,
                    job_timeout=1,
                    keep_result=60,
                    job_completion_wait=30,
                    handle_signals=False,
                    log_results=False,
                    job_serializer=serialize_job,
                    job_deserializer=deserialize_job,
                )
                assert "process_extraction" in worker.functions
                await _safe_close(worker)
            finally:
                await client.close()

    asyncio.run(run())


def test_successful_job_execution_and_result_retrieval():
    run_id, marker = _require_env()

    async def run():
        await _assert_owned(run_id, marker)
        job_id = f"arq-test-good-{uuid4().hex}"
        jobs = [("good_job", {}, job_id)]
        enqueued = await _run_worker([good_job], jobs, max_tries=3, job_timeout=1)
        assert len(enqueued) == 1
        info = await enqueued[0].info()
        assert info is not None
        assert info.function == "good_job"
        result_info = await enqueued[0].result_info()
        assert result_info.success is True
        assert result_info.result == {"status": "ok", "value": 42}

    asyncio.run(run())


def test_failed_job_no_retry():
    run_id, marker = _require_env()

    async def run():
        await _assert_owned(run_id, marker)
        job_id = f"arq-test-fail-{uuid4().hex}"
        jobs = [("always_fail_job", {}, job_id)]
        enqueued = await _run_worker([always_fail_job], jobs, max_tries=1, job_timeout=1)
        result_info = await enqueued[0].result_info()
        assert result_info.success is False

    asyncio.run(run())


def test_retry_behavior_succeeds_on_second_try():
    run_id, marker = _require_env()

    async def run():
        await _assert_owned(run_id, marker)
        job_id = f"arq-test-retry-{uuid4().hex}"
        jobs = [("retry_then_succeed_job", {}, job_id)]
        enqueued = await _run_worker([retry_then_succeed_job], jobs, max_tries=3, job_timeout=1)
        result_info = await enqueued[0].result_info()
        assert result_info.success is True
        assert result_info.result == {"status": "succeeded_after_retry", "tries": 2}

    asyncio.run(run())


def test_failure_after_retries_exhausted():
    run_id, marker = _require_env()

    async def run():
        await _assert_owned(run_id, marker)
        job_id = f"arq-test-exhaust-{uuid4().hex}"
        jobs = [("always_retry_job", {}, job_id)]
        enqueued = await _run_worker([always_retry_job], jobs, max_tries=3, job_timeout=1)
        result_info = await enqueued[0].result_info()
        assert result_info.success is False

    asyncio.run(run())


def test_timeout_behavior():
    run_id, marker = _require_env()

    async def run():
        await _assert_owned(run_id, marker)
        job_id = f"arq-test-timeout-{uuid4().hex}"
        jobs = [("slow_job", {}, job_id)]
        enqueued = await _run_worker([slow_job], jobs, max_tries=1, job_timeout=1)
        result_info = await enqueued[0].result_info()
        assert result_info.success is False

    asyncio.run(run())


def test_idempotent_enqueue_same_job_id():
    run_id, marker = _require_env()

    async def run():
        await _assert_owned(run_id, marker)
        job_id = f"arq-test-idem-{uuid4().hex}"
        client = RedisClient(
            url=TEST_REDIS_URL,
            max_connections=5,
            socket_connect_timeout=2,
            socket_timeout=2,
        )
        await client.initialize(required=True)
        queue = queue_client(client, _settings())
        try:
            # ARQ enforces job-id uniqueness: enqueueing the same id twice
            # returns the existing job the first time and None the second.
            first = await queue.enqueue_job("good_job", _job_id=job_id)
            assert first is not None
            assert first.job_id == job_id
            duplicate = await queue.enqueue_job("good_job", _job_id=job_id)
            assert duplicate is None, "ARQ should not enqueue a duplicate job id."
            worker = Worker(
                functions=[func(good_job, name="good_job")],
                redis_pool=queue,
                queue_name=QUEUE_NAME,
                on_startup=startup,
                ctx={},
                burst=True,
                max_jobs=2,
                max_tries=1,
                job_timeout=1,
                keep_result=60,
                job_completion_wait=30,
                handle_signals=False,
                log_results=False,
                job_serializer=serialize_job,
                job_deserializer=deserialize_job,
            )
            await worker.async_run()
            await _safe_close(worker)
        finally:
            await queue.aclose(close_connection_pool=False)
            await client.close()
        result_info = await first.result_info()
        assert result_info.success is True
        assert result_info.result == {"status": "ok", "value": 42}

    asyncio.run(run())


def test_queue_enqueue_through_actual_arq_mechanism():
    run_id, marker = _require_env()

    async def run():
        await _assert_owned(run_id, marker)
        async with _queue() as queue:
            job_id = f"arq-test-enqueue-{uuid4().hex}"
            job = await queue.enqueue_job(
                "good_job",
                _job_id=job_id,
            )
            assert job.job_id == job_id
            # Run a worker to process it.
            client = RedisClient(
                url=TEST_REDIS_URL,
                max_connections=5,
                socket_connect_timeout=2,
                socket_timeout=2,
            )
            await client.initialize(required=True)
            try:
                worker = Worker(
                    functions=[func(good_job, name="good_job")],
                    redis_pool=queue,
                    queue_name=QUEUE_NAME,
                    on_startup=startup,
                    ctx={},
                    burst=True,
                    max_jobs=2,
                    max_tries=1,
                    job_timeout=1,
                    keep_result=60,
                    job_completion_wait=30,
                    handle_signals=False,
                    log_results=False,
                    job_serializer=serialize_job,
                    job_deserializer=deserialize_job,
                )
                await worker.async_run()
                await _safe_close(worker)
            finally:
                await client.close()
            result_info = await job.result_info()
            assert result_info.success is True
            assert result_info.result == {"status": "ok", "value": 42}

    asyncio.run(run())
