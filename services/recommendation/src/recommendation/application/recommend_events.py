"""RecommendEvents use case (tasks 4.2, 4.4, 4.6, 4.8, 4.10)."""

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime

from recommendation.application.ports import (
    MAX_BOUGHT_TITLES,
    CacheUnavailable,
    Caller,
    ChatModel,
    EmbeddingModel,
    EventIndexStore,
    ExplanationRequest,
    ModelUnavailable,
    OrderHistory,
    OrderHistoryUnavailable,
    RecommendationCache,
    ResultKey,
    SearchCriteria,
)
from recommendation.domain.models import (
    Basis,
    CatalogEvent,
    EventId,
    PreferenceText,
    Recommendation,
    RecommendationList,
    Vector,
)

MAX_HISTORY_EVENTS = 10
MAX_EXPLANATION_LENGTH = 300


def _default_clock() -> datetime:
    return datetime.now(UTC)


def _average_vector(vectors: Sequence[Vector]) -> Vector:
    count = len(vectors)
    dims = len(vectors[0])
    return tuple(sum(v[i] for v in vectors) / count for i in range(dims))


def _alternate(
    first: Sequence[CatalogEvent], second: Sequence[CatalogEvent], limit: int
) -> list[CatalogEvent]:
    """Alternates items from two ranked lists without duplicating events, up to `limit`."""
    result: list[CatalogEvent] = []
    seen: set[EventId] = set()
    max_len = max(len(first), len(second))
    for i in range(max_len):
        for source in (first, second):
            if i < len(source):
                ev = source[i]
                if ev.event_id not in seen:
                    seen.add(ev.event_id)
                    result.append(ev)
                    if len(result) == limit:
                        return result
    return result


class _RequestCache:
    """The cache as one request uses it (CS-03): each call has a time limit, a failure counts as a miss, and
    after the first failure the request makes no more calls. Without a cache, every read is a miss."""

    def __init__(self, cache: RecommendationCache | None, timeout: float) -> None:
        self._cache = cache
        self._timeout = timeout

    async def get_result(self, key: ResultKey) -> RecommendationList | None:
        return await self._call(lambda cache: cache.get_result(key))

    async def put_result(self, key: ResultKey, result: RecommendationList) -> None:
        await self._call(lambda cache: cache.put_result(key, result))

    async def get_embedding(self, model_id: str, text: PreferenceText) -> Vector | None:
        return await self._call(lambda cache: cache.get_embedding(model_id, text))

    async def put_embedding(self, model_id: str, text: PreferenceText, vector: Vector) -> None:
        await self._call(lambda cache: cache.put_embedding(model_id, text, vector))

    async def _call[T](self, operation: Callable[[RecommendationCache], Awaitable[T]]) -> T | None:
        if self._cache is None:
            return None
        try:
            async with asyncio.timeout(self._timeout):
                return await operation(self._cache)
        except (TimeoutError, CacheUnavailable):
            self._cache = None
            return None


class RecommendEvents:
    """Recommends up to 5 upcoming events using purchase history, preference text, or upcoming fallback."""

    def __init__(
        self,
        index_store: EventIndexStore,
        order_history: OrderHistory,
        embedding_model: EmbeddingModel,
        chat_model: ChatModel | None = None,
        cache: RecommendationCache | None = None,
        *,
        clock: Callable[[], datetime] = _default_clock,
        order_history_timeout: float = 2.0,
        embedding_timeout: float = 2.0,
        chat_timeout: float = 4.5,
        cache_timeout: float = 0.2,
    ) -> None:
        self._index_store = index_store
        self._order_history = order_history
        self._embedding_model = embedding_model
        self._chat_model = chat_model
        self._cache = cache
        self._clock = clock
        self._order_history_timeout = order_history_timeout
        self._embedding_timeout = embedding_timeout
        self._chat_timeout = chat_timeout
        self._cache_timeout = cache_timeout

    async def execute(
        self, caller: Caller, preference_text: PreferenceText | str | None = None
    ) -> RecommendationList:
        pref = (
            preference_text
            if isinstance(preference_text, PreferenceText)
            else PreferenceText.parse(preference_text)
        )
        now = self._clock()
        cache = _RequestCache(self._cache, self._cache_timeout)
        snapshot = await self._index_store.current()

        unique_bought_ids: list[EventId] = []
        order_history_failed = False
        try:
            async with asyncio.timeout(self._order_history_timeout):
                raw_bought_ids = await self._order_history.bought_event_ids(caller)
                unique_bought_ids = list(dict.fromkeys(raw_bought_ids))
        except (TimeoutError, OrderHistoryUnavailable):
            order_history_failed = True
            unique_bought_ids = []

        result_key = ResultKey(
            sub=caller.sub,
            bought_event_ids=frozenset(unique_bought_ids),
            preference_text=pref,
            embedding_model_id=self._embedding_model.model_id,
            index_version=snapshot.version,
        )
        if not order_history_failed:
            cached = await cache.get_result(result_key)
            if cached is not None and all(item.event.starts_at > now for item in cached.items):
                return cached

        history_entries = (await snapshot.find(unique_bought_ids))[:MAX_HISTORY_EVENTS]
        criteria = SearchCriteria(
            limit=RecommendationList.MAX_ITEMS,
            now=now,
            excluded_ids=frozenset(unique_bought_ids),
        )

        pref_vector: Vector | None = None
        embedding_failed = False
        if pref is not None:
            pref_vector = await cache.get_embedding(self._embedding_model.model_id, pref)
            if pref_vector is None:
                try:
                    async with asyncio.timeout(self._embedding_timeout):
                        pref_vector = await self._embedding_model.embed_text(pref)
                except (TimeoutError, ModelUnavailable):
                    embedding_failed = True
                else:
                    # Outside the try: a failed write must not discard the vector.
                    await cache.put_embedding(self._embedding_model.model_id, pref, pref_vector)

        has_history = len(history_entries) > 0

        if has_history and pref_vector is not None:
            basis = Basis.HISTORY_AND_PREFERENCES
            history_vec = _average_vector([entry.vector for entry in history_entries])
            hist_events = await snapshot.most_similar(history_vec, criteria)
            pref_events = await snapshot.most_similar(pref_vector, criteria)
            events = _alternate(hist_events, pref_events, RecommendationList.MAX_ITEMS)
        elif has_history:
            basis = Basis.HISTORY
            history_vec = _average_vector([entry.vector for entry in history_entries])
            events = await snapshot.most_similar(history_vec, criteria)
        elif pref_vector is not None:
            basis = Basis.PREFERENCES
            events = await snapshot.most_similar(pref_vector, criteria)
        else:
            basis = Basis.UPCOMING
            events = await snapshot.next_upcoming(criteria)

        explanations: dict[EventId, str] = {}
        chat_failed = False
        if events and self._chat_model is not None and basis is not Basis.UPCOMING:
            bought_titles = tuple(entry.event.title for entry in history_entries[:MAX_BOUGHT_TITLES])
            try:
                async with asyncio.timeout(self._chat_timeout):
                    raw_explanations = await self._chat_model.explain(
                        ExplanationRequest(
                            events=tuple(events),
                            preference_text=pref,
                            bought_titles=bought_titles,
                        )
                    )
                explanations = {
                    event_id: text.strip()
                    for event_id, text in raw_explanations.items()
                    if isinstance(text, str) and 1 <= len(text.strip()) <= MAX_EXPLANATION_LENGTH
                }
            except (TimeoutError, ModelUnavailable):
                chat_failed = True
                explanations = {}

        result = RecommendationList(
            basis=basis,
            items=tuple(Recommendation(event=ev, explanation=explanations.get(ev.event_id)) for ev in events),
        )
        if not order_history_failed and not embedding_failed and not chat_failed:
            await cache.put_result(result_key, result)

        return result
