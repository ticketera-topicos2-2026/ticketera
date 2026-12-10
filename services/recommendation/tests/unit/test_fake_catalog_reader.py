"""Unit tests of FixedCatalogReader, the fake of the CatalogReader port (design, Ports and Parallel Work).

It returns a fixed list of events read in pages, can fail on a chosen page, and keeps its fields mutable so
tests can change the catalog or make it recover between refreshes (SR-06).
"""

from typing import TYPE_CHECKING, Any

import pytest

from recommendation.domain.models import CatalogEvent
from tests.builders import catalog_event, numbered_events

if TYPE_CHECKING:
    from recommendation.infrastructure.fakes.catalog import FixedCatalogReader

pytestmark = pytest.mark.anyio


def _reader(events: list[CatalogEvent], **settings: Any) -> "FixedCatalogReader":
    from recommendation.infrastructure.fakes.catalog import FixedCatalogReader

    return FixedCatalogReader(events, **settings)


async def test_lists_every_event_over_several_pages() -> None:
    """Req The index is built at startup - Scenario: Catalog with several pages, at fake level: 150 events in
    pages of 100 give 150 events."""
    events = numbered_events(150)

    assert await _reader(events).list_events() == events


async def test_fails_on_the_chosen_page() -> None:
    """Req A failed refresh keeps the previous index - Scenario: Catalog fails halfway, at fake level: with
    150 events and fail_on_page=2, reading the second page raises CatalogUnavailable."""
    from recommendation.application.ports import CatalogUnavailable

    with pytest.raises(CatalogUnavailable):
        await _reader(numbered_events(150), fail_on_page=2).list_events()


async def test_does_not_fail_on_a_page_it_never_reads() -> None:
    """Design, Ports and Parallel Work: 50 events fit in one page, so fail_on_page=2 is never reached."""
    events = numbered_events(50)

    assert await _reader(events, fail_on_page=2).list_events() == events


async def test_reads_the_first_page_even_without_events() -> None:
    """Req A failed refresh keeps the previous index - Scenario: Catalog unavailable, at fake level: the first
    page is always read, so fail_on_page=1 fails even with no events."""
    from recommendation.application.ports import CatalogUnavailable

    with pytest.raises(CatalogUnavailable):
        await _reader([], fail_on_page=1).list_events()


async def test_recovers_and_lists_a_changed_catalog() -> None:
    """Req A failed refresh keeps the previous index - Scenario: Catalog unavailable at the first start, at
    fake level: after fail_on_page is cleared and an event is added, the next call lists the new catalog."""
    from recommendation.application.ports import CatalogUnavailable

    reader = _reader(numbered_events(2), fail_on_page=1)
    with pytest.raises(CatalogUnavailable):
        await reader.list_events()

    reader.fail_on_page = None
    reader.events = [*reader.events, catalog_event("evt-new", title="Nuevo evento")]

    assert [event.event_id for event in await reader.list_events()] == ["evt-1", "evt-2", "evt-new"]


async def test_counts_its_calls() -> None:
    """Design SR-06: every fake records what it receives; the catalog reader receives no argument, so it
    counts its calls, failed ones included."""
    from recommendation.application.ports import CatalogUnavailable

    reader = _reader(numbered_events(1))
    await reader.list_events()
    reader.fail_on_page = 1
    with pytest.raises(CatalogUnavailable):
        await reader.list_events()

    assert reader.calls == 2
