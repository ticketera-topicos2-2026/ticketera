"""In-memory LRU caches with TTL for recommendation results and preference embeddings (SR-12, CS-08)."""

from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from recommendation.application.ports import ResultKey
from recommendation.domain.models import PreferenceText, RecommendationList, Vector

DEFAULT_RESULT_TTL = timedelta(minutes=30)
DEFAULT_EMBEDDING_TTL = timedelta(hours=24)
DEFAULT_MAX_RESULTS = 1000
DEFAULT_MAX_EMBEDDINGS = 500

# The fields of a ResultKey, with the preference text normalized.
_NormalizedResultKey = tuple[str, frozenset[str], str | None, str, int]


def _default_clock() -> datetime:
    return datetime.now(UTC)


def _normalize_text(text: PreferenceText | None) -> str | None:
    return text.value.casefold() if text is not None else None


@dataclass(frozen=True)
class _CacheEntry[V]:
    value: V
    expires_at: datetime


class _TTLLRUCache[K, V]:
    """Bounded in-memory LRU cache with per-entry expiration."""

    def __init__(self, max_size: int, ttl: timedelta, clock: Callable[[], datetime]) -> None:
        self._max_size = max_size
        self._ttl = ttl
        self._clock = clock
        self._entries: OrderedDict[K, _CacheEntry[V]] = OrderedDict()

    def get(self, key: K) -> V | None:
        entry = self._entries.get(key)
        if entry is None:
            return None
        if self._clock() >= entry.expires_at:
            del self._entries[key]
            return None
        self._entries.move_to_end(key)
        return entry.value

    def put(self, key: K, value: V) -> None:
        expires_at = self._clock() + self._ttl
        if key in self._entries:
            self._entries.move_to_end(key)
        self._entries[key] = _CacheEntry(value=value, expires_at=expires_at)
        while len(self._entries) > self._max_size:
            self._entries.popitem(last=False)


class InMemoryRecommendationCache:
    """Process-memory implementation of RecommendationCache (SR-12). It never raises CacheUnavailable."""

    def __init__(
        self,
        *,
        clock: Callable[[], datetime] = _default_clock,
        max_results: int = DEFAULT_MAX_RESULTS,
        max_embeddings: int = DEFAULT_MAX_EMBEDDINGS,
        result_ttl: timedelta = DEFAULT_RESULT_TTL,
        embedding_ttl: timedelta = DEFAULT_EMBEDDING_TTL,
    ) -> None:
        self._results: _TTLLRUCache[_NormalizedResultKey, RecommendationList] = _TTLLRUCache(
            max_results, result_ttl, clock
        )
        self._embeddings: _TTLLRUCache[tuple[str, str], Vector] = _TTLLRUCache(
            max_embeddings, embedding_ttl, clock
        )

    async def get_result(self, key: ResultKey) -> RecommendationList | None:
        return self._results.get(self._result_key(key))

    async def put_result(self, key: ResultKey, result: RecommendationList) -> None:
        self._results.put(self._result_key(key), result)

    async def get_embedding(self, model_id: str, text: PreferenceText) -> Vector | None:
        return self._embeddings.get((model_id, text.value.casefold()))

    async def put_embedding(self, model_id: str, text: PreferenceText, vector: Vector) -> None:
        self._embeddings.put((model_id, text.value.casefold()), vector)

    @staticmethod
    def _result_key(key: ResultKey) -> _NormalizedResultKey:
        return (
            key.sub,
            frozenset(str(eid) for eid in key.bought_event_ids),
            _normalize_text(key.preference_text),
            key.embedding_model_id,
            key.index_version,
        )
