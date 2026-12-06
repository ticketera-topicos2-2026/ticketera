"""RefreshIndex: brings the index up to date with the public catalog (spec event-indexing; design, Index
Refresh).

It reads every listed event, embeds the new ones and those whose embedded text changed in batches of 20, and
publishes a new snapshot only when the index changed, so the version stays the same otherwise.
"""

from collections.abc import Sequence

from recommendation.application.ports import (
    CatalogReader,
    EmbeddingModel,
    EventIndexStore,
    IndexEntry,
    IndexSnapshot,
)
from recommendation.domain.event_index import EventIndex
from recommendation.domain.models import CatalogEvent, EventId, Vector

EMBEDDING_BATCH_SIZE = 20


class RefreshIndex:
    def __init__(
        self, *, catalog: CatalogReader, embedding_model: EmbeddingModel, store: EventIndexStore
    ) -> None:
        self._catalog = catalog
        self._embedding_model = embedding_model
        self._store = store

    async def execute(self) -> IndexSnapshot:
        """Refreshes the index and returns the current snapshot afterwards."""
        listed = await self._catalog.list_events()
        snapshot = await self._store.current()
        index = EventIndex(await snapshot.entries())
        vectors = await self._embed(index.to_embed(listed))
        refreshed = index.refresh(listed, vectors)
        if not refreshed.changed:
            return snapshot
        return await self._store.publish(
            [IndexEntry(entry.event, entry.vector, entry.listed) for entry in refreshed.entries]
        )

    async def _embed(self, events: Sequence[CatalogEvent]) -> dict[EventId, Vector]:
        vectors: dict[EventId, Vector] = {}
        for start in range(0, len(events), EMBEDDING_BATCH_SIZE):
            batch = events[start : start + EMBEDDING_BATCH_SIZE]
            batch_vectors = await self._embedding_model.embed_events(batch)
            vectors.update(zip((event.event_id for event in batch), batch_vectors, strict=True))
        return vectors
