"""Unit tests of RecommendEvents with a cache that fails or never answers (e2-cache-strategy, task 1.2; CS-02,
CS-03).

Every request here has orders and a preference text, so with a healthy cache it makes the four calls of
CACHE_CALLS, in that order.
"""

import asyncio
import time
from datetime import timedelta
from typing import TYPE_CHECKING

import pytest

from recommendation.application.ports import Caller, IndexEntry, ResultKey
from recommendation.domain.models import Basis, EventId, PreferenceText, RecommendationList, Vector
from recommendation.infrastructure.fakes.behavior import FakeBehavior, wait_forever
from recommendation.infrastructure.fakes.chat import ChatMode, FakeChatModel
from recommendation.infrastructure.fakes.embedding import KeywordEmbeddingModel
from recommendation.infrastructure.fakes.index_store import InMemoryEventIndexStore
from recommendation.infrastructure.fakes.order_history import FakeOrderHistory
from tests.builders import STARTS_AT, catalog_event

if TYPE_CHECKING:
    from recommendation.application.ports import RecommendationCache
    from recommendation.application.recommend_events import RecommendEvents

pytestmark = pytest.mark.anyio

CALLER = Caller(sub="usr-1", authorization="Bearer tok", correlation_id="corr-1")
NOW = STARTS_AT - timedelta(days=2)
TEXT = "comedia"
CACHE_CALLS = ("get_result", "get_embedding", "put_embedding", "put_result")

# The time a CLIENT waits at most (Req Recommendations are answered within 10 seconds). It also ends a test
# whose use case waits for the cache without a limit.
RESPONSE_LIMIT = 10.0

both_failures = pytest.mark.parametrize("mode", [FakeBehavior.FAIL, FakeBehavior.NEVER_ANSWER])


class FaultyCache:
    """An in-memory cache whose methods named in `faulty` fail or never answer, according to `mode`. It
    records every call; `mode` stays mutable, like in the other fakes."""

    def __init__(self, mode: FakeBehavior, *, faulty: tuple[str, ...] = CACHE_CALLS) -> None:
        from recommendation.infrastructure.cache import InMemoryRecommendationCache

        self.mode = mode
        self.calls: list[str] = []
        self._faulty = faulty
        self._cache = InMemoryRecommendationCache(clock=lambda: NOW)

    async def get_result(self, key: ResultKey) -> RecommendationList | None:
        await self._answer("get_result")
        return await self._cache.get_result(key)

    async def put_result(self, key: ResultKey, result: RecommendationList) -> None:
        await self._answer("put_result")
        await self._cache.put_result(key, result)

    async def get_embedding(self, model_id: str, text: PreferenceText) -> Vector | None:
        await self._answer("get_embedding")
        return await self._cache.get_embedding(model_id, text)

    async def put_embedding(self, model_id: str, text: PreferenceText, vector: Vector) -> None:
        await self._answer("put_embedding")
        await self._cache.put_embedding(model_id, text, vector)

    async def _answer(self, method: str) -> None:
        from recommendation.application.ports import CacheUnavailable

        self.calls.append(method)
        if method not in self._faulty:
            return
        if self.mode is FakeBehavior.FAIL:
            raise CacheUnavailable("the fake cache is set to fail")
        if self.mode is FakeBehavior.NEVER_ANSWER:
            await wait_forever()


class Service:
    """The use case with its fakes: a bought rock concert, and a rock and a comedy event to recommend."""

    def __init__(self) -> None:
        self.index_store = InMemoryEventIndexStore()
        self.orders = FakeOrderHistory({CALLER.sub: [EventId("evt-bought")]})
        self.embedding_model = KeywordEmbeddingModel()
        self.chat_model = FakeChatModel()

    async def publish_events(self) -> None:
        events = [
            catalog_event("evt-bought", title="Rock en vivo"),
            catalog_event("evt-rock", title="Festival de rock"),
            catalog_event(
                "evt-comedy", title="Stand-up", event_type="THEATER", description="Comedia y humor"
            ),
        ]
        vectors = await self.embedding_model.embed_events(events)
        await self.index_store.publish(
            [IndexEntry(event=event, vector=vector) for event, vector in zip(events, vectors, strict=True)]
        )
        self.embedding_model.requests.clear()

    def with_cache(self, cache: "RecommendationCache | None") -> "RecommendEvents":
        """The use case with its production time limits."""
        from recommendation.application.recommend_events import RecommendEvents

        return RecommendEvents(
            self.index_store, self.orders, self.embedding_model, self.chat_model, cache, clock=lambda: NOW
        )


@pytest.fixture
async def service() -> Service:
    service = Service()
    await service.publish_events()
    return service


async def test_cache_stopped(service: Service) -> None:
    """Req Recommendations work without the cache - Scenario: Cache stopped. The CLIENT gets the events and
    explanations computed for the request, after a single failed call to the cache."""
    cache = FaultyCache(FakeBehavior.FAIL)

    result = await service.with_cache(cache).execute(CALLER, TEXT)

    assert result.basis is Basis.HISTORY_AND_PREFERENCES
    assert [item.event.event_id for item in result.items] == ["evt-rock", "evt-comedy"]
    assert all(item.explanation is not None for item in result.items)
    assert cache.calls == ["get_result"]


async def test_cache_hung_while_nothing_else_answers(service: Service) -> None:
    """Req Recommendations work without the cache - Scenario: Cache hung. With the production time limits, the
    CLIENT gets an answer within 10 seconds although the cache, sales and the models never answer."""
    cache = FaultyCache(FakeBehavior.NEVER_ANSWER)
    service.orders.mode = FakeBehavior.NEVER_ANSWER
    service.embedding_model.mode = FakeBehavior.NEVER_ANSWER
    service.chat_model.mode = ChatMode.NEVER_ANSWER

    async with asyncio.timeout(RESPONSE_LIMIT):
        result = await service.with_cache(cache).execute(CALLER, TEXT)

    assert result.basis is Basis.UPCOMING
    assert len(result.items) == 3
    # Without the orders no result can be cached, so the first call is the one that reads the embedding.
    assert cache.calls == ["get_embedding"]


async def test_hung_cache_costs_a_fraction_of_a_second(service: Service) -> None:
    """CS-03: a call to the cache is limited to 0.2 seconds, so a hung cache hardly delays a request whose
    other calls answer at once."""
    use_case = service.with_cache(FaultyCache(FakeBehavior.NEVER_ANSWER))

    started = time.monotonic()
    async with asyncio.timeout(RESPONSE_LIMIT):
        await use_case.execute(CALLER, TEXT)

    assert time.monotonic() - started < 1.0


@both_failures
@pytest.mark.parametrize("failing_call", CACHE_CALLS)
async def test_failed_call_is_the_last_one_and_never_changes_the_response(
    service: Service, failing_call: str, mode: FakeBehavior
) -> None:
    """Req Recommendations work without the cache: whichever call fails, read or write, the response is the
    one of a request without a cache, and the request makes no more calls to the cache (CS-03). A failed write
    of the embedding keeps the vector already computed, so the basis still counts the preference text."""
    expected = await service.with_cache(None).execute(CALLER, TEXT)
    cache = FaultyCache(mode, faulty=(failing_call,))

    async with asyncio.timeout(RESPONSE_LIMIT):
        result = await service.with_cache(cache).execute(CALLER, TEXT)

    assert result.basis is Basis.HISTORY_AND_PREFERENCES
    assert result == expected
    assert cache.calls == list(CACHE_CALLS[: CACHE_CALLS.index(failing_call) + 1])


@both_failures
async def test_next_request_uses_the_cache_again(service: Service, mode: FakeBehavior) -> None:
    """Req Recommendations work without the cache, design (Degraded Mode): a failure lasts one request. Once
    the cache answers, the next request writes its result, and the one after it is a hit without any model."""
    cache = FaultyCache(mode)
    use_case = service.with_cache(cache)
    async with asyncio.timeout(RESPONSE_LIMIT):
        await use_case.execute(CALLER, TEXT)

    cache.mode = FakeBehavior.ANSWER
    cache.calls.clear()
    computed = await use_case.execute(CALLER, TEXT)
    assert cache.calls == list(CACHE_CALLS)

    service.embedding_model.requests.clear()
    service.chat_model.requests.clear()
    repeated = await use_case.execute(CALLER, TEXT)
    assert repeated == computed
    assert service.embedding_model.requests == []
    assert service.chat_model.requests == []
