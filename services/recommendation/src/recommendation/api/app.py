"""Application factory of the recommendation service (D-33).

It opens no index: the index opens on first use, so a damaged one answers `503` in `/health` instead of
stopping the process (SR-15). Its lifespan starts the refresh schedule in a task of its own, so neither
startup nor `/health` waits for a refresh, and cancels it on shutdown, so a reload never leaves a second
writer of the index (design, Index Refresh). It also closes the cache on shutdown, when the cache holds
connections.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from typing import Protocol, runtime_checkable

from fastapi import FastAPI

from recommendation.api.adapters import ServiceAdapters
from recommendation.api.health import SERVICE_NAME
from recommendation.api.health import router as health_router
from recommendation.api.recommendations import router as recommendations_router
from recommendation.api.request_log import RequestLogMiddleware
from recommendation.application.refresh_index import RefreshIndex
from recommendation.application.refresh_schedule import Sleep, refresh_periodically


@runtime_checkable
class _Closable(Protocol):
    """A cache that holds connections; the in-memory one does not."""

    async def aclose(self) -> None: ...


def create_app(adapters: ServiceAdapters, *, sleep: Sleep = asyncio.sleep) -> FastAPI:
    """The app with these adapters. `sleep` is the wait between refreshes; a test passes a clock of its
    own."""
    refresh = RefreshIndex(
        catalog=adapters.catalog_reader, embedding_model=adapters.embedding_model, store=adapters.index_store
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        schedule = asyncio.create_task(refresh_periodically(refresh, sleep=sleep))
        try:
            yield
        finally:
            schedule.cancel()
            with suppress(asyncio.CancelledError):
                await schedule
            if isinstance(adapters.cache, _Closable):
                await adapters.cache.aclose()

    # The gateway publishes this service under /api/recommendation (D-29).
    app = FastAPI(title=SERVICE_NAME, root_path="/api/recommendation", lifespan=lifespan)
    # Routes reach the adapters only through api.adapters.get_adapters.
    app.state.adapters = adapters
    app.include_router(health_router)
    app.include_router(recommendations_router)
    # Added last, so it wraps routing, dependencies and exception handlers: it times the whole request
    # and sees every status (e1-request-log, RL-05).
    app.add_middleware(RequestLogMiddleware, service_name=SERVICE_NAME)
    return app
