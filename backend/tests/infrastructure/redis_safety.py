"""Require an independently started Redis instance, not just a URL containing 'test'."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from urllib.parse import urlparse

from redis.asyncio import Redis


@asynccontextmanager
async def owned_redis() -> AsyncIterator[Redis]:
    url = os.environ.get("ACTFLOW_TEST_REDIS_URL", "")
    run_id = os.environ.get("ACTFLOW_TEST_REDIS_RUN_ID", "")
    marker = os.environ.get("ACTFLOW_TEST_REDIS_MARKER", "")
    parsed = urlparse(url)
    if parsed.scheme != "redis" or parsed.hostname not in {"127.0.0.1", "::1", "localhost"}:
        raise RuntimeError("An explicit loopback Redis test instance is required.")
    if not run_id or not marker:
        raise RuntimeError("Redis test ownership and server identity must be bound explicitly.")
    client = Redis.from_url(url, socket_timeout=2, socket_connect_timeout=2)
    try:
        info = await client.info("server")
        if info["run_id"] != run_id or info["tcp_port"] != (parsed.port or 6379):
            raise RuntimeError("Redis test server identity does not match.")
        if await client.get("actflow:infra:owner:" + marker) != marker.encode():
            raise RuntimeError("Redis test instance ownership cannot be verified.")
        yield client
    finally:
        await client.aclose()
