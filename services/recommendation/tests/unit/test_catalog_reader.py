"""Unit tests of the HTTP catalog reader with a simulated httpx transport (spec event-indexing; design, Index
Refresh: complete read; STRIDE).

The reader lists the public catalog, `GET http://catalog:8000/events` with `limit=100`, page by page until
`total`. The read counts only if `total` did not change between pages and the number of distinct events equals
it; otherwise, or when catalog fails, it raises CatalogUnavailable. It sends no token and no correlation id,
follows no redirect and ignores proxy variables.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import httpx
import pytest

from recommendation.application.ports import CatalogUnavailable
from recommendation.domain.models import CatalogEvent, EventId, Venue

if TYPE_CHECKING:
    from recommendation.infrastructure.catalog_reader import HttpCatalogReader

pytestmark = pytest.mark.anyio

Handler = Callable[[httpx.Request], httpx.Response]


def _reader(handler: Handler) -> "HttpCatalogReader":
    from recommendation.infrastructure.catalog_reader import HttpCatalogReader

    return HttpCatalogReader(transport=httpx.MockTransport(handler))


def _item(number: int) -> dict[str, Any]:
    """A PublicEventSummary of the catalog contract."""
    return {
        "id": f"evt-{number}",
        "title": f"Concierto {number}",
        "description": "Bandas de rock en vivo.",
        "type": "CONCERT",
        "organizer_name": "Producciones del Litoral",
        "participants": [{"name": "Los Eléctricos del Sur"}],
        "starts_at": "2027-03-12T23:00:00Z",
        "venue": {"name": "Anfiteatro del Lago", "city": "Rosario", "address": None},
        "zones": [
            {"code": "PLATEA", "name": "Platea", "modality": "NUMBERED", "seat_count": 4, "capacity": None}
        ],
        "published_at": "2026-12-06T19:30:00Z",
    }


class Catalog:
    """A simulated catalog that answers GET /events from a list of items and records every request."""

    def __init__(self, items: list[dict[str, Any]], *, total: int | None = None) -> None:
        self.items = items
        self.total = total
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        limit = int(request.url.params["limit"])
        offset = int(request.url.params.get("offset", "0"))
        total = len(self.items) if self.total is None else self.total
        page = self.items[offset : offset + limit]
        return httpx.Response(200, json={"items": page, "limit": limit, "offset": offset, "total": total})


async def test_reads_the_public_list_with_limit_100() -> None:
    """Design, Index Refresh: the reader asks GET http://catalog:8000/events with limit=100."""
    catalog = Catalog([_item(1)])

    await _reader(catalog).list_events()

    request = catalog.requests[0]
    assert request.method == "GET"
    assert str(request.url.copy_with(query=None)) == "http://catalog:8000/events"
    assert request.url.params["limit"] == "100"


async def test_maps_the_catalog_item_to_a_catalog_event() -> None:
    """The fields of a PublicEventSummary become a CatalogEvent: the participants by name, the start time with
    its time zone and the venue's name and city."""
    events = await _reader(Catalog([_item(1)])).list_events()

    assert events == [
        CatalogEvent(
            event_id=EventId("evt-1"),
            title="Concierto 1",
            description="Bandas de rock en vivo.",
            type="CONCERT",
            participants=("Los Eléctricos del Sur",),
            starts_at=datetime(2027, 3, 12, 23, 0, tzinfo=UTC),
            venue=Venue(name="Anfiteatro del Lago", city="Rosario"),
        )
    ]


async def test_catalog_with_several_pages_gives_every_event() -> None:
    """Req The index is built at startup - Scenario: Catalog with several pages: 150 events over two pages of
    100 give 150 events, in the catalog's order."""
    catalog = Catalog([_item(number) for number in range(1, 151)])

    events = await _reader(catalog).list_events()

    assert [event.event_id for event in events] == [f"evt-{number}" for number in range(1, 151)]
    assert [request.url.params["offset"] for request in catalog.requests] == ["0", "100"]


async def test_empty_catalog_gives_no_events() -> None:
    """A catalog without published events gives an empty list after one request."""
    catalog = Catalog([])

    assert await _reader(catalog).list_events() == []
    assert len(catalog.requests) == 1


async def test_total_that_changes_between_pages_is_unavailable() -> None:
    """Design, Index Refresh: complete read: when `total` changes between pages, an event that started during
    the read could have shifted the pages, so the read raises CatalogUnavailable."""
    catalog = Catalog([_item(number) for number in range(1, 151)])

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("offset") == "100":
            catalog.total = 149
        return catalog(request)

    with pytest.raises(CatalogUnavailable):
        await _reader(handler).list_events()


async def test_distinct_events_other_than_total_is_unavailable() -> None:
    """Design, Index Refresh: complete read: when an event shows up on two pages, the distinct events are
    fewer than `total`, so the read raises CatalogUnavailable."""
    items = [_item(number) for number in range(1, 151)]
    items[100] = _item(1)

    with pytest.raises(CatalogUnavailable):
        await _reader(Catalog(items)).list_events()


async def test_page_with_fewer_events_than_total_is_unavailable() -> None:
    """Design, Index Refresh: complete read: a catalog that announces 150 events and lists 120 raises
    CatalogUnavailable instead of reading for ever."""
    catalog = Catalog([_item(number) for number in range(1, 121)], total=150)

    with pytest.raises(CatalogUnavailable):
        await _reader(catalog).list_events()


@pytest.mark.parametrize("status", [404, 422, 500, 503])
async def test_error_status_is_unavailable(status: int) -> None:
    """An error status of catalog raises CatalogUnavailable."""
    with pytest.raises(CatalogUnavailable):
        await _reader(lambda request: httpx.Response(status)).list_events()


async def test_connection_error_is_unavailable() -> None:
    """A catalog that cannot be reached raises CatalogUnavailable."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(CatalogUnavailable):
        await _reader(handler).list_events()


async def test_timeout_is_unavailable() -> None:
    """A catalog that does not answer in time raises CatalogUnavailable."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("no answer", request=request)

    with pytest.raises(CatalogUnavailable):
        await _reader(handler).list_events()


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        b'{"items": []}',
        b'{"items": [{"id": "evt-1"}], "limit": 100, "offset": 0, "total": 1}',
    ],
)
async def test_malformed_body_is_unavailable(body: bytes) -> None:
    """A body that is not a PublicEventPage raises CatalogUnavailable."""
    with pytest.raises(CatalogUnavailable):
        await _reader(lambda request: httpx.Response(200, content=body)).list_events()


async def test_sends_no_token() -> None:
    """Req Only public events are indexed - Scenario: Draft, at adapter level: the reader sends no
    Authorization header, so catalog lists only published events."""
    catalog = Catalog([_item(1)])

    await _reader(catalog).list_events()

    assert "authorization" not in catalog.requests[0].headers


async def test_sends_no_correlation_id() -> None:
    """Req Calls to other services carry the correlation id - Scenario: Index refresh, at adapter level: a
    refresh is not a request of a user, so the reader sends no X-Correlation-ID."""
    catalog = Catalog([_item(1)])

    await _reader(catalog).list_events()

    assert "x-correlation-id" not in catalog.requests[0].headers


async def test_follows_no_redirect() -> None:
    """Design, STRIDE: the reader follows no redirect; a redirect raises CatalogUnavailable and the target is
    never asked."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(307, headers={"Location": "http://elsewhere.example/events"})

    with pytest.raises(CatalogUnavailable):
        await _reader(handler).list_events()
    assert [request.url.host for request in requests] == ["catalog"]


def test_http_client_ignores_proxy_variables_and_redirects() -> None:
    """Design, STRIDE: the HTTP clients of the service ignore proxy variables and follow no redirect."""
    from recommendation.infrastructure.http import new_http_client

    client = new_http_client(base_url="http://catalog:8000", timeout=10.0)

    assert client.trust_env is False
    assert client.follow_redirects is False
