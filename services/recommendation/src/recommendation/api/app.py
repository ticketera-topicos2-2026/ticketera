"""Application factory of the recommendation service (D-33).

It opens no index: the index opens on first use, so a damaged one answers `503` in `/health` instead of
stopping the process (SR-15). The request log middleware arrives with task 1.11, `/health` with task 1.13 and
`GET /recommendations` with task 1.15.
"""

from fastapi import FastAPI


def create_app() -> FastAPI:
    # The gateway publishes this service under /api/recommendation (D-29).
    return FastAPI(title="recommendation", root_path="/api/recommendation")
