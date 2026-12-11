"""EventIndex: the rules of a refresh of the index (design, Domain Model and Index Refresh).

Pure Python, with no framework (D-33). The entries it reads are those of one snapshot, written by one store
that is opened for one embedding model (SR-03, task 3.12), and a refresh embeds with that model only, so every
vector of an index comes from the same model.

The rules:
- An event is embedded again only when its embedded text changed; an event whose start time or venue changed
  keeps its vector and takes the new data.
- An event the catalog no longer lists keeps its entry, marked as no longer listed, so it still counts as
  history (Req Events no longer listed remain only as history).
- An event whose embedding failed keeps its previous entry, if any, and is embedded at the next refresh (Req
  Events that cannot be embedded are retried).
- The refresh changes the index, and so its version, only when an entry is added, changed or no longer listed
  (Req The index has a version).
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from recommendation.domain.models import CatalogEvent, EventId, Vector


class IndexedEvent(Protocol):
    """What the index holds for an event: the event, its vector and whether the catalog still lists it."""

    @property
    def event(self) -> CatalogEvent: ...

    @property
    def vector(self) -> Vector: ...

    @property
    def listed(self) -> bool: ...


@dataclass(frozen=True)
class RefreshedEntry:
    """An entry of the index after a refresh."""

    event: CatalogEvent
    vector: Vector
    listed: bool


@dataclass(frozen=True)
class RefreshedIndex:
    """The entries after a refresh, and whether any was added, changed or is no longer listed."""

    entries: tuple[RefreshedEntry, ...]
    changed: bool


class EventIndex:
    """The entries of the current snapshot, by event id."""

    def __init__(self, entries: Iterable[IndexedEvent]) -> None:
        self._entries = {entry.event.event_id: entry for entry in entries}

    def to_embed(self, listed: Sequence[CatalogEvent]) -> list[CatalogEvent]:
        """The listed events that are new or whose embedded text changed, in the catalog's order."""
        return [event for event in listed if self._needs_embedding(event)]

    def refresh(self, listed: Sequence[CatalogEvent], vectors: Mapping[EventId, Vector]) -> RefreshedIndex:
        """The index after a refresh that read `listed` and embedded the events in `vectors`. An event of
        to_embed missing from `vectors` failed: it keeps its previous entry, or stays out if it had none."""
        entries: list[RefreshedEntry] = []
        changed = False
        for event in listed:
            current = self._entries.get(event.event_id)
            vector = vectors.get(event.event_id)
            if vector is not None:
                entries.append(RefreshedEntry(event, vector, listed=True))
                changed = True
            elif current is None:
                continue
            elif self._needs_embedding(event):
                entries.append(RefreshedEntry(current.event, current.vector, listed=True))
                changed = changed or not current.listed
            else:
                entries.append(RefreshedEntry(event, current.vector, listed=True))
                changed = changed or event != current.event or not current.listed
        listed_ids = {event.event_id for event in listed}
        for event_id, current in self._entries.items():
            if event_id not in listed_ids:
                entries.append(RefreshedEntry(current.event, current.vector, listed=False))
                changed = changed or current.listed
        return RefreshedIndex(tuple(entries), changed)

    def _needs_embedding(self, event: CatalogEvent) -> bool:
        current = self._entries.get(event.event_id)
        return current is None or current.event.embedding_text() != event.embedding_text()
