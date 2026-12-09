"""Acceptance tests of GET /recommendations on the recommendation app wired to fakes (change
e2-semantic-recommendations, task 1.14; spec recommendation/event-recommendations).

Each test builds its own fakes and keeps them, so it can show what they received: a refused request and a
preference text over the limit reach no model, and a list based on the next events asks the chat model for
nothing. The app comes from `tests.acceptance.support.app_under_test`, with these fakes as its adapters.
"""

import asyncio
import dataclasses
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest

from recommendation.application.ports import EventIndexStore, IndexEntry, IndexSnapshot, IndexUnavailable
from recommendation.infrastructure.fakes.behavior import FakeBehavior
from recommendation.infrastructure.fakes.chat import FakeChatModel
from recommendation.infrastructure.fakes.embedding import KeywordEmbeddingModel
from recommendation.infrastructure.fakes.index_store import InMemoryEventIndexStore
from recommendation.infrastructure.fakes.order_history import FakeOrderHistory
from tests.acceptance.support import ADMIN_SUB, CLIENT_SUB, OWNER_SUB, app_under_test, bearer
from tests.adapters import SECRET, LeakingIndexStore, fake_adapters
from tests.builders import catalog_event

ROUTE = "/recommendations"
# Far enough ahead that the event never starts while these tests run against the real clock.
FAR_FUTURE = datetime(2100, 1, 1, 21, 0, tzinfo=UTC)
# The vector KeywordEmbeddingModel gives a text without keywords: only its constant dimension.
NO_KEYWORD_VECTOR = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0)
RECOMMENDATION_FIELDS = {"event_id", "title", "type", "starts_at", "venue", "explanation"}


class UnavailableIndexStore:
    """An index that reports itself unavailable with internal details in the message."""

    async def current(self) -> IndexSnapshot:
        raise IndexUnavailable(f"chroma at /var/lib/recommendation/index is unreadable: {SECRET}")

    async def publish(self, entries: Sequence[IndexEntry]) -> IndexSnapshot:
        raise IndexUnavailable(f"chroma at /var/lib/recommendation/index is unreadable: {SECRET}")


@dataclass(frozen=True)
class WiredFakes:
    """The fakes of the app under test that a test inspects."""

    index_store: EventIndexStore
    order_history: FakeOrderHistory
    embedding_model: KeywordEmbeddingModel
    chat_model: FakeChatModel

    def get(self, headers: dict[str, str], params: dict[str, str] | None = None) -> httpx.Response:
        adapters = dataclasses.replace(
            fake_adapters(),
            index_store=self.index_store,
            order_history=self.order_history,
            embedding_model=self.embedding_model,
            chat_model=self.chat_model,
        )
        return app_under_test(adapters).client.get(ROUTE, headers=headers, params=params)

    def model_requests(self) -> tuple[list[Any], list[Any]]:
        return self.embedding_model.requests, self.chat_model.requests


def wired_fakes(index_store: EventIndexStore | None = None) -> WiredFakes:
    """An empty index unless another store is given, no orders, and both models in their default mode."""
    return WiredFakes(
        index_store=index_store if index_store is not None else InMemoryEventIndexStore(),
        order_history=FakeOrderHistory({}),
        embedding_model=KeywordEmbeddingModel(),
        chat_model=FakeChatModel(),
    )


def client_headers() -> dict[str, str]:
    return bearer(CLIENT_SUB, "CLIENT")


def assert_nothing_called(fakes: WiredFakes) -> None:
    assert fakes.order_history.callers == []
    assert fakes.model_requests() == ([], [])


def test_empty_index() -> None:
    """Req: A CLIENT gets a short list of recommended events. Scenario: Empty index.

    The CLIENT has no orders and sends no preference text, so the list is based on the next events.
    """
    response = wired_fakes().get(client_headers())

    assert response.status_code == 200
    assert response.json() == {"basis": "UPCOMING", "items": []}


def test_client() -> None:
    """Req: Only a CLIENT gets recommendations. Scenario: CLIENT.

    Also Req: A CLIENT gets a short list of recommended events (each event shows its identifier, title, type,
    start time, venue and explanation), and Req: Without history or preference text, the next events are
    recommended (a null explanation, and no request to the chat model).
    """
    event = catalog_event("evt-1", starts_at=FAR_FUTURE)
    store = InMemoryEventIndexStore()
    asyncio.run(store.publish([IndexEntry(event=event, vector=NO_KEYWORD_VECTOR)]))
    fakes = wired_fakes(store)

    response = fakes.get(client_headers())

    assert response.status_code == 200
    body = response.json()
    assert body["basis"] == "UPCOMING"
    [item] = body["items"]
    assert set(item) == RECOMMENDATION_FIELDS
    assert (item["event_id"], item["title"], item["type"]) == ("evt-1", event.title, event.type)
    assert datetime.fromisoformat(item["starts_at"]) == FAR_FUTURE
    assert item["venue"] == {"name": event.venue.name, "city": event.venue.city}
    assert item["explanation"] is None
    assert fakes.chat_model.requests == []


def test_event_owner() -> None:
    """Req: Only a CLIENT gets recommendations. Scenario: EVENT_OWNER."""
    fakes = wired_fakes()

    response = fakes.get(bearer(OWNER_SUB, "EVENT_OWNER"))

    assert response.status_code == 403
    assert_nothing_called(fakes)


def test_admin() -> None:
    """Req: Only a CLIENT gets recommendations. Scenario: ADMIN."""
    fakes = wired_fakes()

    response = fakes.get(bearer(ADMIN_SUB, "ADMIN"))

    assert response.status_code == 403
    assert_nothing_called(fakes)


def test_no_token() -> None:
    """Req: Only a CLIENT gets recommendations. Scenario: No token."""
    fakes = wired_fakes()

    response = fakes.get({})

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert_nothing_called(fakes)


def test_text_at_the_limit() -> None:
    """Req: The preference text has at most 200 characters. Scenario: Text at the limit."""
    response = wired_fakes().get(client_headers(), params={"preference_text": "x" * 200})

    assert response.status_code == 200


def test_text_over_the_limit() -> None:
    """Req: The preference text has at most 200 characters. Scenario: Text over the limit."""
    fakes = wired_fakes()

    response = fakes.get(client_headers(), params={"preference_text": "x" * 201})

    assert response.status_code == 422
    assert {tuple(error["loc"]) for error in response.json()["detail"]} == {("query", "preference_text")}
    assert fakes.model_requests() == ([], [])


def test_blank_text() -> None:
    """Req: The preference text has at most 200 characters. Scenario: Blank text, at API level (task 4.1
    covers it at use case level): the route takes a text made only of spaces as not sent, so the CLIENT
    without orders gets the next events and no model receives a request."""
    fakes = wired_fakes()

    response = fakes.get(client_headers(), params={"preference_text": "   "})

    assert response.status_code == 200
    assert response.json()["basis"] == "UPCOMING"
    assert fakes.model_requests() == ([], [])


def test_index_that_cannot_be_read() -> None:
    """Design, API Contracts: `503` when the index cannot be read (no spec scenario covers it; without this
    test an unreadable index would answer 500, against the contract)."""
    fakes = wired_fakes(InMemoryEventIndexStore(mode=FakeBehavior.FAIL))

    response = fakes.get(client_headers())

    assert response.status_code == 503


def test_unreadable_index_reveals_no_internal_details() -> None:
    """Design, API Contracts: `503` when the index cannot be read, with a body that never carries the message
    of the index error (design, STRIDE: Information disclosure)."""
    response = wired_fakes(UnavailableIndexStore()).get(client_headers())

    assert response.status_code == 503
    assert SECRET not in response.text
    assert "/var/lib/recommendation" not in response.text


def test_only_an_unavailable_index_answers_503() -> None:
    """Design, API Contracts: only IndexUnavailable becomes `503`; any other error of the index is unexpected
    and is not hidden behind it (the test client raises it instead of answering)."""
    fakes = wired_fakes(LeakingIndexStore())

    with pytest.raises(RuntimeError):
        fakes.get(client_headers())
