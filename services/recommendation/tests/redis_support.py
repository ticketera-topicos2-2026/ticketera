"""The Redis of the tests marked with `redis` (e2-cache-strategy; design, Test Strategy).

It can be the Redis of a running system, so a test writes only under a random key prefix, deletes only its own
keys and never flushes the server. The URL holds the password: it lives in RedisServer, whose repr hides it,
because pytest prints the arguments of a failing test.
"""

import os
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Self
from urllib.parse import urlsplit

import redis
from redis.asyncio import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry

if TYPE_CHECKING:
    from recommendation.infrastructure.redis_cache import RedisRecommendationCache

# `recommendation` waits only for the container to start (CS-07), so Redis may need a moment to answer.
READY_LIMIT_SECONDS = 5.0


@dataclass(frozen=True)
class RedisServer:
    """Where a Redis listens, and its password."""

    host: str
    port: int
    password: str = field(repr=False)

    @classmethod
    def from_environment(cls) -> Self | None:
        """The server of REDIS_URL, or None when the variable is not set."""
        url = os.environ.get("REDIS_URL", "").strip()
        if not url:
            return None
        parts = urlsplit(url)
        return cls(host=parts.hostname or "", port=parts.port or 6379, password=parts.password or "")

    @property
    def url(self) -> str:
        return f"redis://:{self.password}@{self.host}:{self.port}/0"

    def answers_in_time(self) -> bool:
        """Whether it answers a ping within READY_LIMIT_SECONDS."""
        deadline = time.monotonic() + READY_LIMIT_SECONDS
        while time.monotonic() < deadline:
            with redis.Redis.from_url(
                self.url, socket_timeout=1, socket_connect_timeout=1, retry=Retry(NoBackoff(), 0)
            ) as client:
                try:
                    return bool(client.ping())
                except redis.RedisError:
                    time.sleep(0.1)
        return False


class RedisSpace:
    """A part of the server that belongs to one test: every key starts with a random prefix."""

    def __init__(self, server: RedisServer) -> None:
        self.server = server
        self.prefix = f"test:{uuid.uuid4().hex}"
        self.client: Redis = Redis.from_url(server.url)
        self._caches: list[RedisRecommendationCache] = []

    def open_cache(self, server: RedisServer | None = None) -> "RedisRecommendationCache":
        """A cache of its own on the keys of this space, as each start of the service opens one. `server`
        replaces the address, to reach Redis through a proxy."""
        from recommendation.infrastructure.redis_cache import RedisRecommendationCache

        cache = RedisRecommendationCache((server or self.server).url, key_prefix=self.prefix)
        self._caches.append(cache)
        return cache

    async def keys(self) -> list[str]:
        return sorted([key.decode() async for key in self.client.scan_iter(match=f"{self.prefix}:*")])

    async def only_key(self) -> str:
        [key] = await self.keys()
        return key

    async def value(self, key: str) -> bytes:
        stored = await self.client.get(key)
        assert isinstance(stored, bytes)
        return stored

    async def close(self) -> None:
        for cache in self._caches:
            await cache.aclose()
        if keys := await self.keys():
            await self.client.delete(*keys)
        await self.client.aclose()


@asynccontextmanager
async def redis_space() -> AsyncIterator[RedisSpace]:
    server = RedisServer.from_environment()
    assert server is not None, "only tests marked with redis can use this"
    space = RedisSpace(server)
    try:
        yield space
    finally:
        await space.close()
