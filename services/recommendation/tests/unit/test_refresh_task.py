"""Tests of the background refresh task and of the embedding model the service chooses (change
e2-semantic-recommendations, task 3.15; spec event-indexing; design, Index Refresh; SR-09).

The task starts with the app, without delaying startup or /health, and runs RefreshIndex every 60 seconds; a
refresh that fails is logged and tried again 60 seconds later. A test clock stands in for asyncio.sleep: it
records each interval and holds the task until the test lets it run again, so no test waits a minute.
"""

import asyncio
import dataclasses
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import anyio
import pytest
from fastapi import FastAPI

from recommendation.api.adapters import ServiceAdapters
from recommendation.api.app import create_app
from recommendation.domain.models import CatalogEvent
from recommendation.infrastructure.catalog_reader import HttpCatalogReader
from recommendation.infrastructure.fakes.behavior import wait_forever
from recommendation.infrastructure.fakes.catalog import FixedCatalogReader
from recommendation.infrastructure.fakes.embedding import KeywordEmbeddingModel
from recommendation.infrastructure.fakes.index_store import InMemoryEventIndexStore
from recommendation.infrastructure.gemini_embedding import GeminiEmbeddingModel
from tests.adapters import fake_adapters
from tests.builders import catalog_event, numbered_events
from tests.test_health_api import HEALTHY_BODY, HEALTHY_LIMIT_SECONDS, request_health

pytestmark = pytest.mark.anyio

REFRESH_INTERVAL_SECONDS = 60
# Req The index is refreshed periodically: a change reaches the index within 5 minutes.
CHANGE_LIMIT_SECONDS = 5 * 60
# How long a test waits for the task to reach its next sleep before it fails instead of hanging.
STEP_LIMIT_SECONDS = 2.0


class StepClock:
    """Stands in for asyncio.sleep: records each interval and holds the task until the test wakes it."""

    def __init__(self) -> None:
        self.intervals: list[float] = []
        self._asleep = asyncio.Event()
        self._wake = asyncio.Event()

    async def sleep(self, seconds: float) -> None:
        self.intervals.append(seconds)
        self._wake.clear()
        self._asleep.set()
        await self._wake.wait()

    async def until_asleep(self) -> None:
        """Waits until the task has finished a run and sleeps."""
        with anyio.fail_after(STEP_LIMIT_SECONDS):
            await self._asleep.wait()

    async def next_run(self) -> None:
        """Wakes the task and waits until it has finished one more run."""
        self._asleep.clear()
        self._wake.set()
        await self.until_asleep()


class NeverAnsweringCatalog:
    """A catalog whose read never returns, as a stuck catalog would; it counts the reads it was asked."""

    def __init__(self) -> None:
        self.calls = 0

    async def list_events(self) -> list[CatalogEvent]:
        self.calls += 1
        await wait_forever()


@asynccontextmanager
async def running(app: FastAPI) -> AsyncIterator[None]:
    """Runs the app's startup and shutdown, as Uvicorn does, failing the test if startup takes 1 second."""
    with anyio.fail_after(HEALTHY_LIMIT_SECONDS):
        lifespan = app.router.lifespan_context(app)
        await lifespan.__aenter__()
    try:
        yield
    finally:
        await lifespan.__aexit__(None, None, None)


def _app(clock: StepClock, **adapters: object) -> tuple[FastAPI, ServiceAdapters]:
    wired = dataclasses.replace(fake_adapters(), **adapters)  # type: ignore[arg-type]
    return create_app(wired, sleep=clock.sleep), wired


async def _indexed_ids(adapters: ServiceAdapters) -> list[str]:
    entries = await (await adapters.index_store.current()).entries()
    return sorted(entry.event.event_id for entry in entries)


async def test_refresh_task_starts_without_delaying_startup_or_health() -> None:
    """Design, Index Refresh: the task starts with the service and does not delay startup or /health, even
    when the catalog never answers its first read."""
    catalog = NeverAnsweringCatalog()
    app, _ = _app(StepClock(), catalog_reader=catalog)

    async with running(app):
        response, seconds = await request_health(app, HEALTHY_LIMIT_SECONDS)
        await asyncio.sleep(0)

        assert (response.status_code, response.json()) == (200, HEALTHY_BODY)
        assert seconds < HEALTHY_LIMIT_SECONDS
        assert catalog.calls == 1


async def test_refresh_task_runs_every_60_seconds() -> None:
    """Design, Index Refresh: the task refreshes the index as soon as the service starts, then every 60
    seconds."""
    clock = StepClock()
    catalog = FixedCatalogReader(numbered_events(2))
    app, adapters = _app(clock, catalog_reader=catalog)

    async with running(app):
        await clock.until_asleep()
        assert await _indexed_ids(adapters) == ["evt-1", "evt-2"]
        await clock.next_run()
        await clock.next_run()

    assert clock.intervals == [REFRESH_INTERVAL_SECONDS] * 3
    assert catalog.calls == 3


async def test_catalog_unavailable_at_the_first_start() -> None:
    """Req A failed refresh keeps the previous index - Scenario: Catalog unavailable at the first start: the
    first refresh fails, the service keeps running with an empty index, and once the catalog recovers the
    events are indexed at the next run, within 5 minutes."""
    clock = StepClock()
    catalog = FixedCatalogReader(numbered_events(2), fail_on_page=1)
    app, adapters = _app(clock, catalog_reader=catalog)

    async with running(app):
        await clock.until_asleep()
        assert await _indexed_ids(adapters) == []
        response, _ = await request_health(app, HEALTHY_LIMIT_SECONDS)
        catalog.fail_on_page = None
        await clock.next_run()

        assert response.status_code == 200
        assert await _indexed_ids(adapters) == ["evt-1", "evt-2"]
    assert sum(clock.intervals[:1]) <= CHANGE_LIMIT_SECONDS


async def test_new_event_is_indexed_at_the_next_run() -> None:
    """Req The index is refreshed periodically - Scenario: New event: an event the catalog starts listing is
    indexed at the next run, within 5 minutes."""
    clock = StepClock()
    catalog = FixedCatalogReader([catalog_event("evt-1")])
    app, adapters = _app(clock, catalog_reader=catalog)

    async with running(app):
        await clock.until_asleep()
        catalog.events = [catalog_event("evt-1"), catalog_event("evt-2")]
        await clock.next_run()

        assert await _indexed_ids(adapters) == ["evt-1", "evt-2"]
    assert sum(clock.intervals[:1]) <= CHANGE_LIMIT_SECONDS


async def test_refresh_task_stops_with_the_app() -> None:
    """Design, Index Refresh (One writer): the task stops when the app shuts down, so a reload never leaves a
    second writer of the index."""
    clock = StepClock()
    catalog = FixedCatalogReader([])
    app, _ = _app(clock, catalog_reader=catalog, index_store=InMemoryEventIndexStore())

    async with running(app):
        await clock.until_asleep()
    await asyncio.sleep(0)

    assert catalog.calls == 1
    assert clock.intervals == [REFRESH_INTERVAL_SECONDS]


# The embedding model chosen by the key (SR-09)


def test_without_a_gemini_key_the_service_uses_the_keyword_model() -> None:
    """SR-09: without GEMINI_API_KEY, or with an empty one as in .env.example, the service uses
    KeywordEmbeddingModel, and its index belongs to that model."""
    from recommendation.api import main

    for environ in ({}, {"GEMINI_API_KEY": ""}, {"GEMINI_API_KEY": "   "}):
        adapters = main.build_adapters(environ=environ)

        assert isinstance(adapters.embedding_model, KeywordEmbeddingModel)
        assert adapters.embedding_model.model_id in repr(adapters.index_store)


def test_with_a_gemini_key_the_service_uses_the_gemini_model() -> None:
    """SR-09, SR-08: with GEMINI_API_KEY the service uses the Gemini embedding adapter, its index belongs to
    that model, and no repr of the adapters shows the key."""
    from recommendation.api import main

    adapters = main.build_adapters(environ={"GEMINI_API_KEY": "test-gemini-key-not-real"})

    assert isinstance(adapters.embedding_model, GeminiEmbeddingModel)
    assert "gemini-embedding-2@768" in repr(adapters.index_store)
    assert "test-gemini-key-not-real" not in repr(adapters)


def test_service_reads_the_catalog_over_http() -> None:
    """Design, Index Refresh: the refresh reads the public catalog API, with or without a key."""
    from recommendation.api import main

    assert isinstance(main.build_adapters(environ={}).catalog_reader, HttpCatalogReader)
