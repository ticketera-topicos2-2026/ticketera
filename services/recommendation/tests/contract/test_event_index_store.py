"""Contract tests of the EventIndexStore port, shared by every store (design, Ports and Parallel Work; SR-05).

The suite never names a concrete store: it takes a StoreFactory, which creates a store in a folder of its own
and knows how to make that store unavailable. Task 1.7 runs it against the in-memory store; task 3.10 adds the
Chroma store with one more parameter of `store_factory`, and every test runs for both.

The contract it fixes:
- Every publication has a version strictly higher than the one before; the first, empty snapshot can have any.
- A snapshot never changes, whatever happens to the lists given to publish or returned by entries (SR-05).
- entries() returns the entries in no particular order; vectors are compared approximately, since a store may
  keep them as float32, and events exactly, field by field.
- A search skips entries no longer listed, events started at `now` (an event that starts at `now` has started)
  and excluded events, and only then applies the limit.
- most_similar orders by highest cosine similarity, then earliest starts_at, then event_id; next_upcoming
  orders by earliest starts_at, then event_id.
- find returns the entries in the order of the ids it receives, entries no longer listed included, and skips
  ids it does not hold.
- A store made unavailable raises IndexUnavailable on current() and publish().
"""

import math
from collections.abc import Awaitable, Callable, Iterator, Sequence
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Protocol

import pytest

from recommendation.application.ports import (
    EventIndexStore,
    IndexEntry,
    IndexSnapshot,
    IndexUnavailable,
    SearchCriteria,
)
from recommendation.domain.models import CatalogEvent, EventId, Vector
from recommendation.infrastructure.fakes.behavior import FakeBehavior
from tests.builders import catalog_event

pytestmark = pytest.mark.anyio

NOW = datetime(2027, 3, 1, 12, 0, tzinfo=UTC)
QUERY: Vector = (1.0, 0.0, 0.0)

# Unit vectors whose cosine similarity to QUERY falls from 1.0 to -0.6, with no ties.
RANKED_VECTORS: tuple[Vector, ...] = (
    (1.0, 0.0, 0.0),
    (0.8, 0.6, 0.0),
    (0.6, 0.8, 0.0),
    (0.0, 1.0, 0.0),
    (-0.6, 0.8, 0.0),
)


class StoreFactory(Protocol):
    """Creates the stores the suite runs against, and makes one of them unavailable."""

    def create(self) -> EventIndexStore: ...

    def make_unavailable(self, store: EventIndexStore) -> None: ...

    def close(self) -> None: ...


class InMemoryStoreFactory:
    """The in-memory store of task 1.7. It needs no folder; it fails when its mode is FAIL."""

    def create(self) -> EventIndexStore:
        from recommendation.infrastructure.fakes.index_store import InMemoryEventIndexStore

        return InMemoryEventIndexStore()

    def make_unavailable(self, store: EventIndexStore) -> None:
        from recommendation.infrastructure.fakes.index_store import InMemoryEventIndexStore

        assert isinstance(store, InMemoryEventIndexStore)
        store.mode = FakeBehavior.FAIL

    def close(self) -> None:
        pass


class ChromaStoreFactory:
    """The Chroma store of task 3.11, in a temporary folder, never the volume (design, Index Refresh). It is
    made unavailable by putting a file where its folder should be, so Chroma cannot open it."""

    def __init__(self, folder: Path) -> None:
        self._path = folder / "index"

    def create(self) -> EventIndexStore:
        from recommendation.infrastructure.chroma_index_store import ChromaEventIndexStore

        return ChromaEventIndexStore(path=self._path, model_id="keyword@3")

    def make_unavailable(self, store: EventIndexStore) -> None:
        self._path.write_text("not an index")

    def close(self) -> None:
        from chromadb.api.shared_system_client import SharedSystemClient

        SharedSystemClient.clear_system_cache()


def _in_memory(folder: Path) -> StoreFactory:
    return InMemoryStoreFactory()


def _chroma(folder: Path) -> StoreFactory:
    return ChromaStoreFactory(folder)


@pytest.fixture(params=[pytest.param(_in_memory, id="memory"), pytest.param(_chroma, id="chroma")])
def store_factory(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[StoreFactory]:
    """One factory per store; each gets an empty folder of its own, which only a persistent store uses."""
    make_factory: Callable[[Path], StoreFactory] = request.param
    factory = make_factory(tmp_path)
    yield factory
    factory.close()


def _entry(
    event_id: str,
    *,
    vector: Vector = QUERY,
    starts_at: datetime = NOW + timedelta(days=1),
    listed: bool = True,
) -> IndexEntry:
    return IndexEntry(event=catalog_event(event_id, starts_at=starts_at), vector=vector, listed=listed)


def _ranked(count: int) -> list[IndexEntry]:
    """Entries evt-1 to evt-<count>, ranked in that order by both searches: each is less similar to QUERY and
    starts one hour later than the one before."""
    return [
        _entry(f"evt-{rank}", vector=RANKED_VECTORS[rank - 1], starts_at=NOW + timedelta(hours=rank))
        for rank in range(1, count + 1)
    ]


def _criteria(limit: int = 5, excluded_ids: frozenset[EventId] = frozenset()) -> SearchCriteria:
    return SearchCriteria(limit=limit, now=NOW, excluded_ids=excluded_ids)


def _ids(events: Sequence[CatalogEvent]) -> list[str]:
    return [event.event_id for event in events]


def _assert_same_entries(actual: Sequence[IndexEntry], expected: Sequence[IndexEntry]) -> None:
    """Same entries in the same order: events and listed exactly, vectors approximately."""
    assert [(entry.event, entry.listed) for entry in actual] == [
        (entry.event, entry.listed) for entry in expected
    ]
    for actual_entry, expected_entry in zip(actual, expected, strict=True):
        assert len(actual_entry.vector) == len(expected_entry.vector)
        assert all(
            math.isclose(got, want, rel_tol=1e-6, abs_tol=1e-6)
            for got, want in zip(actual_entry.vector, expected_entry.vector, strict=True)
        )


def _by_id(entries: Sequence[IndexEntry]) -> list[IndexEntry]:
    return sorted(entries, key=lambda entry: entry.event.event_id)


Search = Callable[[IndexSnapshot, SearchCriteria], Awaitable[list[CatalogEvent]]]


async def _most_similar(snapshot: IndexSnapshot, criteria: SearchCriteria) -> list[CatalogEvent]:
    return await snapshot.most_similar(QUERY, criteria)


async def _next_upcoming(snapshot: IndexSnapshot, criteria: SearchCriteria) -> list[CatalogEvent]:
    return await snapshot.next_upcoming(criteria)


both_searches = pytest.mark.parametrize(
    "search",
    [pytest.param(_most_similar, id="most_similar"), pytest.param(_next_upcoming, id="next_upcoming")],
)


# Versions and snapshots


async def test_first_current_is_an_empty_snapshot(store_factory: StoreFactory) -> None:
    """Design, Domain Model (EventIndex): before the first refresh the index exists and holds no entry."""
    store = store_factory.create()

    snapshot = await store.current()

    assert await snapshot.entries() == []


async def test_publish_returns_a_snapshot_with_a_higher_version(store_factory: StoreFactory) -> None:
    """Req The index has a version - Scenario: Refresh with changes, at store level: each publication has a
    version strictly higher than the one before."""
    store = store_factory.create()
    empty = await store.current()

    first = await store.publish([_entry("evt-1")])
    second = await store.publish([_entry("evt-1"), _entry("evt-2")])

    assert empty.version < first.version < second.version


async def test_published_snapshot_becomes_current(store_factory: StoreFactory) -> None:
    """Design, Ports and Parallel Work: publish writes a new version and makes it current."""
    store = store_factory.create()
    await store.publish([_entry("evt-1")])
    published = await store.publish([_entry("evt-2"), _entry("evt-3")])

    current = await store.current()

    assert current.version == published.version
    _assert_same_entries(_by_id(await current.entries()), [_entry("evt-2"), _entry("evt-3")])


async def test_publish_leaves_the_earlier_snapshot_unchanged(store_factory: StoreFactory) -> None:
    """SR-05: a snapshot never changes, so a request that took it before a refresh reads the same entries
    after it."""
    store = store_factory.create()
    first = await store.publish([_entry("evt-1")])
    first_version = first.version

    await store.publish([_entry("evt-2"), _entry("evt-3")])

    assert first.version == first_version
    _assert_same_entries(await first.entries(), [_entry("evt-1")])


async def test_entries_keep_every_field_of_the_event(store_factory: StoreFactory) -> None:
    """Design, Domain Model (IndexEntry): the store gives back every field of the event, its vector and
    whether it is listed, so a refresh can compare them with the catalog."""
    store = store_factory.create()
    event = catalog_event(
        "evt-1",
        title="Festival de Jazz «Otoño»",
        event_type="FESTIVAL",
        description="Tres noches de jazz en el río.\nCon invitados.",
        participants=("Cuarteto Sur", "Ana Pérez"),
        starts_at=datetime(2027, 4, 2, 20, 30, tzinfo=timezone(timedelta(hours=-3))),
    )
    entry = IndexEntry(event=event, vector=(0.6, 0.8, 0.0), listed=True)

    snapshot = await store.publish([entry])

    [stored] = await snapshot.entries()
    _assert_same_entries([stored], [entry])
    assert stored.event.starts_at.utcoffset() is not None


async def test_entries_include_entries_no_longer_listed(store_factory: StoreFactory) -> None:
    """Req Events no longer listed remain only as history, at store level: the store keeps them."""
    store = store_factory.create()
    entries = [_entry("evt-1"), _entry("evt-2", listed=False)]

    snapshot = await store.publish(entries)

    _assert_same_entries(_by_id(await snapshot.entries()), entries)


async def test_changing_the_published_list_does_not_change_the_snapshot(store_factory: StoreFactory) -> None:
    """SR-05: the snapshot does not share the list given to publish."""
    store = store_factory.create()
    entries = [_entry("evt-1"), _entry("evt-2")]
    snapshot = await store.publish(entries)

    entries.append(_entry("evt-3"))
    del entries[0]

    _assert_same_entries(_by_id(await snapshot.entries()), [_entry("evt-1"), _entry("evt-2")])
    _assert_same_entries(_by_id(await (await store.current()).entries()), [_entry("evt-1"), _entry("evt-2")])


async def test_changing_the_returned_entries_does_not_change_the_snapshot(
    store_factory: StoreFactory,
) -> None:
    """SR-05: entries() returns a list of its own, so a caller that changes it does not change the
    snapshot."""
    store = store_factory.create()
    snapshot = await store.publish([_entry("evt-1"), _entry("evt-2")])

    returned = await snapshot.entries()
    returned.clear()

    _assert_same_entries(_by_id(await snapshot.entries()), [_entry("evt-1"), _entry("evt-2")])


# Searches: each runs for most_similar and next_upcoming


@both_searches
async def test_search_skips_entries_no_longer_listed(store_factory: StoreFactory, search: Search) -> None:
    """Req Events no longer listed remain only as history - Scenario: Event no longer listed, at store level:
    an entry no longer listed is never a candidate."""
    store = store_factory.create()
    [first, second] = _ranked(2)
    snapshot = await store.publish([IndexEntry(first.event, first.vector, listed=False), second])

    assert _ids(await search(snapshot, _criteria())) == ["evt-2"]


@both_searches
async def test_search_skips_events_started_at_the_criteria_time(
    store_factory: StoreFactory, search: Search
) -> None:
    """Req Past and already bought events are never recommended - Scenario: Event that started after the last
    refresh, at store level: an event that starts at `now` has started; one a second later has not."""
    store = store_factory.create()
    snapshot = await store.publish(
        [
            _entry("evt-1", vector=RANKED_VECTORS[0], starts_at=NOW),
            _entry("evt-2", vector=RANKED_VECTORS[1], starts_at=NOW + timedelta(seconds=1)),
            _entry("evt-3", vector=RANKED_VECTORS[2], starts_at=NOW - timedelta(days=1)),
        ]
    )

    assert _ids(await search(snapshot, _criteria())) == ["evt-2"]


@both_searches
async def test_search_skips_excluded_events(store_factory: StoreFactory, search: Search) -> None:
    """Req Past and already bought events are never recommended - Scenario: Event already bought, at store
    level: the excluded ids are never candidates."""
    store = store_factory.create()
    snapshot = await store.publish(_ranked(3))

    found = await search(snapshot, _criteria(excluded_ids=frozenset({EventId("evt-1"), EventId("evt-3")})))

    assert _ids(found) == ["evt-2"]


@both_searches
async def test_search_honors_the_limit(store_factory: StoreFactory, search: Search) -> None:
    """Design, Ports and Parallel Work (SearchCriteria): a search returns at most `limit` events, the first
    in its order."""
    store = store_factory.create()
    snapshot = await store.publish(_ranked(4))

    assert _ids(await search(snapshot, _criteria(limit=2))) == ["evt-1", "evt-2"]


@both_searches
async def test_search_filters_before_limiting(store_factory: StoreFactory, search: Search) -> None:
    """Design, Ports and Parallel Work (SearchCriteria): the filters apply before the limit, so when the
    first-ranked entries are no longer listed, started at `now` or excluded, the limit still returns the next
    ones."""
    store = store_factory.create()
    first, second, third, fourth, fifth = _ranked(5)
    snapshot = await store.publish(
        [
            IndexEntry(first.event, first.vector, listed=False),
            _entry("evt-2", vector=second.vector, starts_at=NOW),
            third,
            fourth,
            fifth,
        ]
    )

    found = await search(snapshot, _criteria(limit=2, excluded_ids=frozenset({EventId("evt-3")})))

    assert _ids(found) == ["evt-4", "evt-5"]


@both_searches
async def test_search_returns_fewer_events_than_the_limit(
    store_factory: StoreFactory, search: Search
) -> None:
    """Req A CLIENT gets a short list of recommended events - Scenario: Fewer than 5 candidates, at store
    level: with 2 candidates and a limit of 5, the search returns those 2."""
    store = store_factory.create()
    snapshot = await store.publish(_ranked(2))

    assert _ids(await search(snapshot, _criteria(limit=5))) == ["evt-1", "evt-2"]


@both_searches
async def test_search_of_an_empty_snapshot_finds_nothing(store_factory: StoreFactory, search: Search) -> None:
    """Req A CLIENT gets a short list of recommended events - Scenario: Empty index, at store level."""
    store = store_factory.create()

    assert await search(await store.current(), _criteria()) == []


# Ordering


async def test_most_similar_orders_by_similarity(store_factory: StoreFactory) -> None:
    """Design, Ports and Parallel Work: most_similar returns the events by highest cosine similarity to the
    vector, whatever the order they were published in."""
    store = store_factory.create()
    entries = [
        _entry("evt-1", vector=RANKED_VECTORS[2], starts_at=NOW + timedelta(hours=1)),
        _entry("evt-2", vector=RANKED_VECTORS[0], starts_at=NOW + timedelta(hours=3)),
        _entry("evt-3", vector=RANKED_VECTORS[4], starts_at=NOW + timedelta(hours=2)),
        _entry("evt-4", vector=RANKED_VECTORS[1], starts_at=NOW + timedelta(hours=5)),
    ]
    snapshot = await store.publish(entries)

    found = await snapshot.most_similar(QUERY, _criteria())

    assert _ids(found) == ["evt-2", "evt-4", "evt-1", "evt-3"]


async def test_most_similar_breaks_ties_by_start_time_then_event_id(store_factory: StoreFactory) -> None:
    """Design, Ports and Parallel Work: KeywordEmbeddingModel gives the same vector to events with the same
    keywords, so most_similar orders events of equal similarity by earliest starts_at, then by event_id."""
    store = store_factory.create()
    expected = [
        _entry("evt-z", vector=RANKED_VECTORS[0], starts_at=NOW + timedelta(hours=5)),
        _entry("evt-c", vector=RANKED_VECTORS[1], starts_at=NOW + timedelta(hours=1)),
        _entry("evt-a", vector=RANKED_VECTORS[1], starts_at=NOW + timedelta(hours=2)),
        _entry("evt-b", vector=RANKED_VECTORS[1], starts_at=NOW + timedelta(hours=2)),
        _entry("evt-d", vector=RANKED_VECTORS[3], starts_at=NOW + timedelta(minutes=30)),
    ]
    snapshot = await store.publish(list(reversed(expected)))

    found = await snapshot.most_similar(QUERY, _criteria())

    assert _ids(found) == ["evt-z", "evt-c", "evt-a", "evt-b", "evt-d"]


async def test_next_upcoming_orders_by_start_time(store_factory: StoreFactory) -> None:
    """Design, Ports and Parallel Work: next_upcoming returns the events that start soonest first, whatever
    the order they were published in."""
    store = store_factory.create()
    entries = [
        _entry("evt-1", starts_at=NOW + timedelta(days=3)),
        _entry("evt-2", starts_at=NOW + timedelta(hours=2)),
        _entry("evt-3", starts_at=NOW + timedelta(days=30)),
        _entry("evt-4", starts_at=NOW + timedelta(minutes=5)),
    ]
    snapshot = await store.publish(entries)

    found = await snapshot.next_upcoming(_criteria())

    assert _ids(found) == ["evt-4", "evt-2", "evt-1", "evt-3"]


async def test_next_upcoming_breaks_ties_by_event_id(store_factory: StoreFactory) -> None:
    """Design, Ports and Parallel Work: next_upcoming orders events that start at the same time by
    event_id."""
    store = store_factory.create()
    expected = [
        _entry("evt-c", starts_at=NOW + timedelta(hours=1)),
        _entry("evt-a", starts_at=NOW + timedelta(hours=2)),
        _entry("evt-b", starts_at=NOW + timedelta(hours=2)),
        _entry("evt-d", starts_at=NOW + timedelta(hours=3)),
    ]
    snapshot = await store.publish(list(reversed(expected)))

    found = await snapshot.next_upcoming(_criteria())

    assert _ids(found) == ["evt-c", "evt-a", "evt-b", "evt-d"]


# find


async def test_find_returns_entries_no_longer_listed(store_factory: StoreFactory) -> None:
    """Req Events no longer listed remain only as history - Scenario: Past event in the history, at store
    level: find still returns an entry no longer listed, so it keeps counting as history."""
    store = store_factory.create()
    gone = _entry("evt-1", listed=False)
    snapshot = await store.publish([gone, _entry("evt-2")])

    _assert_same_entries(await snapshot.find([EventId("evt-1")]), [gone])


async def test_find_keeps_the_order_of_the_ids_and_skips_unknown_ones(store_factory: StoreFactory) -> None:
    """SR-11: find returns the entries in the order of the ids it receives, so the use case can take the
    titles of the most recent bought events; it skips ids the index does not hold."""
    store = store_factory.create()
    entries = [_entry("evt-1"), _entry("evt-2"), _entry("evt-3")]
    snapshot = await store.publish(entries)

    found = await snapshot.find([EventId("evt-3"), EventId("evt-unknown"), EventId("evt-1")])

    _assert_same_entries(found, [entries[2], entries[0]])


# Failure


async def test_unavailable_store_raises_on_current(store_factory: StoreFactory) -> None:
    """Design, Ports and Parallel Work: a store that cannot be read raises IndexUnavailable."""
    store = store_factory.create()
    store_factory.make_unavailable(store)

    with pytest.raises(IndexUnavailable):
        await store.current()


async def test_unavailable_store_raises_on_publish(store_factory: StoreFactory) -> None:
    """Design, Ports and Parallel Work: a store that cannot be written raises IndexUnavailable."""
    store = store_factory.create()
    store_factory.make_unavailable(store)

    with pytest.raises(IndexUnavailable):
        await store.publish([_entry("evt-1")])
