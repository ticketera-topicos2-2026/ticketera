"""Contract tests of the RecommendationCache port, shared by every cache (design, Test Strategy; CS-02,
CS-05).

The suite never names a concrete cache: the `cache` fixture opens one, empty, per test. It runs against the
in-memory cache and against Redis, which needs REDIS_URL (tests/redis_support.py).

The contract it fixes:
- A key that was never written is a miss, and a later write replaces the earlier value.
- Every field of a result's key counts: changing one of them is a miss. The order of the bought events and
  the case of the preference text do not count.
- A result comes back equal, field by field. Vectors are compared approximately, since a cache may keep them
  as float32 (CS-06).
"""

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

import pytest

from recommendation.domain.models import Basis, EventId, PreferenceText, Recommendation, RecommendationList
from tests.builders import catalog_event
from tests.redis_support import redis_space

if TYPE_CHECKING:
    from recommendation.application.ports import RecommendationCache, ResultKey

pytestmark = pytest.mark.anyio

MODEL_ID = "keyword-embedding-v1"
TEXT = PreferenceText("rock nacional")
VECTOR = (0.6, 0.8, -0.1)
RESULT = RecommendationList(
    basis=Basis.HISTORY_AND_PREFERENCES,
    items=(
        Recommendation(
            event=catalog_event(
                "evt-1",
                title="Festival de Jazz «Otoño»",
                event_type="FESTIVAL",
                description="Tres noches de jazz en el río.\nCon invitados.",
                participants=("Cuarteto Sur", "Ana Pérez"),
                starts_at=datetime(2027, 4, 2, 20, 30, tzinfo=timezone(timedelta(hours=-3))),
            ),
            explanation="Te puede interesar «Festival de Jazz».",
        ),
        Recommendation(event=catalog_event("evt-2"), explanation=None),
    ),
)

CacheOpener = Callable[[], AbstractAsyncContextManager["RecommendationCache"]]


@asynccontextmanager
async def _in_memory() -> AsyncIterator["RecommendationCache"]:
    from recommendation.infrastructure.cache import InMemoryRecommendationCache

    yield InMemoryRecommendationCache()


@asynccontextmanager
async def _redis() -> AsyncIterator["RecommendationCache"]:
    async with redis_space() as space:
        yield space.open_cache()


@pytest.fixture(
    params=[
        pytest.param(_in_memory, id="memory"),
        pytest.param(_redis, id="redis", marks=pytest.mark.redis),
    ]
)
async def cache(request: pytest.FixtureRequest) -> AsyncIterator["RecommendationCache"]:
    open_cache: CacheOpener = request.param
    async with open_cache() as opened:
        yield opened


def _key() -> "ResultKey":
    from recommendation.application.ports import ResultKey

    return ResultKey(
        sub="usr-1",
        bought_event_ids=frozenset({EventId("evt-8"), EventId("evt-9")}),
        preference_text=TEXT,
        embedding_model_id=MODEL_ID,
        index_version=3,
    )


# Results


async def test_unknown_result_is_a_miss(cache: "RecommendationCache") -> None:
    """Design, Port, Keys and Values: a result that was never written is a miss."""
    assert await cache.get_result(_key()) is None


async def test_written_result_comes_back_equal(cache: "RecommendationCache") -> None:
    """Req Repeated requests reuse the cached result - Scenario: Cache hit, at cache level: the result read is
    equal to the one written, with every field of its events and its missing explanations."""
    await cache.put_result(_key(), RESULT)

    assert await cache.get_result(_key()) == RESULT


async def test_empty_result_is_a_hit(cache: "RecommendationCache") -> None:
    """Req Repeated requests reuse the cached result - Scenario: Cache hit, at cache level: a list without
    recommendations is a result too, not a miss."""
    empty = RecommendationList(basis=Basis.UPCOMING, items=())
    await cache.put_result(_key(), empty)

    assert await cache.get_result(_key()) == empty


async def test_later_result_replaces_the_earlier_one(cache: "RecommendationCache") -> None:
    """Design, Port, Keys and Values: writing a key again replaces its value."""
    later = replace(RESULT, basis=Basis.PREFERENCES)
    await cache.put_result(_key(), RESULT)
    await cache.put_result(_key(), later)

    assert await cache.get_result(_key()) == later


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"sub": "usr-2"}, id="sub"),
        pytest.param({"bought_event_ids": frozenset({EventId("evt-8")})}, id="bought_event_ids"),
        # One id that looks like the two of the key: fields are never joined in an ambiguous way.
        pytest.param({"bought_event_ids": frozenset({EventId("evt-8,evt-9")})}, id="joined_event_ids"),
        pytest.param({"preference_text": PreferenceText("jazz")}, id="preference_text"),
        pytest.param({"preference_text": None}, id="no_preference_text"),
        pytest.param({"embedding_model_id": "gemini-embedding-2@768"}, id="embedding_model_id"),
        pytest.param({"index_version": 4}, id="index_version"),
    ],
)
async def test_every_field_of_the_key_counts(cache: "RecommendationCache", change: dict[str, Any]) -> None:
    """Req Repeated requests reuse the cached result, at cache level: a request with other orders, preference
    text, embedding model or index version, or from another CLIENT, never gets this result (CS-05)."""
    await cache.put_result(_key(), RESULT)

    assert await cache.get_result(replace(_key(), **change)) is None


async def test_order_of_the_bought_events_does_not_count(cache: "RecommendationCache") -> None:
    """Design, Port, Keys and Values: the bought event ids of a key are sorted, so the same orders always give
    the same key."""
    event_ids = [EventId(f"evt-{number}") for number in range(20)]
    await cache.put_result(replace(_key(), bought_event_ids=frozenset(event_ids)), RESULT)

    same_orders = replace(_key(), bought_event_ids=frozenset(reversed(event_ids)))
    assert await cache.get_result(same_orders) == RESULT


async def test_case_of_the_preference_text_does_not_count_for_a_result(cache: "RecommendationCache") -> None:
    """Design, Port, Keys and Values: the key of a result holds the normalized text."""
    await cache.put_result(_key(), RESULT)

    other_case = replace(_key(), preference_text=PreferenceText("  ROCK Nacional "))
    assert await cache.get_result(other_case) == RESULT


# Embeddings


async def test_unknown_embedding_is_a_miss(cache: "RecommendationCache") -> None:
    """Design, Port, Keys and Values: an embedding that was never written is a miss."""
    assert await cache.get_embedding(MODEL_ID, TEXT) is None


async def test_written_embedding_comes_back(cache: "RecommendationCache") -> None:
    """Req Recommendations work when the preference text cannot be embedded - Scenario: Embedding already
    cached, at cache level."""
    await cache.put_embedding(MODEL_ID, TEXT, VECTOR)

    assert await cache.get_embedding(MODEL_ID, TEXT) == pytest.approx(VECTOR)


@pytest.mark.parametrize(
    ("model_id", "text"),
    [
        pytest.param("gemini-embedding-2@768", TEXT, id="model_id"),
        pytest.param(MODEL_ID, PreferenceText("jazz"), id="text"),
    ],
)
async def test_embedding_of_another_model_or_text_is_a_miss(
    cache: "RecommendationCache", model_id: str, text: PreferenceText
) -> None:
    """Design, Port, Keys and Values: the key of an embedding holds the model id and the text, so vectors of
    different models are never mixed."""
    await cache.put_embedding(MODEL_ID, TEXT, VECTOR)

    assert await cache.get_embedding(model_id, text) is None


async def test_case_of_the_preference_text_does_not_count_for_an_embedding(
    cache: "RecommendationCache",
) -> None:
    """Design, Port, Keys and Values: the key of an embedding holds the normalized text."""
    await cache.put_embedding(MODEL_ID, TEXT, VECTOR)

    assert await cache.get_embedding(MODEL_ID, PreferenceText("  ROCK Nacional ")) == pytest.approx(VECTOR)
