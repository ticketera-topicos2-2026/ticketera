"""Unit tests of the RefreshIndex use case with the fakes (spec event-indexing; design, Index Refresh).

A refresh reads every listed event, compares it with the current snapshot, embeds only the new events and
those whose embedded text changed, in batches of 20, and publishes a new snapshot only when an entry was
added, changed or is no longer listed. An event whose start time or venue changed keeps its vector: only its
data changes.
"""

from datetime import timedelta
from typing import TYPE_CHECKING

import pytest

from recommendation.application.ports import CatalogUnavailable, IndexEntry, SearchCriteria
from recommendation.domain.models import CatalogEvent, EventId
from recommendation.infrastructure.fakes.catalog import FixedCatalogReader
from recommendation.infrastructure.fakes.embedding import KeywordEmbeddingModel
from recommendation.infrastructure.fakes.index_store import InMemoryEventIndexStore
from tests.builders import STARTS_AT, catalog_event, numbered_events

if TYPE_CHECKING:
    from recommendation.application.refresh_index import RefreshIndex

pytestmark = pytest.mark.anyio


def _refresh_index(
    reader: FixedCatalogReader, model: KeywordEmbeddingModel, store: InMemoryEventIndexStore
) -> "RefreshIndex":
    from recommendation.application.refresh_index import RefreshIndex

    return RefreshIndex(catalog=reader, embedding_model=model, store=store)


async def _entries_by_id(store: InMemoryEventIndexStore) -> dict[EventId, IndexEntry]:
    snapshot = await store.current()
    return {entry.event.event_id: entry for entry in await snapshot.entries()}


def _embedded_texts(model: KeywordEmbeddingModel) -> list[str]:
    return [text for request in model.requests for text in request]


async def test_first_refresh_indexes_every_listed_event() -> None:
    """Req The index is built at startup - Scenario: First start, at use case level: with an empty index and
    100 listed events, one refresh indexes the 100 events."""
    events = numbered_events(100)
    store = InMemoryEventIndexStore()

    await _refresh_index(FixedCatalogReader(events), KeywordEmbeddingModel(), store).execute()

    entries = await _entries_by_id(store)
    assert sorted(entries) == sorted(event.event_id for event in events)
    assert all(entry.listed for entry in entries.values())


async def test_catalog_with_several_pages_gives_every_event() -> None:
    """Req The index is built at startup - Scenario: Catalog with several pages, at use case level: a reader
    that lists 150 events over two pages gives 150 entries."""
    store = InMemoryEventIndexStore()

    await _refresh_index(FixedCatalogReader(numbered_events(150)), KeywordEmbeddingModel(), store).execute()

    assert len(await _entries_by_id(store)) == 150


async def test_new_event_is_indexed_at_the_next_refresh() -> None:
    """Req The index is refreshed periodically - Scenario: New event: an event the catalog lists after a
    refresh is indexed by the next one."""
    reader = FixedCatalogReader(numbered_events(3))
    store = InMemoryEventIndexStore()
    refresh = _refresh_index(reader, KeywordEmbeddingModel(), store)
    await refresh.execute()

    new_event = catalog_event("evt-new", title="Festival de jazz")
    reader.events.append(new_event)
    await refresh.execute()

    entries = await _entries_by_id(store)
    assert entries[EventId("evt-new")].event == new_event
    assert entries[EventId("evt-new")].listed


async def test_changed_event_is_embedded_again_with_its_new_data() -> None:
    """Req The index is refreshed periodically - Scenario: Changed event: when the catalog lists an indexed
    event with a different title, the next refresh embeds it again and the entry holds the new data."""
    reader = FixedCatalogReader([catalog_event("evt-1", title="Noche de rock")])
    model = KeywordEmbeddingModel()
    store = InMemoryEventIndexStore()
    refresh = _refresh_index(reader, model, store)
    await refresh.execute()
    old_vector = (await _entries_by_id(store))[EventId("evt-1")].vector

    changed = catalog_event(
        "evt-1", title="Obra de teatro", description="Una obra clásica.", event_type="THEATER"
    )
    reader.events = [changed]
    model.requests.clear()
    await refresh.execute()

    entry = (await _entries_by_id(store))[EventId("evt-1")]
    assert entry.event == changed
    assert _embedded_texts(model) == [changed.embedding_text()]
    assert entry.vector != old_vector


async def test_event_with_a_new_start_time_keeps_its_vector() -> None:
    """Req The index is refreshed periodically - Scenario: Changed event, for data the model does not receive:
    a new start time updates the entry without asking the embedding model, since the embedded text is the
    same."""
    reader = FixedCatalogReader([catalog_event("evt-1")])
    model = KeywordEmbeddingModel()
    store = InMemoryEventIndexStore()
    refresh = _refresh_index(reader, model, store)
    await refresh.execute()
    old_entry = (await _entries_by_id(store))[EventId("evt-1")]

    moved = catalog_event("evt-1", starts_at=STARTS_AT + timedelta(days=7))
    reader.events = [moved]
    model.requests.clear()
    await refresh.execute()

    entry = (await _entries_by_id(store))[EventId("evt-1")]
    assert entry.event == moved
    assert entry.vector == old_entry.vector
    assert model.requests == []


async def test_refresh_without_changes_sends_no_embedding_request() -> None:
    """Req The index is refreshed periodically - Scenario: Unchanged events: a refresh that finds no change
    sends the embedding model no request."""
    reader = FixedCatalogReader(numbered_events(30))
    model = KeywordEmbeddingModel()
    refresh = _refresh_index(reader, model, InMemoryEventIndexStore())
    await refresh.execute()
    model.requests.clear()

    await refresh.execute()

    assert model.requests == []


async def test_version_changes_when_an_event_is_added() -> None:
    """Req The index has a version - Scenario: Refresh with changes: a refresh that adds an event to the index
    changes the version."""
    reader = FixedCatalogReader(numbered_events(2))
    store = InMemoryEventIndexStore()
    refresh = _refresh_index(reader, KeywordEmbeddingModel(), store)
    await refresh.execute()
    version_before = (await store.current()).version

    reader.events.append(catalog_event("evt-3"))
    await refresh.execute()

    assert (await store.current()).version != version_before


async def test_version_stays_the_same_without_changes() -> None:
    """Req The index has a version - Scenario: Refresh without changes: a refresh that finds no change in the
    catalog keeps the version."""
    store = InMemoryEventIndexStore()
    refresh = _refresh_index(FixedCatalogReader(numbered_events(2)), KeywordEmbeddingModel(), store)
    await refresh.execute()
    version_before = (await store.current()).version

    await refresh.execute()

    assert (await store.current()).version == version_before


async def test_first_refresh_embeds_in_batches_of_20() -> None:
    """Design, Index Refresh: the events are embedded in batches of 20, so 45 new events take requests of 20,
    20 and 5 events."""
    model = KeywordEmbeddingModel()

    await _refresh_index(FixedCatalogReader(numbered_events(45)), model, InMemoryEventIndexStore()).execute()

    assert [len(request) for request in model.requests] == [20, 20, 5]


async def test_only_new_and_changed_events_are_embedded() -> None:
    """Req The index is refreshed periodically - Scenarios: New event; Changed event; Unchanged events,
    together: after one event is added and another changes its title, the next refresh embeds exactly those
    two."""
    events: list[CatalogEvent] = numbered_events(30)
    reader = FixedCatalogReader(events)
    model = KeywordEmbeddingModel()
    refresh = _refresh_index(reader, model, InMemoryEventIndexStore())
    await refresh.execute()

    changed = catalog_event("evt-7", title="Concierto de jazz")
    added = catalog_event("evt-31", title="Partido de fútbol", event_type="SPORTS")
    reader.events = [changed if event.event_id == "evt-7" else event for event in events] + [added]
    model.requests.clear()
    await refresh.execute()

    assert sorted(_embedded_texts(model)) == sorted([changed.embedding_text(), added.embedding_text()])


# Failures (task 3.4): a refresh that cannot read the whole catalog changes nothing; a refresh whose embedding
# fails keeps what it could embed and the previous entries of the rest.

SEARCH = SearchCriteria(limit=10, now=STARTS_AT - timedelta(days=30))


async def test_catalog_unavailable_keeps_the_index() -> None:
    """Req A failed refresh keeps the previous index - Scenario: Catalog unavailable: when the reader fails,
    the refresh raises CatalogUnavailable and the snapshot and its version stay the same."""
    reader = FixedCatalogReader(numbered_events(3))
    store = InMemoryEventIndexStore()
    refresh = _refresh_index(reader, KeywordEmbeddingModel(), store)
    await refresh.execute()
    before = await store.current()

    reader.fail_on_page = 1
    with pytest.raises(CatalogUnavailable):
        await refresh.execute()

    after = await store.current()
    assert after.version == before.version
    assert await after.entries() == await before.entries()


async def test_catalog_failing_halfway_marks_no_event_as_no_longer_listed() -> None:
    """Req A failed refresh keeps the previous index - Scenario: Catalog fails halfway: when the reader
    answers the first page and fails on the second, nothing changes and every event stays listed."""
    reader = FixedCatalogReader(numbered_events(150))
    store = InMemoryEventIndexStore()
    refresh = _refresh_index(reader, KeywordEmbeddingModel(), store)
    await refresh.execute()
    version_before = (await store.current()).version

    reader.fail_on_page = 2
    with pytest.raises(CatalogUnavailable):
        await refresh.execute()

    entries = await _entries_by_id(store)
    assert (await store.current()).version == version_before
    assert len(entries) == 150
    assert all(entry.listed for entry in entries.values())


async def test_embedding_quota_exhausted_keeps_the_embedded_events() -> None:
    """Req Events that cannot be embedded are retried - Scenario: Embedding model quota exhausted: when the
    model fails after 60 of 100 new events, the 60 can be found, and the next refresh embeds only the other
    40."""
    events = numbered_events(100)
    model = KeywordEmbeddingModel(fail_after_events=60)
    store = InMemoryEventIndexStore()
    refresh = _refresh_index(FixedCatalogReader(events), model, store)

    await refresh.execute()

    first_ids = [event.event_id for event in events[:60]]
    assert [entry.event.event_id for entry in await (await store.current()).find(first_ids)] == first_ids
    assert len(await _entries_by_id(store)) == 60

    model.fail_after_events = None
    model.requests.clear()
    await refresh.execute()

    assert len(_embedded_texts(model)) == 40
    assert len(await _entries_by_id(store)) == 100


async def test_changed_event_whose_batch_fails_keeps_its_previous_entry() -> None:
    """Req Events that cannot be embedded are retried: when the batch of a changed event fails, the event
    keeps its previous entry, and the next refresh embeds it with its new data."""
    original = catalog_event("evt-1", title="Noche de rock")
    reader = FixedCatalogReader([original])
    model = KeywordEmbeddingModel()
    store = InMemoryEventIndexStore()
    refresh = _refresh_index(reader, model, store)
    await refresh.execute()

    changed = catalog_event("evt-1", title="Noche de jazz")
    reader.events = [changed]
    model.fail_after_events = 0
    await refresh.execute()

    assert (await _entries_by_id(store))[EventId("evt-1")].event == original

    model.fail_after_events = None
    await refresh.execute()

    assert (await _entries_by_id(store))[EventId("evt-1")].event == changed


async def test_event_no_longer_listed_remains_only_as_history() -> None:
    """Req Events no longer listed remain only as history - Scenario: Event no longer listed: an indexed event
    the catalog no longer lists keeps its entry, marked as no longer listed; most_similar and next_upcoming
    skip it, and find still returns it."""
    gone = catalog_event("evt-gone", title="Concierto de rock")
    kept = catalog_event("evt-kept", title="Concierto de jazz")
    reader = FixedCatalogReader([gone, kept])
    store = InMemoryEventIndexStore()
    refresh = _refresh_index(reader, KeywordEmbeddingModel(), store)
    await refresh.execute()

    reader.events = [kept]
    await refresh.execute()

    snapshot = await store.current()
    entry = (await _entries_by_id(store))[EventId("evt-gone")]
    assert not entry.listed
    assert [event.event_id for event in await snapshot.most_similar(entry.vector, SEARCH)] == ["evt-kept"]
    assert [event.event_id for event in await snapshot.next_upcoming(SEARCH)] == ["evt-kept"]
    assert [found.event.event_id for found in await snapshot.find([EventId("evt-gone")])] == ["evt-gone"]


async def test_event_listed_again_is_recommended_again() -> None:
    """Req Events no longer listed remain only as history, the other way: an event the catalog lists again is
    marked as listed again, with no new embedding request, and the version changes."""
    event = catalog_event("evt-1")
    reader = FixedCatalogReader([event])
    model = KeywordEmbeddingModel()
    store = InMemoryEventIndexStore()
    refresh = _refresh_index(reader, model, store)
    await refresh.execute()
    reader.events = []
    await refresh.execute()
    version_while_unlisted = (await store.current()).version

    reader.events = [event]
    model.requests.clear()
    await refresh.execute()

    assert (await _entries_by_id(store))[EventId("evt-1")].listed
    assert (await store.current()).version != version_while_unlisted
    assert model.requests == []
