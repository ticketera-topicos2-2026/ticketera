"""RedisRecommendationCache: the cache in Redis, which keeps its content when the service restarts (CS-01).

Keys are hashes, so they show neither who asked nor what for. Every value is validated when it is read: one
that cannot be read counts as a miss, and the next write replaces it. Results are JSON and vectors are
little-endian float32 (CS-06; design, Port, Keys and Values).

The password is part of the URL, so no error message here carries the URL or the message of the client.
"""

import hashlib
import json
import math
import struct
from datetime import timedelta

from pydantic import TypeAdapter
from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from redis.exceptions import RedisError

from recommendation.application.ports import CacheUnavailable, ResultKey
from recommendation.domain.exceptions import DomainError
from recommendation.domain.models import PreferenceText, RecommendationList, Vector
from recommendation.infrastructure.cache import DEFAULT_EMBEDDING_TTL, DEFAULT_RESULT_TTL

# v1 is the version of the format: a change to a key or to a value must raise it.
KEY_PREFIX = "recommendation:v1"

FLOAT32_BYTES = 4

_result_json: TypeAdapter[RecommendationList] = TypeAdapter(RecommendationList)


class RedisRecommendationCache:
    """Redis implementation of RecommendationCache. It connects on first use, never retries (CS-04) and
    reports every failure as CacheUnavailable; the use case limits the time of each call (CS-03). When a call
    is cancelled, the client closes its connection, so a late answer never reaches another request."""

    def __init__(self, url: str, *, key_prefix: str = KEY_PREFIX) -> None:
        self._key_prefix = key_prefix
        try:
            # Explicit, because Redis() retries 10 times by default, for about 3 seconds in all.
            self._redis: Redis = Redis.from_url(url, retry=Retry(NoBackoff(), 0))
        except ValueError:
            # Without the original error, which can show a part of the password.
            raise ValueError("REDIS_URL is not a valid Redis URL") from None

    async def aclose(self) -> None:
        """Closes the connections."""
        await self._redis.aclose()

    async def get_result(self, key: ResultKey) -> RecommendationList | None:
        value = await self._read(self._result_key(key))
        return _parse_result(value) if value is not None else None

    async def put_result(self, key: ResultKey, result: RecommendationList) -> None:
        await self._write(self._result_key(key), _result_json.dump_json(result), DEFAULT_RESULT_TTL)

    async def get_embedding(self, model_id: str, text: PreferenceText) -> Vector | None:
        value = await self._read(self._embedding_key(model_id, text))
        return _parse_vector(value) if value is not None else None

    async def put_embedding(self, model_id: str, text: PreferenceText, vector: Vector) -> None:
        value = struct.pack(f"<{len(vector)}f", *vector)
        await self._write(self._embedding_key(model_id, text), value, DEFAULT_EMBEDDING_TTL)

    async def _read(self, name: str) -> bytes | None:
        try:
            value = await self._redis.get(name)
        except RedisError as error:
            raise _unavailable(error) from error
        # The client answers bytes unless it is told to decode them; its type allows both.
        return value if isinstance(value, bytes) else None

    async def _write(self, name: str, value: bytes, ttl: timedelta) -> None:
        try:
            await self._redis.set(name, value, ex=ttl)
        except RedisError as error:
            raise _unavailable(error) from error

    def _result_key(self, key: ResultKey) -> str:
        text = _normalize(key.preference_text) if key.preference_text is not None else None
        digest = _hash(key.sub, sorted(key.bought_event_ids), text, key.embedding_model_id, key.index_version)
        return f"{self._key_prefix}:result:{digest}"

    def _embedding_key(self, model_id: str, text: PreferenceText) -> str:
        return f"{self._key_prefix}:embedding:{_hash(model_id, _normalize(text))}"


def _unavailable(error: RedisError) -> CacheUnavailable:
    return CacheUnavailable(f"Redis failed: {type(error).__name__}")


def _normalize(text: PreferenceText) -> str:
    return text.value.casefold()


def _hash(*fields: object) -> str:
    """Over a JSON array, so two different sets of fields never give the same input."""
    return hashlib.sha256(json.dumps(fields).encode()).hexdigest()


def _parse_result(value: bytes) -> RecommendationList | None:
    try:
        return _result_json.validate_json(value)
    except (ValueError, DomainError):
        return None


def _parse_vector(value: bytes) -> Vector | None:
    if not value or len(value) % FLOAT32_BYTES != 0:
        return None
    vector: Vector = struct.unpack(f"<{len(value) // FLOAT32_BYTES}f", value)
    return vector if all(map(math.isfinite, vector)) else None
