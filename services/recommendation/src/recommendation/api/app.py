"""Application factory of the recommendation service (D-33).

It opens no index: the index opens on first use, so a damaged one answers `503` in `/health` instead of
stopping the process (SR-15).
"""

from fastapi import FastAPI

from recommendation.api.adapters import ServiceAdapters
from recommendation.api.health import SERVICE_NAME
from recommendation.api.health import router as health_router
from recommendation.api.recommendations import router as recommendations_router
from recommendation.api.request_log import RequestLogMiddleware


def create_app(adapters: ServiceAdapters) -> FastAPI:
    # The gateway publishes this service under /api/recommendation (D-29).
    app = FastAPI(title=SERVICE_NAME, root_path="/api/recommendation")
    # Routes reach the adapters only through api.adapters.get_adapters.
    app.state.adapters = adapters
    app.include_router(health_router)
    app.include_router(recommendations_router)
    # Added last, so it wraps routing, dependencies and exception handlers: it times the whole request
    # and sees every status (e1-request-log, RL-05).
    app.add_middleware(RequestLogMiddleware, service_name=SERVICE_NAME)
    return app
