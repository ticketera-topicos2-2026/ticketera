"""Unit tests of what the app does with its cache when it stops (e2-cache-strategy, task 1.5)."""

import dataclasses

import pytest

from recommendation.api.app import create_app
from recommendation.infrastructure.cache import InMemoryRecommendationCache
from tests.adapters import fake_adapters

pytestmark = pytest.mark.anyio


class ClosableCache(InMemoryRecommendationCache):
    """A cache that holds connections, as the Redis one does."""

    def __init__(self) -> None:
        super().__init__()
        self.closed = False

    async def aclose(self) -> None:
        self.closed = True


async def test_cache_is_closed_when_the_service_stops() -> None:
    """Task 1.5: the cache keeps its connections while the service runs, and is closed when it stops."""
    cache = ClosableCache()
    app = create_app(dataclasses.replace(fake_adapters(), cache=cache))

    async with app.router.lifespan_context(app):
        assert not cache.closed

    assert cache.closed


async def test_service_stops_with_a_cache_that_holds_no_connection() -> None:
    """CS-08: the in-memory cache has nothing to close, and the service stops as usual."""
    app = create_app(fake_adapters())

    async with app.router.lifespan_context(app):
        pass
