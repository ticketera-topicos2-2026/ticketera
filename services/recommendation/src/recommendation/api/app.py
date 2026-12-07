"""Application factory of the recommendation service (D-33).

It opens no index: the index opens on first use, so a damaged one answers `503` in `/health` instead of
stopping the process (SR-15). `/health` arrives with task 1.13 and `GET /recommendations` with task 1.15.
"""

from fastapi import FastAPI

from recommendation.api.request_log import RequestLogMiddleware


def create_app() -> FastAPI:
    # The gateway publishes this service under /api/recommendation (D-29).
    app = FastAPI(title="recommendation", root_path="/api/recommendation")
    # Added last, so it wraps routing, dependencies and exception handlers: it times the whole request
    # and sees every status (e1-request-log, RL-05).
    app.add_middleware(RequestLogMiddleware, service_name="recommendation")
    return app
