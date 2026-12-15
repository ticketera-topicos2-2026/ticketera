"""Shared pytest configuration of the recommendation tests."""

import pytest

from tests.redis_support import READY_LIMIT_SECONDS, RedisServer


@pytest.fixture
def anyio_backend() -> str:
    """Runs the tests marked with anyio only on asyncio, the event loop that Uvicorn runs the service on
    (SR-07)."""
    return "asyncio"


@pytest.fixture(scope="session")
def redis_ready() -> None:
    """Skips without REDIS_URL. With it, Redis has to answer, so a broken cache never looks like a skip
    (e2-cache-strategy; design, Test Strategy)."""
    server = RedisServer.from_environment()
    if server is None:
        pytest.skip("REDIS_URL is not set")
    if not server.answers_in_time():
        pytest.fail(f"Redis did not answer within {READY_LIMIT_SECONDS:.0f} seconds", pytrace=False)


@pytest.fixture(autouse=True)
def redis_for_marked_tests(request: pytest.FixtureRequest) -> None:
    """Only the tests marked with `redis` need a server."""
    if request.node.get_closest_marker("redis") is not None:
        request.getfixturevalue("redis_ready")
