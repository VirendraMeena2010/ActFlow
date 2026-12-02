"""Redis connection management for ActFlow.

Provides a centralized, async Redis client with connection pooling,
configurable timeouts, reconnection handling, and key namespacing.

Redis is used for temporary caching and coordination only. It is never
the source of truth for durable business records.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import quote
from uuid import UUID

import structlog
from redis.asyncio import ConnectionPool, Redis
from redis.exceptions import LockNotOwnedError, RedisError

from app.core.config import get_settings

logger = structlog.get_logger(__name__)

# Key namespace prefix for all ActFlow keys in Redis.
KEY_PREFIX = "actflow"

# Default key expiration in seconds (24 hours).
DEFAULT_TTL_SECONDS = 86_400


class RedisClient:
    """Centralized async Redis client with connection pooling.

    Responsibilities:
      - Connection pooling with configurable size and timeouts
      - Automatic reconnection on transient failures
      - Key namespacing for tenant isolation
      - JSON serialization with safe deserialization
      - TTL-based expiration and invalidation
      - Connection health monitoring
    """

    def __init__(
        self,
        *,
        url: str | None = None,
        max_connections: int = 10,
        socket_connect_timeout: float = 5.0,
        socket_timeout: float = 5.0,
        socket_keepalive: bool = True,
        health_check_interval: int = 30,
        retry_on_timeout: bool = False,
        retry_on_error: list[type[Exception]] | None = None,
        decode_responses: bool = False,
    ) -> None:
        self.url = url if url is not None else get_settings().redis_url
        self.max_connections = max_connections
        self.socket_connect_timeout = socket_connect_timeout
        self.socket_timeout = socket_timeout
        self.socket_keepalive = socket_keepalive
        self.health_check_interval = health_check_interval
        self.retry_on_timeout = retry_on_timeout
        self.retry_on_error = retry_on_error or []
        self.decode_responses = decode_responses

        self._pool: ConnectionPool | None = None
        self._client: Redis | None = None
        self._initialized = False
        self._lifecycle_lock = asyncio.Lock()

    def _build_pool(self) -> ConnectionPool:
        return ConnectionPool.from_url(
            self.url,
            max_connections=self.max_connections,
            socket_connect_timeout=self.socket_connect_timeout,
            socket_timeout=self.socket_timeout,
            socket_keepalive=self.socket_keepalive,
            health_check_interval=self.health_check_interval,
            retry_on_timeout=self.retry_on_timeout,
            retry_on_error=self.retry_on_error,
            decode_responses=self.decode_responses,
        )

    async def initialize(self, *, required: bool = False) -> bool:
        """Initialize once; retain the pool so a later probe can reconnect."""
        async with self._lifecycle_lock:
            if self._client is None:
                self._pool = self._build_pool()
                self._client = Redis(connection_pool=self._pool)
            connected = await self.health_check()
        if required and not connected:
            raise RedisError("The required Redis dependency is unavailable.")
        return connected

    async def close(self) -> None:
        """Close the Redis client and connection pool."""
        async with self._lifecycle_lock:
            client, pool = self._client, self._pool
            self._client = None
            self._pool = None
            self._initialized = False
            try:
                if client is not None:
                    await client.aclose(close_connection_pool=False)
            finally:
                if pool is not None:
                    await pool.disconnect()
        logger.info("redis_closed")

    @property
    def pool(self) -> ConnectionPool:
        if self._pool is None:
            raise RuntimeError("Redis pool is not initialized.")
        return self._pool

    @property
    def client(self) -> Redis:
        if self._client is None:
            raise RuntimeError("Redis client not initialized. Call initialize() first.")
        return self._client

    @property
    def is_initialized(self) -> bool:
        return self._initialized

    async def health_check(self, *, timeout: float = 2) -> bool:
        """Return True if Redis is reachable, False otherwise."""
        if self._client is None:
            return False
        try:
            async with asyncio.timeout(timeout):
                result = await self._client.ping()
            self._initialized = bool(result)
            return bool(result)
        except (RedisError, TimeoutError, OSError) as exc:
            self._initialized = False
            logger.warning("redis_probe_unavailable", exception_type=type(exc).__name__)
            return False

    @staticmethod
    def workspace_namespace(
        organization_id: UUID, workspace_id: UUID, purpose: str = "cache"
    ) -> str:
        if not isinstance(organization_id, UUID) or not isinstance(workspace_id, UUID):
            raise ValueError("Workspace cache scopes require UUID identifiers.")
        if not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", purpose):
            raise ValueError("Invalid cache purpose.")
        return f"org:{organization_id.hex}:ws:{workspace_id.hex}:{purpose}"

    def _make_key(self, namespace: str, key: str) -> str:
        """Build a namespaced Redis key for tenant isolation.

        Business namespaces must identify both organization and workspace.
        The infrastructure namespace is reserved for non-business metadata.
        """
        if namespace != "infrastructure" and not re.fullmatch(
            r"org:[0-9a-f]{32}:ws:[0-9a-f]{32}:[a-z][a-z0-9_-]{0,63}", namespace
        ):
            raise ValueError("An explicit workspace cache namespace is required.")
        if not isinstance(key, str) or not 1 <= len(key) <= 512:
            raise ValueError("Cache keys must be bounded non-empty strings.")
        return f"{KEY_PREFIX}:v1:{namespace}:{quote(key, safe='')}"

    @staticmethod
    def _ttl(value: int) -> int:
        if type(value) is not int or not 1 <= value <= DEFAULT_TTL_SECONDS:
            raise ValueError("Cache TTL must be an integer between 1 and 86400 seconds.")
        return value

    async def get(
        self,
        namespace: str,
        key: str,
        *,
        deserialize: bool = True,
    ) -> Any | None:
        """Get a value from Redis.

        Args:
            namespace: Key namespace (e.g. "cache", "lock", "session").
            key: Key within the namespace.
            deserialize: If True, JSON-deserialize the value.
        """
        full_key = self._make_key(namespace, key)
        raw = await self.client.get(full_key)
        if raw is None:
            return None
        if deserialize:
            try:
                if len(raw) > 65536:
                    raise ValueError("Oversized cache value")
                return json.loads(raw, parse_constant=lambda _: _invalid_json_constant())
            except (ValueError, TypeError):
                logger.warning("redis_deserialize_failed")
                return None
        return raw

    async def set(
        self,
        namespace: str,
        key: str,
        value: Any,
        *,
        ttl: int | None = None,
        serialize: bool = True,
    ) -> bool:
        """Set a value in Redis with optional TTL.

        Args:
            namespace: Key namespace.
            key: Key within the namespace.
            value: Value to store (JSON-serializable if serialize=True).
            ttl: Time-to-live in seconds. Defaults to DEFAULT_TTL_SECONDS.
            serialize: If True, JSON-serialize the value.
        """
        full_key = self._make_key(namespace, key)
        payload: str
        if serialize:
            payload = json.dumps(value, allow_nan=False, separators=(",", ":"))
        else:
            if not isinstance(value, str):
                raise TypeError("Raw cache values must be strings.")
            payload = value
        if len(payload.encode("utf-8")) > 65536:
            raise ValueError("Cache values cannot exceed 64 KiB.")
        expiry = self._ttl(ttl if ttl is not None else DEFAULT_TTL_SECONDS)
        result = await self.client.set(full_key, payload, ex=expiry)
        return bool(result)

    async def delete(self, namespace: str, key: str) -> int:
        """Delete a key from Redis. Returns number of keys deleted."""
        full_key = self._make_key(namespace, key)
        result = await self.client.delete(full_key)
        return int(result)

    async def delete_namespace(self, namespace: str) -> int:
        """Delete all keys in a namespace. Returns number of keys deleted."""
        pattern = self._make_key(namespace, "scan").rsplit(":", 1)[0] + ":*"
        count = 0
        batch = []
        async for key in self.client.scan_iter(match=pattern, count=100):
            batch.append(key)
            if len(batch) == 100:
                count += int(await self.client.unlink(*batch))
                batch.clear()
        if batch:
            count += int(await self.client.unlink(*batch))
        return count

    async def exists(self, namespace: str, key: str) -> bool:
        """Return True if the key exists."""
        full_key = self._make_key(namespace, key)
        result = await self.client.exists(full_key)
        return bool(result == 1)

    async def expire(self, namespace: str, key: str, ttl: int) -> bool:
        """Set TTL on an existing key. Returns True if key exists and TTL set."""
        full_key = self._make_key(namespace, key)
        result = await self.client.expire(full_key, self._ttl(ttl))
        return bool(result)

    @asynccontextmanager
    async def distributed_lock(
        self,
        namespace: str,
        key: str,
        *,
        ttl: int = 30,
        retry_delay: float = 0.1,
        max_retries: int = 10,
    ) -> AsyncIterator[bool]:
        """Distributed lock using Redis SET NX with TTL.

        Yields True if the lock was acquired, False otherwise.
        The lock is automatically released (key expires) after TTL seconds.

        Args:
            namespace: Key namespace.
            key: Lock key within the namespace.
            ttl: Lock TTL in seconds (prevents deadlocks from crashes).
            retry_delay: Seconds between retry attempts.
            max_retries: Maximum number of retry attempts.
        """
        if not 1 <= max_retries <= 100 or not 0 < retry_delay <= 5:
            raise ValueError("Invalid lock retry bounds.")
        lock_key = self._make_key(namespace, f"lock:{key}")
        lock = self.client.lock(
            lock_key,
            timeout=self._ttl(ttl),
            sleep=retry_delay,
            blocking_timeout=retry_delay * (max_retries - 1),
            thread_local=False,
        )
        acquired = bool(await lock.acquire(blocking=max_retries > 1))
        try:
            yield acquired
        finally:
            if acquired:
                try:
                    # redis-py's token-checked Lua release cannot delete a
                    # newer owner's lock after this lease has expired.
                    await lock.release()
                except LockNotOwnedError:
                    logger.warning("redis_lock_lease_expired")

    async def increment(
        self,
        namespace: str,
        key: str,
        *,
        amount: int = 1,
        ttl: int | None = None,
    ) -> int:
        """Increment a counter. Returns the new value."""
        full_key = self._make_key(namespace, key)
        if type(amount) is not int:
            raise ValueError("Counter increments must be integers.")
        expiry = self._ttl(ttl if ttl is not None else DEFAULT_TTL_SECONDS)
        new_value = await self.client.execute_command(  # type: ignore[no-untyped-call]
            "EVAL",
            "local n = redis.call('INCRBY', KEYS[1], ARGV[1]); "
            "if redis.call('TTL', KEYS[1]) < 0 then "
            "redis.call('EXPIRE', KEYS[1], ARGV[2]) end; return n",
            1,
            full_key,
            str(amount),
            str(expiry),
        )
        return int(new_value)


def _invalid_json_constant() -> None:
    raise ValueError("Non-finite cache numbers are not accepted.")


@asynccontextmanager
async def redis_lifespan(client: RedisClient) -> AsyncIterator[None]:
    """Lifespan context manager for Redis initialization and cleanup."""
    try:
        await client.initialize()
        yield
    finally:
        await client.close()
