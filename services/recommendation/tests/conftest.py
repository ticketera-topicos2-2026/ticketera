"""Shared pytest configuration of the recommendation tests."""

import pytest


@pytest.fixture
def anyio_backend() -> str:
    """Runs the tests marked with anyio only on asyncio, the event loop that Uvicorn runs the service on
    (SR-07)."""
    return "asyncio"
