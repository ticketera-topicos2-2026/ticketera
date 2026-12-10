"""FixedCatalogReader: a fake of the CatalogReader port with a fixed, mutable list of events."""

from collections.abc import Sequence

from recommendation.application.ports import CatalogUnavailable
from recommendation.domain.models import CatalogEvent

PAGE_SIZE = 100


class FixedCatalogReader:
    """Lists its events page by page, like the catalog API, and raises CatalogUnavailable on `fail_on_page`.
    The first page is always read. `events` and `fail_on_page` stay mutable."""

    def __init__(
        self, events: Sequence[CatalogEvent], *, page_size: int = PAGE_SIZE, fail_on_page: int | None = None
    ) -> None:
        self.events = list(events)
        self.page_size = page_size
        self.fail_on_page = fail_on_page
        self.calls = 0

    async def list_events(self) -> list[CatalogEvent]:
        self.calls += 1
        listed: list[CatalogEvent] = []
        page = 1
        while True:
            if page == self.fail_on_page:
                raise CatalogUnavailable(f"the fake catalog failed on page {page}")
            listed.extend(self.events[(page - 1) * self.page_size : page * self.page_size])
            if page * self.page_size >= len(self.events):
                return listed
            page += 1
