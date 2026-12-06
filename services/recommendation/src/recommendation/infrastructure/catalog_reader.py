"""HttpCatalogReader: the CatalogReader port over the public catalog API (spec event-indexing; design, Index
Refresh; SR-01).

It reads `GET http://catalog:8000/events` page by page, without a token, so it sees only published events.
The read counts only if `total` did not change between pages and the number of distinct events equals it:
otherwise an event that started during the read could have shifted the pages and hidden another one.
"""

import httpx
from pydantic import AwareDatetime, BaseModel, ValidationError

from recommendation.application.ports import CatalogUnavailable
from recommendation.domain.models import CatalogEvent, EventId, Venue
from recommendation.infrastructure.http import new_http_client

CATALOG_URL = "http://catalog:8000"
PAGE_SIZE = 100
# Per request. A refresh has no user waiting for it, so the limit only keeps a stuck catalog from holding the
# refresh task; the next refresh, 60 seconds later, tries again.
TIMEOUT_SECONDS = 10.0


class _Participant(BaseModel):
    name: str


class _Venue(BaseModel):
    name: str
    city: str


class _Item(BaseModel):
    """The fields of a PublicEventSummary that the index uses; the others are ignored."""

    id: str
    title: str
    description: str
    type: str
    participants: list[_Participant]
    starts_at: AwareDatetime
    venue: _Venue

    def to_event(self) -> CatalogEvent:
        return CatalogEvent(
            event_id=EventId(self.id),
            title=self.title,
            description=self.description,
            type=self.type,
            participants=tuple(participant.name for participant in self.participants),
            starts_at=self.starts_at,
            venue=Venue(name=self.venue.name, city=self.venue.city),
        )


class _Page(BaseModel):
    items: list[_Item]
    total: int


class HttpCatalogReader:
    def __init__(
        self,
        *,
        base_url: str = CATALOG_URL,
        timeout: float = TIMEOUT_SECONDS,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url
        self._timeout = timeout
        self._transport = transport

    async def list_events(self) -> list[CatalogEvent]:
        try:
            async with new_http_client(
                base_url=self._base_url, timeout=self._timeout, transport=self._transport
            ) as client:
                return await self._read_every_page(client)
        except httpx.HTTPError as error:
            raise CatalogUnavailable(f"catalog could not be reached: {type(error).__name__}") from error

    async def _read_every_page(self, client: httpx.AsyncClient) -> list[CatalogEvent]:
        events: dict[EventId, CatalogEvent] = {}
        total: int | None = None
        offset = 0
        while True:
            page = await self._read_page(client, offset)
            if total is None:
                total = page.total
            elif page.total != total:
                raise CatalogUnavailable("the catalog total changed between pages")
            for item in page.items:
                events.setdefault(EventId(item.id), item.to_event())
            offset += PAGE_SIZE
            if not page.items or offset >= total:
                break
        if len(events) != total:
            raise CatalogUnavailable(f"the catalog listed {len(events)} distinct events, not {total}")
        return list(events.values())

    async def _read_page(self, client: httpx.AsyncClient, offset: int) -> _Page:
        response = await client.get("/events", params={"limit": PAGE_SIZE, "offset": offset})
        if response.status_code != httpx.codes.OK:
            raise CatalogUnavailable(f"catalog answered {response.status_code}")
        try:
            return _Page.model_validate_json(response.content)
        except ValidationError as error:
            raise CatalogUnavailable("catalog answered a body that is not a page of events") from error
