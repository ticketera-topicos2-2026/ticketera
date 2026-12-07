"""API tests of GET and HEAD /health on the recommendation app wired to fakes (change
e2-semantic-recommendations, task 1.12; spec platform/service-health).

In this service `database` reports the embedded index (SR-03): `ok` when it can be read, even empty, and
`unavailable` with 503 when it cannot. Catalog, sales and the models never affect it.

Every request goes through `httpx.ASGITransport` inside `anyio.fail_after`, with the time limit of the spec
as the deadline: if `/health` awaited a fake that never answers, the deadline cancels the request in the same
event loop, so the test fails with `TimeoutError` instead of hanging.
"""

import dataclasses
import time
import warnings
from collections.abc import Sequence

import anyio
import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from recommendation.api.app import create_app
from recommendation.application.ports import EventIndexStore, IndexEntry, IndexSnapshot
from recommendation.infrastructure.fakes.behavior import FakeBehavior, wait_forever
from recommendation.infrastructure.fakes.catalog import FixedCatalogReader
from recommendation.infrastructure.fakes.chat import ChatMode, FakeChatModel
from recommendation.infrastructure.fakes.embedding import KeywordEmbeddingModel
from recommendation.infrastructure.fakes.index_store import InMemoryEventIndexStore
from recommendation.infrastructure.fakes.order_history import FakeOrderHistory
from tests.adapters import fake_adapters

HEALTHY_BODY = {"status": "ok", "service": "recommendation", "database": "ok"}
UNAVAILABLE_BODY = {"status": "unavailable", "service": "recommendation", "database": "unavailable"}
# The time limits of the spec: a healthy answer within 1 second, an unavailable one within 3 seconds.
HEALTHY_LIMIT_SECONDS = 1.0
UNAVAILABLE_LIMIT_SECONDS = 3.0
SECRET = "token=s3cr3t-7a1f"


class NeverAnsweringIndexStore:
    """An index whose reads never return, as a stuck embedded database would."""

    async def current(self) -> IndexSnapshot:
        await wait_forever()

    async def publish(self, entries: Sequence[IndexEntry]) -> IndexSnapshot:
        await wait_forever()


class LeakingIndexStore:
    """An index that raises an unexpected error with internal details in its message."""

    async def current(self) -> IndexSnapshot:
        raise RuntimeError(f"chroma at /var/lib/recommendation/index failed: {SECRET}")

    async def publish(self, entries: Sequence[IndexEntry]) -> IndexSnapshot:
        raise RuntimeError(f"chroma at /var/lib/recommendation/index failed: {SECRET}")


def app_with_index(store: EventIndexStore) -> FastAPI:
    """The app wired to the fakes, with this index store."""
    return create_app(dataclasses.replace(fake_adapters(), index_store=store))


async def request_health(app: FastAPI, within: float, method: str = "GET") -> tuple[httpx.Response, float]:
    """Sends one request to /health, failing the test if it takes longer than `within` seconds."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://recommendation") as client:
        started = time.monotonic()
        with anyio.fail_after(within):
            response = await client.request(method, "/health")
        return response, time.monotonic() - started


@pytest.mark.anyio
async def test_healthy_recommendation_service_with_an_empty_index() -> None:
    """Req: The health endpoint reports a healthy service.

    Scenario: Healthy recommendation service with an empty index. Also Req: The health response reveals no
    internal details. Scenario: Healthy response content.
    """
    app = create_app(fake_adapters())

    get, get_seconds = await request_health(app, HEALTHY_LIMIT_SECONDS)
    head, head_seconds = await request_health(app, HEALTHY_LIMIT_SECONDS, method="HEAD")

    assert get.status_code == 200
    assert get.json() == HEALTHY_BODY
    assert head.status_code == 200
    assert head.content == b""
    assert max(get_seconds, head_seconds) < HEALTHY_LIMIT_SECONDS


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("behavior", "chat_mode"),
    [(FakeBehavior.FAIL, ChatMode.FAIL), (FakeBehavior.NEVER_ANSWER, ChatMode.NEVER_ANSWER)],
    ids=["failing", "never-answering"],
)
async def test_other_services_and_models_unavailable(behavior: FakeBehavior, chat_mode: ChatMode) -> None:
    """Req: The health endpoint reports a healthy service. Scenario: Other services and models unavailable.

    Sales and both models fail or never answer. The catalog fails on its first page in both cases, and the
    embedding of events always fails, since those fakes have no never-answering mode. No fake records a call:
    /health reads only the index.
    """
    catalog = FixedCatalogReader([], fail_on_page=1)
    order_history = FakeOrderHistory({}, mode=behavior)
    embedding = KeywordEmbeddingModel(mode=behavior, fail_after_events=0)
    chat = FakeChatModel(mode=chat_mode)
    adapters = dataclasses.replace(
        fake_adapters(),
        catalog_reader=catalog,
        order_history=order_history,
        embedding_model=embedding,
        chat_model=chat,
    )

    response, seconds = await request_health(create_app(adapters), HEALTHY_LIMIT_SECONDS)

    assert response.status_code == 200
    assert response.json() == HEALTHY_BODY
    assert seconds < HEALTHY_LIMIT_SECONDS
    assert (catalog.calls, order_history.callers, embedding.requests, chat.requests) == (0, [], [], [])


@pytest.mark.anyio
async def test_embedded_index_unreadable() -> None:
    """Req: The health endpoint reports an unreachable database. Scenario: Embedded index unreadable (with the
    fake store set to fail; task 3.14 repeats it with Chroma)."""
    app = app_with_index(InMemoryEventIndexStore(mode=FakeBehavior.FAIL))

    get, get_seconds = await request_health(app, UNAVAILABLE_LIMIT_SECONDS)
    head, head_seconds = await request_health(app, UNAVAILABLE_LIMIT_SECONDS, method="HEAD")

    assert get.status_code == 503
    assert get.json() == UNAVAILABLE_BODY
    assert head.status_code == 503
    assert head.content == b""
    assert max(get_seconds, head_seconds) < UNAVAILABLE_LIMIT_SECONDS


@pytest.mark.anyio
async def test_index_that_never_answers_is_unavailable_within_three_seconds() -> None:
    """Req: The health endpoint reports an unreachable database.

    Scenario: Embedded index unreadable, when a read of the index never returns: the health check gives up on
    it (SR-07) and still answers in time.
    """
    app = app_with_index(NeverAnsweringIndexStore())

    response, seconds = await request_health(app, UNAVAILABLE_LIMIT_SECONDS)

    assert response.status_code == 503
    assert response.json() == UNAVAILABLE_BODY
    assert seconds < UNAVAILABLE_LIMIT_SECONDS


@pytest.mark.anyio
async def test_index_readable_again_without_a_restart() -> None:
    """Req: The health endpoint reports an unreachable database. The recommendation counterpart of Scenario:
    Database available again: the index is read on every check, never only at startup (SR-15)."""
    store = InMemoryEventIndexStore(mode=FakeBehavior.FAIL)
    app = app_with_index(store)
    unavailable, _ = await request_health(app, UNAVAILABLE_LIMIT_SECONDS)

    store.mode = FakeBehavior.ANSWER
    response, _ = await request_health(app, HEALTHY_LIMIT_SECONDS)

    assert unavailable.status_code == 503
    assert response.status_code == 200
    assert response.json() == HEALTHY_BODY


def test_app_starts_with_an_unreadable_index() -> None:
    """SR-15: the index opens on first use, never at startup, so a damaged index cannot stop the process.

    Entering the TestClient runs the app's lifespan, which neither create_app nor httpx.ASGITransport runs;
    the refresh task of task 3.15 starts there. Startup raising anything fails the test at the `with`.
    """
    with TestClient(app_with_index(InMemoryEventIndexStore(mode=FakeBehavior.FAIL))) as client:
        response = client.get("/health")

    assert response.status_code == 503
    assert response.json() == UNAVAILABLE_BODY


@pytest.mark.anyio
async def test_failing_index_answers_503_without_internal_details() -> None:
    """Req: The health response reveals no internal details. Scenario: Response while the database is
    unavailable (the error message of the index never reaches the body)."""
    response, _ = await request_health(app_with_index(LeakingIndexStore()), UNAVAILABLE_LIMIT_SECONDS)

    assert response.status_code == 503
    assert response.json() == UNAVAILABLE_BODY
    assert SECRET not in response.text
    assert "/var/lib/recommendation" not in response.text


@pytest.mark.anyio
async def test_health_requires_no_credentials() -> None:
    """Req: The health endpoint requires no authentication. Scenario: Request without credentials."""
    response, _ = await request_health(create_app(fake_adapters()), HEALTHY_LIMIT_SECONDS)

    assert response.status_code not in (401, 403)
    assert response.json() == HEALTHY_BODY


@pytest.mark.anyio
@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
async def test_write_methods_answer_405(method: str) -> None:
    """Req: The health endpoint accepts only read requests. Scenario: POST to the health endpoint."""
    response, _ = await request_health(create_app(fake_adapters()), HEALTHY_LIMIT_SECONDS, method=method)

    assert response.status_code == 405


def test_openapi_gives_each_health_method_its_own_operation_id() -> None:
    """GET and HEAD need their own operation ids, so the generated OpenAPI document stays valid for the
    contract test of D-24 (task 1.14), as in sales."""
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        schema = create_app(fake_adapters()).openapi()

    health = schema["paths"]["/health"]
    operation_ids = [health[method]["operationId"] for method in ("get", "head")]
    assert len(set(operation_ids)) == 2
