"""Real integration tests for RedisClient against an isolated Redis instance.

These tests use a real Redis server (no mocks). The server URL, run id, and
ownership marker are supplied exclusively through test environment variables.
No .env file is read or modified.
"""

import asyncio
import os
from uuid import uuid4

import pytest
from redis.asyncio import Redis as RawRedis
from redis.exceptions import RedisError

from app.infrastructure.redis import RedisClient

LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}


def _require_env() -> tuple[str, str, str]:
    url = os.environ.get("ACTFLOW_TEST_REDIS_URL", "")
    run_id = os.environ.get("ACTFLOW_TEST_REDIS_RUN_ID", "")
    marker = os.environ.get("ACTFLOW_TEST_REDIS_MARKER", "")
    if not url or not run_id or not marker:
        pytest.skip(
            "ACTFLOW_TEST_REDIS_URL, ACTFLOW_TEST_REDIS_RUN_ID, and "
            "ACTFLOW_TEST_REDIS_MARKER must be set for real Redis integration tests."
        )
    return url, run_id, marker


def _assert_loopback(url: str) -> None:
    from urllib.parse import urlparse

    parsed = urlparse(url)
    assert parsed.scheme == "redis"
    assert parsed.hostname in LOOPBACK_HOSTS


async def _own_server(url: str, run_id: str, marker: str) -> None:
    raw = RawRedis.from_url(url, socket_timeout=2, socket_connect_timeout=2)
    try:
        info = await raw.info("server")
        assert info["run_id"] == run_id, "Redis run id does not match the owned server."
        owner_key = "actflow:infra:owner:" + marker
        await raw.set(owner_key, marker)
        stored = await raw.get(owner_key)
        assert stored == marker.encode(), "Redis ownership marker could not be written."
    finally:
        await raw.aclose()


async def _client() -> RedisClient:
    url, run_id, marker = _require_env()
    _assert_loopback(url)
    await _own_server(url, run_id, marker)
    client = RedisClient(url=url)
    await client.initialize()
    return client


async def _cleanup(client: RedisClient, marker: str) -> None:
    namespaces = [
        "org:" + uuid4().hex + ":ws:" + uuid4().hex + ":cache",
        "org:" + uuid4().hex + ":ws:" + uuid4().hex + ":lock",
        "org:" + uuid4().hex + ":ws:" + uuid4().hex + ":counter",
    ]
    for ns in namespaces:
        await client.delete_namespace(ns)
    await client.delete("infrastructure", "owner:" + marker)
    await client.close()


def test_connection_and_ping_against_real_redis():
    url, run_id, marker = _require_env()
    _assert_loopback(url)

    async def run():
        client = RedisClient(url=url)
        try:
            await client.initialize()
            assert client.is_initialized is True
            assert await client.health_check() is True
            assert await client.client.ping() is True
        finally:
            await client.close()

    asyncio.run(run())


def test_json_serialization_and_deserialization_roundtrip():
    url, run_id, marker = _require_env()
    _assert_loopback(url)

    async def run():
        client = await _client()
        try:
            ns = "org:" + uuid4().hex + ":ws:" + uuid4().hex + ":cache"
            payload = {"name": "Alpha", "count": 7, "tags": ["a", "b"], "nested": {"x": 1}}
            assert await client.set(ns, "doc:1", payload) is True
            got = await client.get(ns, "doc:1")
            assert got == payload
            raw = await client.get(ns, "doc:1", deserialize=False)
            assert raw is not None
            assert await client.exists(ns, "doc:1") is True
            assert await client.delete(ns, "doc:1") == 1
            assert await client.get(ns, "doc:1") is None
        finally:
            await _cleanup(client, marker)

    asyncio.run(run())


def test_deserialize_failure_returns_none():
    url, run_id, marker = _require_env()
    _assert_loopback(url)

    async def run():
        client = await _client()
        try:
            ns = "org:" + uuid4().hex + ":ws:" + uuid4().hex + ":cache"
            assert await client.set(ns, "bad:json", "not-json", serialize=False) is True
            assert await client.get(ns, "bad:json") is None
        finally:
            await _cleanup(client, marker)

    asyncio.run(run())


def test_oversized_value_rejected():
    url, run_id, marker = _require_env()
    _assert_loopback(url)

    async def run():
        client = await _client()
        try:
            ns = "org:" + uuid4().hex + ":ws:" + uuid4().hex + ":cache"
            with pytest.raises(ValueError):
                await client.set(ns, "big", "x" * 70000)
        finally:
            await _cleanup(client, marker)

    asyncio.run(run())


def test_key_namespacing_and_tenant_isolation():
    url, run_id, marker = _require_env()
    _assert_loopback(url)

    async def run():
        client = await _client()
        try:
            org_a, ws_a = uuid4(), uuid4()
            org_b, ws_b = uuid4(), uuid4()
            ns_a = client.workspace_namespace(org_a, ws_a, "cache")
            ns_b = client.workspace_namespace(org_b, ws_b, "cache")
            assert ns_a != ns_b
            key = client._make_key(ns_a, "tenant:secret")
            assert key.startswith("actflow:v1:" + ns_a + ":")
            assert await client.set(ns_a, "tenant:secret", "value-a") is True
            assert await client.set(ns_b, "tenant:secret", "value-b") is True
            assert await client.get(ns_a, "tenant:secret") == "value-a"
            assert await client.get(ns_b, "tenant:secret") == "value-b"
            assert await client.get(ns_a, "missing") is None
        finally:
            await _cleanup(client, marker)

    asyncio.run(run())


def test_ttl_expiration():
    url, run_id, marker = _require_env()
    _assert_loopback(url)

    async def run():
        client = await _client()
        try:
            ns = "org:" + uuid4().hex + ":ws:" + uuid4().hex + ":cache"
            assert await client.set(ns, "short", "ephemeral", ttl=1) is True
            assert await client.get(ns, "short") == "ephemeral"
            await asyncio.sleep(1.2)
            assert await client.get(ns, "short") is None
        finally:
            await _cleanup(client, marker)

    asyncio.run(run())


def test_expire_updates_ttl():
    url, run_id, marker = _require_env()
    _assert_loopback(url)

    async def run():
        client = await _client()
        try:
            ns = "org:" + uuid4().hex + ":ws:" + uuid4().hex + ":cache"
            assert await client.set(ns, "t", "v", ttl=86400) is True
            assert await client.expire(ns, "t", 2) is True
            await asyncio.sleep(2.2)
            assert await client.get(ns, "t") is None
        finally:
            await _cleanup(client, marker)

    asyncio.run(run())


def test_counter_operations():
    url, run_id, marker = _require_env()
    _assert_loopback(url)

    async def run():
        client = await _client()
        try:
            ns = "org:" + uuid4().hex + ":ws:" + uuid4().hex + ":counter"
            assert await client.increment(ns, "visits") == 1
            assert await client.increment(ns, "visits") == 2
            assert await client.increment(ns, "visits", amount=5) == 7
            assert await client.increment(ns, "visits", amount=-3) == 4
        finally:
            await _cleanup(client, marker)

    asyncio.run(run())


def test_distributed_lock_acquire_and_release():
    url, run_id, marker = _require_env()
    _assert_loopback(url)

    async def run():
        client = await _client()
        try:
            ns = "org:" + uuid4().hex + ":ws:" + uuid4().hex + ":lock"
            async with client.distributed_lock(ns, "resource:1", ttl=5, max_retries=1) as acquired:
                assert acquired is True
                other = RedisClient(url=url)
                try:
                    await other.initialize()
                    async with other.distributed_lock(
                        ns, "resource:1", ttl=5, max_retries=1
                    ) as other_acquired:
                        assert other_acquired is False
                finally:
                    await other.close()
        finally:
            await _cleanup(client, marker)

    asyncio.run(run())


def test_connection_failure_handling():
    url, run_id, marker = _require_env()
    _assert_loopback(url)

    async def run():
        dead = RedisClient(url="redis://127.0.0.1:1/0", socket_connect_timeout=1, socket_timeout=1)
        try:
            connected = await dead.initialize(required=False)
            assert connected is False
            assert dead.is_initialized is False
            assert await dead.health_check() is False
            with pytest.raises(RedisError):
                await dead.client.ping()
        finally:
            await dead.close()

    asyncio.run(run())


def test_clean_client_shutdown():
    url, run_id, marker = _require_env()
    _assert_loopback(url)

    async def run():
        client = RedisClient(url=url)
        await client.initialize()
        assert client._client is not None
        assert client._pool is not None
        await client.close()
        assert client._client is None
        assert client._pool is None
        assert client.is_initialized is False

    asyncio.run(run())
