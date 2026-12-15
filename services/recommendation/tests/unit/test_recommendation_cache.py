"""Unit tests for InMemoryRecommendationCache and cache integration in RecommendEvents (task 4.9, TDD).

What every cache must do is in tests/contract/test_recommendation_cache.py, and a cache that fails, in
test_recommend_without_cache.py (e2-cache-strategy).
"""

from datetime import datetime, timedelta

import pytest

from recommendation.application.ports import Caller, IndexEntry, ResultKey
from recommendation.domain.models import Basis, EventId, PreferenceText, Recommendation, RecommendationList
from recommendation.infrastructure.fakes.behavior import FakeBehavior
from recommendation.infrastructure.fakes.chat import ChatMode, FakeChatModel
from recommendation.infrastructure.fakes.embedding import KeywordEmbeddingModel
from recommendation.infrastructure.fakes.index_store import InMemoryEventIndexStore
from recommendation.infrastructure.fakes.order_history import FakeOrderHistory
from tests.builders import STARTS_AT, catalog_event

pytestmark = pytest.mark.anyio


class FakeClock:
    def __init__(self, initial: datetime | None = None) -> None:
        self.now = initial or (STARTS_AT - timedelta(days=2))

    def __call__(self) -> datetime:
        return self.now

    def advance(self, delta: timedelta) -> None:
        self.now = self.now + delta


def _caller(sub: str = "usr-1") -> Caller:
    return Caller(sub=sub, authorization="Bearer tok", correlation_id="corr-1")


def _result_key(sub: str) -> ResultKey:
    return ResultKey(
        sub=sub,
        bought_event_ids=frozenset(),
        preference_text=None,
        embedding_model_id="m1",
        index_version=1,
    )


class OtherEmbeddingModel(KeywordEmbeddingModel):
    """The same vectors under another model id, as after adding GEMINI_API_KEY."""

    @property
    def model_id(self) -> str:
        return "other-embedding-model"


async def _publish(store: InMemoryEventIndexStore, emb: KeywordEmbeddingModel, events: list[object]) -> None:
    from recommendation.domain.models import CatalogEvent

    evs = [e for e in events if isinstance(e, CatalogEvent)]
    vecs = await emb.embed_events(evs)
    await store.publish([IndexEntry(event=e, vector=v, listed=True) for e, v in zip(evs, vecs, strict=True)])


async def test_cache_lru_eviction_and_ttls() -> None:
    """Design (Cache, SR-12):
    1000 result entries (30m TTL) and 500 embedding entries (24h TTL), LRU eviction.
    """
    from recommendation.infrastructure.cache import InMemoryRecommendationCache

    clock = FakeClock()
    cache = InMemoryRecommendationCache(clock=clock, max_results=2, max_embeddings=2)

    ev1 = catalog_event("e1")
    r1 = RecommendationList(basis=Basis.UPCOMING, items=(Recommendation(event=ev1),))
    k1 = _result_key("u1")
    k2 = _result_key("u2")
    k3 = _result_key("u3")

    await cache.put_result(k1, r1)
    await cache.put_result(k2, r1)
    assert await cache.get_result(k1) == r1  # k1 becomes most recently used; k2 is LRU
    await cache.put_result(k3, r1)  # evicts k2
    assert await cache.get_result(k2) is None
    assert await cache.get_result(k1) == r1

    # Result expires after 30 minutes
    clock.advance(timedelta(minutes=30, seconds=1))
    assert await cache.get_result(k1) is None

    # Embedding LRU and 24-hour TTL
    p1 = PreferenceText("rock")
    p2 = PreferenceText("jazz")
    p3 = PreferenceText("teatro")
    await cache.put_embedding("m1", p1, (1.0,))
    await cache.put_embedding("m1", p2, (2.0,))
    assert await cache.get_embedding("m1", p1) == (1.0,)  # p1 becomes MRU; p2 is LRU
    await cache.put_embedding("m1", p3, (3.0,))  # evicts p2
    assert await cache.get_embedding("m1", p2) is None
    assert await cache.get_embedding("m1", p1) == (1.0,)

    clock.advance(timedelta(hours=24, seconds=1))
    assert await cache.get_embedding("m1", p1) is None


async def test_cache_hit_new_version_expiration_and_two_clients() -> None:
    """Req: Repeated requests reuse the cached result.
    Scenarios: Cache hit; New index version; Expired result; Two CLIENTs at the same time.
    """
    from recommendation.application.recommend_events import RecommendEvents
    from recommendation.infrastructure.cache import InMemoryRecommendationCache

    clock = FakeClock()
    store = InMemoryEventIndexStore()
    emb = KeywordEmbeddingModel()
    chat = FakeChatModel()
    cache = InMemoryRecommendationCache(clock=clock)
    await _publish(store, emb, [catalog_event("evt-1")])

    uc = RecommendEvents(store, FakeOrderHistory({}), emb, chat, cache, clock=clock)

    # First call -> miss, calls chat
    res1 = await uc.execute(_caller("u1"), preference_text="rock")
    assert len(chat.requests) == 1

    # Cache hit -> same sub, text, version -> no new chat call
    res2 = await uc.execute(_caller("u1"), preference_text="  Rock  ")
    assert res2 == res1
    assert len(chat.requests) == 1

    # Two CLIENTs at the same time -> different sub -> cache miss
    await uc.execute(_caller("u2"), preference_text="rock")
    assert len(chat.requests) == 2

    # New index version -> miss
    await _publish(store, emb, [catalog_event("evt-1"), catalog_event("evt-2")])
    await uc.execute(_caller("u1"), preference_text="rock")
    assert len(chat.requests) == 3

    # Expired result after 30 minutes -> miss
    clock.advance(timedelta(minutes=31))
    await uc.execute(_caller("u1"), preference_text="rock")
    assert len(chat.requests) == 4


async def test_embedding_model_changed() -> None:
    """Req: Repeated requests reuse the cached result - Scenario: Embedding model changed (CS-05).
    Each model numbers the versions of its index from the start, so both indexes have the same version.
    """
    from recommendation.application.recommend_events import RecommendEvents
    from recommendation.infrastructure.cache import InMemoryRecommendationCache

    clock = FakeClock()
    cache = InMemoryRecommendationCache(clock=clock)
    chat = FakeChatModel()
    old_model, new_model = KeywordEmbeddingModel(), OtherEmbeddingModel()
    old_index, new_index = InMemoryEventIndexStore(), InMemoryEventIndexStore()
    await _publish(old_index, old_model, [catalog_event("evt-1")])
    await _publish(new_index, new_model, [catalog_event("evt-1")])
    assert (await old_index.current()).version == (await new_index.current()).version

    before = RecommendEvents(old_index, FakeOrderHistory({}), old_model, chat, cache, clock=clock)
    after = RecommendEvents(new_index, FakeOrderHistory({}), new_model, chat, cache, clock=clock)
    await before.execute(_caller("u1"), preference_text="rock")
    await after.execute(_caller("u1"), preference_text="rock")

    assert new_model.requests[-1] == ("rock",)
    assert len(chat.requests) == 2


async def test_event_bought_after_cached_result_invalidates_cache() -> None:
    """Req: Past and already bought events are never recommended.
    Scenario: Event bought after a cached result.
    """
    from recommendation.application.recommend_events import RecommendEvents
    from recommendation.infrastructure.cache import InMemoryRecommendationCache

    clock = FakeClock()
    store = InMemoryEventIndexStore()
    emb = KeywordEmbeddingModel()
    orders = FakeOrderHistory({"u1": []})
    cache = InMemoryRecommendationCache(clock=clock)
    await _publish(store, emb, [catalog_event("evt-1"), catalog_event("evt-2")])

    uc = RecommendEvents(store, orders, emb, FakeChatModel(), cache, clock=clock)
    res1 = await uc.execute(_caller("u1"))
    assert [i.event.event_id for i in res1.items] == [EventId("evt-1"), EventId("evt-2")]

    # User buys evt-1
    orders.orders["u1"] = [EventId("evt-1")]
    res2 = await uc.execute(_caller("u1"))
    assert [i.event.event_id for i in res2.items] == [EventId("evt-2")]


async def test_chat_model_failure_is_not_cached_and_recovers_when_available() -> None:
    """Req: Recommendations work without the chat model - Scenario: Chat model available again."""
    from recommendation.application.recommend_events import RecommendEvents
    from recommendation.infrastructure.cache import InMemoryRecommendationCache

    clock = FakeClock()
    store = InMemoryEventIndexStore()
    emb = KeywordEmbeddingModel()
    chat = FakeChatModel(mode=ChatMode.FAIL)
    cache = InMemoryRecommendationCache(clock=clock)
    await _publish(store, emb, [catalog_event("evt-1")])

    uc = RecommendEvents(store, FakeOrderHistory({}), emb, chat, cache, clock=clock)
    res1 = await uc.execute(_caller("u1"), preference_text="rock")
    assert res1.items[0].explanation is None

    # Chat recovers -> must NOT serve un-explained cached result
    chat.mode = ChatMode.EXPLAIN_ALL
    res2 = await uc.execute(_caller("u1"), preference_text="rock")
    assert res2.items[0].explanation is not None


async def test_embedding_already_cached_works_when_embedding_model_fails() -> None:
    """Req: Recommendations work when the preference text cannot be embedded.
    Scenario: Embedding already cached.
    """
    from recommendation.application.recommend_events import RecommendEvents
    from recommendation.infrastructure.cache import InMemoryRecommendationCache

    clock = FakeClock()
    store = InMemoryEventIndexStore()
    emb = KeywordEmbeddingModel()
    cache = InMemoryRecommendationCache(clock=clock)
    await _publish(store, emb, [catalog_event("evt-1", title="Rock", event_type="CONCERT")])

    uc = RecommendEvents(store, FakeOrderHistory({}), emb, FakeChatModel(), cache, clock=clock)
    await uc.execute(_caller("u1"), preference_text="rock")

    # Embedding fails on second user, but embedding for "rock" is cached -> PREFERENCES still works!
    emb.mode = FakeBehavior.FAIL
    res = await uc.execute(_caller("u2"), preference_text="rock")
    assert res.basis is Basis.PREFERENCES
    assert [i.event.event_id for i in res.items] == [EventId("evt-1")]


async def test_degraded_sales_or_embedding_results_are_never_cached() -> None:
    """Design (Cache, SR-12): No result is stored when sales or embedding failed."""
    from recommendation.application.recommend_events import RecommendEvents
    from recommendation.infrastructure.cache import InMemoryRecommendationCache

    clock = FakeClock()
    store = InMemoryEventIndexStore()
    emb = KeywordEmbeddingModel()
    orders = FakeOrderHistory({"u1": [EventId("evt-1")]}, mode=FakeBehavior.FAIL)
    cache = InMemoryRecommendationCache(clock=clock)
    await _publish(store, emb, [catalog_event("evt-1"), catalog_event("evt-2")])

    uc = RecommendEvents(store, orders, emb, FakeChatModel(), cache, clock=clock)
    res1 = await uc.execute(_caller("u1"), preference_text="rock")
    assert [i.event.event_id for i in res1.items] == [EventId("evt-1"), EventId("evt-2")]

    # Even if u1 had empty orders when sales failed, when sales recovers it must recompute.
    orders.orders["u1"] = []
    orders.mode = FakeBehavior.ANSWER
    chat_before = len(uc._chat_model.requests)  # type: ignore[union-attr]
    await uc.execute(_caller("u1"), preference_text="rock")
    assert len(uc._chat_model.requests) == chat_before + 1  # type: ignore[union-attr]


async def test_cached_result_with_started_event_is_discarded() -> None:
    """Design (Cache, SR-12): A cached result with an event that has started is discarded."""
    from recommendation.application.recommend_events import RecommendEvents
    from recommendation.infrastructure.cache import InMemoryRecommendationCache

    clock = FakeClock(STARTS_AT - timedelta(minutes=10))
    store = InMemoryEventIndexStore()
    emb = KeywordEmbeddingModel()
    cache = InMemoryRecommendationCache(clock=clock)
    ev1 = catalog_event("evt-1", starts_at=STARTS_AT)
    ev2 = catalog_event("evt-2", starts_at=STARTS_AT + timedelta(hours=2))
    await _publish(store, emb, [ev1, ev2])

    uc = RecommendEvents(store, FakeOrderHistory({}), emb, FakeChatModel(), cache, clock=clock)
    res1 = await uc.execute(_caller("u1"))
    assert [i.event.event_id for i in res1.items] == [EventId("evt-1"), EventId("evt-2")]

    # Advance clock past evt-1's starts_at (within 30-min TTL)
    clock.advance(timedelta(minutes=15))
    res2 = await uc.execute(_caller("u1"))
    assert [i.event.event_id for i in res2.items] == [EventId("evt-2")]
