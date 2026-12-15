"""Unit tests for the recommendation composition root and route wiring (task 4.15, TDD)."""

import dataclasses
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from recommendation.api.adapters import ServiceAdapters
from recommendation.api.app import create_app
from recommendation.application.ports import IndexEntry
from recommendation.domain.models import EventId
from recommendation.infrastructure.cache import InMemoryRecommendationCache
from recommendation.infrastructure.fakes.chat import ChatMode, FakeChatModel
from recommendation.infrastructure.fakes.embedding import KeywordEmbeddingModel
from recommendation.infrastructure.fakes.index_store import InMemoryEventIndexStore
from recommendation.infrastructure.fakes.order_history import FakeOrderHistory
from recommendation.infrastructure.gemini_chat import GeminiChatModel
from recommendation.infrastructure.sales_order_history import SalesOrderHistory
from tests.acceptance.support import CLIENT_SUB, CORRELATION_ID, bearer
from tests.adapters import fake_adapters
from tests.builders import catalog_event

pytestmark = pytest.mark.anyio


def test_build_adapters_uses_fake_chat_model_without_gemini_key() -> None:
    """Task 4.15: Without GEMINI_API_KEY the app uses FakeChatModel explaining every event (SR-09)."""
    from recommendation.api.main import build_adapters

    adapters_missing = build_adapters(environ={})
    adapters_empty = build_adapters(environ={"GEMINI_API_KEY": "   "})

    assert isinstance(adapters_missing.chat_model, FakeChatModel)
    assert adapters_missing.chat_model.mode is ChatMode.EXPLAIN_ALL
    assert isinstance(adapters_missing.order_history, SalesOrderHistory)
    assert isinstance(adapters_missing.cache, InMemoryRecommendationCache)

    assert isinstance(adapters_empty.chat_model, FakeChatModel)
    assert adapters_empty.chat_model.mode is ChatMode.EXPLAIN_ALL


def test_build_adapters_uses_gemini_chat_model_with_gemini_key() -> None:
    """Task 4.15: With GEMINI_API_KEY the app uses GeminiChatModel (SR-09)."""
    from recommendation.api.main import build_adapters

    adapters = build_adapters(environ={"GEMINI_API_KEY": "secret-api-key"})

    assert isinstance(adapters.chat_model, GeminiChatModel)
    assert isinstance(adapters.order_history, SalesOrderHistory)
    assert isinstance(adapters.cache, InMemoryRecommendationCache)


def _adapters_for(environ: dict[str, str]) -> ServiceAdapters:
    from recommendation.api.main import build_adapters

    return build_adapters(environ=environ)


def test_build_adapters_uses_the_redis_cache_with_redis_url() -> None:
    """CS-08: with REDIS_URL the app caches in Redis. Building the adapters opens no connection, so a stopped
    Redis never stops the service from starting (CS-07), and their repr never shows the password."""
    from recommendation.infrastructure.redis_cache import RedisRecommendationCache

    adapters = _adapters_for({"REDIS_URL": "redis://:s3cr3t-cache-password@redis.invalid:6379/0"})

    assert isinstance(adapters.cache, RedisRecommendationCache)
    assert "s3cr3t-cache-password" not in repr(adapters)


@pytest.mark.parametrize("environ", [{}, {"REDIS_URL": ""}, {"REDIS_URL": "   "}])
def test_build_adapters_uses_the_in_memory_cache_without_redis_url(environ: dict[str, str]) -> None:
    """CS-08: without REDIS_URL, or with it blank, the app caches in its own memory."""
    assert isinstance(_adapters_for(environ).cache, InMemoryRecommendationCache)


async def test_route_passes_caller_to_recommend_events_with_order_history_and_cache() -> None:
    """Task 4.15: The route passes the Caller from 1.9 to RecommendEvents using order_history and cache."""
    store = InMemoryEventIndexStore()
    emb = KeywordEmbeddingModel()
    bought = catalog_event(
        "evt-bought",
        title="Concierto rock",
        event_type="CONCERT",
        starts_at=datetime(2100, 1, 1, 21, 0, tzinfo=UTC),
    )
    cand = catalog_event(
        "evt-cand",
        title="Festival rock",
        event_type="CONCERT",
        starts_at=datetime(2100, 1, 2, 21, 0, tzinfo=UTC),
    )
    vectors = await emb.embed_events([bought, cand])
    await store.publish(
        [
            IndexEntry(event=bought, vector=vectors[0], listed=True),
            IndexEntry(event=cand, vector=vectors[1], listed=True),
        ]
    )

    orders = FakeOrderHistory({CLIENT_SUB: [EventId("evt-bought")]})
    chat = FakeChatModel()
    cache = InMemoryRecommendationCache()
    adapters = dataclasses.replace(
        fake_adapters(),
        index_store=store,
        embedding_model=emb,
        order_history=orders,
        chat_model=chat,
        cache=cache,
    )
    client = TestClient(create_app(adapters))
    headers = {**bearer(CLIENT_SUB, "CLIENT"), "X-Correlation-ID": CORRELATION_ID}

    r1 = client.get("/recommendations", headers=headers)
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["basis"] == "HISTORY"
    assert [i["event_id"] for i in body1["items"]] == ["evt-cand"]
    assert body1["items"][0]["explanation"] is not None
    assert len(orders.callers) == 1
    assert orders.callers[0].sub == CLIENT_SUB
    assert orders.callers[0].correlation_id == CORRELATION_ID
    assert len(chat.requests) == 1

    # Second identical request hits cache -> no second chat call
    r2 = client.get("/recommendations", headers=headers)
    assert r2.status_code == 200
    assert r2.json() == body1
    assert len(chat.requests) == 1
