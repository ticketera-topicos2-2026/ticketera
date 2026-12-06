"""InMemoryEventIndexStore: the in-memory index that B and C build on until the Chroma store exists (SR-05,
SR-06).

It meets the contract of tests/contract/test_event_index_store.py: each publication is a new, immutable
snapshot with a higher version; a search filters, then orders with the agreed tie-breaks, then applies the
limit.
"""

import math
from collections.abc import Callable, Sequence
from typing import Any

from recommendation.application.ports import IndexEntry, IndexUnavailable, SearchCriteria
from recommendation.domain.models import CatalogEvent, EventId, Vector
from recommendation.infrastructure.fakes.behavior import FakeBehavior

FIRST_VERSION = 0


class InMemoryIndexSnapshot:
    """One version of the index. It keeps its entries in a tuple of frozen entries, so it never changes."""

    def __init__(self, version: int, entries: Sequence[IndexEntry]) -> None:
        self._version = version
        self._entries = tuple(entries)

    @property
    def version(self) -> int:
        return self._version

    async def entries(self) -> list[IndexEntry]:
        return list(self._entries)

    async def find(self, event_ids: Sequence[EventId]) -> list[IndexEntry]:
        by_id = {entry.event.event_id: entry for entry in self._entries}
        return [by_id[event_id] for event_id in event_ids if event_id in by_id]

    async def most_similar(self, vector: Vector, criteria: SearchCriteria) -> list[CatalogEvent]:
        def rank(entry: IndexEntry) -> tuple[Any, ...]:
            return (-_cosine_similarity(entry.vector, vector), entry.event.starts_at, entry.event.event_id)

        return self._search(criteria, rank)

    async def next_upcoming(self, criteria: SearchCriteria) -> list[CatalogEvent]:
        def rank(entry: IndexEntry) -> tuple[Any, ...]:
            return (entry.event.starts_at, entry.event.event_id)

        return self._search(criteria, rank)

    def _search(
        self, criteria: SearchCriteria, rank: Callable[[IndexEntry], tuple[Any, ...]]
    ) -> list[CatalogEvent]:
        """Filters first, then orders, then applies the limit."""
        candidates = sorted((entry for entry in self._entries if _is_candidate(entry, criteria)), key=rank)
        return [entry.event for entry in candidates[: criteria.limit]]


class InMemoryEventIndexStore:
    """Holds the current snapshot. With `mode` FAIL, current and publish raise IndexUnavailable; `mode` stays
    mutable, like the other fakes."""

    def __init__(self, *, mode: FakeBehavior = FakeBehavior.ANSWER) -> None:
        self.mode = mode
        self._current = InMemoryIndexSnapshot(FIRST_VERSION, ())

    async def current(self) -> InMemoryIndexSnapshot:
        self._fail_if_unavailable()
        return self._current

    async def publish(self, entries: Sequence[IndexEntry]) -> InMemoryIndexSnapshot:
        self._fail_if_unavailable()
        self._current = InMemoryIndexSnapshot(self._current.version + 1, entries)
        return self._current

    def _fail_if_unavailable(self) -> None:
        if self.mode is FakeBehavior.FAIL:
            raise IndexUnavailable("the in-memory index store is set to fail")


def _is_candidate(entry: IndexEntry, criteria: SearchCriteria) -> bool:
    """Listed, not started at the criteria's time (an event that starts at `now` has started), and not
    excluded."""
    return (
        entry.listed
        and entry.event.starts_at > criteria.now
        and entry.event.event_id not in criteria.excluded_ids
    )


def _cosine_similarity(left: Vector, right: Vector) -> float:
    norms = math.hypot(*left) * math.hypot(*right)
    if norms == 0:
        return 0.0
    return sum(a * b for a, b in zip(left, right, strict=True)) / norms
