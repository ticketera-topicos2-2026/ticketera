"""ChromaEventIndexStore: the EventIndexStore port over Chroma embedded in a folder (SR-03, SR-05, SR-15).

Every version of the index is a collection of its own, whose metadata names the embedding model, the version
and whether the collection is ready. A collection is marked ready only after every entry is written, and
nothing writes to it again, so a request never reads half a refresh. After a swap the store keeps the current
version and the previous one, which requests in progress may still read, and deletes the older ones.

The folder opens on first use, never when the store is created, so a damaged folder makes /health answer 503
instead of stopping the process; an open that failed is tried again on the next use. When it opens, the store
deletes unfinished collections, left by a process stopped during a write, and uses the newest ready collection
of its own embedding model. It never reads a collection of another model, so embeddings of different models
are never mixed.

Chroma is synchronous, so every call runs in a worker thread and the event loop keeps serving requests. A
search asks Chroma for every candidate and applies the agreed order and the limit itself: Chroma orders only
by distance, and the contract breaks ties by start time and event id.
"""

import asyncio
import hashlib
import json
import os
from collections.abc import Callable, Iterator, Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import cast

import chromadb
from chromadb.api import ClientAPI
from chromadb.api.collection_configuration import CreateCollectionConfiguration
from chromadb.api.models.Collection import Collection
from chromadb.api.types import GetResult, Where
from chromadb.config import Settings
from chromadb.errors import ChromaError

from recommendation.application.ports import IndexEntry, IndexUnavailable, SearchCriteria
from recommendation.domain.models import CatalogEvent, EventId, Vector, Venue

FIRST_VERSION = 0
COLLECTION_PREFIX = "events"
# Cosine distance, so Chroma ranks by the cosine similarity of the contract.
COLLECTION_CONFIGURATION: CreateCollectionConfiguration = {"hnsw": {"space": "cosine"}}
# What Chroma raises when a folder cannot be opened, read or written, or holds data that cannot be read.
CHROMA_FAILURES = (ChromaError, OSError, ValueError)


async def _run[T](call: Callable[[], T]) -> T:
    """Runs a Chroma call in a worker thread; any failure of Chroma or the folder becomes IndexUnavailable."""
    try:
        return await asyncio.to_thread(call)
    except CHROMA_FAILURES as error:
        raise IndexUnavailable(f"the index could not be used: {type(error).__name__}") from error


class ChromaIndexSnapshot:
    """One version of the index: a ready collection, which nothing writes to again, or no collection at all
    before the first publication."""

    def __init__(self, version: int, collection: Collection | None) -> None:
        self._version = version
        self._collection = collection

    @property
    def version(self) -> int:
        return self._version

    async def entries(self) -> list[IndexEntry]:
        collection = self._collection
        if collection is None:
            return []
        return _entries(await _run(lambda: collection.get(include=["embeddings", "documents", "metadatas"])))

    async def find(self, event_ids: Sequence[EventId]) -> list[IndexEntry]:
        collection = self._collection
        unique_ids = list(dict.fromkeys(event_ids))
        if collection is None or not unique_ids:
            return []
        result = await _run(
            lambda: collection.get(
                ids=[str(event_id) for event_id in unique_ids],
                include=["embeddings", "documents", "metadatas"],
            )
        )
        by_id = {entry.event.event_id: entry for entry in _entries(result)}
        return [by_id[event_id] for event_id in event_ids if event_id in by_id]

    async def most_similar(self, vector: Vector, criteria: SearchCriteria) -> list[CatalogEvent]:
        collection = self._collection
        if collection is None:
            return []

        def query() -> list[tuple[float, CatalogEvent]]:
            count = collection.count()
            if count == 0:
                return []
            result = collection.query(
                query_embeddings=_embeddings([vector]),
                n_results=count,
                where=_where(criteria),
                include=["documents", "distances"],
            )
            documents = (result["documents"] or [[]])[0]
            distances = (result["distances"] or [[]])[0]
            return [
                (distance, _event(document)) for distance, document in zip(distances, documents, strict=True)
            ]

        found = await _run(query)
        found.sort(key=lambda candidate: (candidate[0], candidate[1].starts_at, candidate[1].event_id))
        return [event for _, event in found[: criteria.limit]]

    async def next_upcoming(self, criteria: SearchCriteria) -> list[CatalogEvent]:
        collection = self._collection
        if collection is None:
            return []
        result = await _run(lambda: collection.get(where=_where(criteria), include=["documents"]))
        events = sorted(
            (_event(document) for document in result["documents"] or []),
            key=lambda event: (event.starts_at, event.event_id),
        )
        return events[: criteria.limit]


@dataclass(frozen=True)
class _Version:
    """What the metadata of a collection says about the index version it holds."""

    name: str
    model_id: str
    version: int
    ready: bool

    @classmethod
    def of(cls, collection: Collection) -> "_Version | None":
        """The version a collection holds, or None for a collection this store did not write."""
        metadata = collection.metadata or {}
        model_id, version, ready = metadata.get("model_id"), metadata.get("version"), metadata.get("ready")
        if not isinstance(model_id, str) or not isinstance(version, int) or not isinstance(ready, bool):
            return None
        return cls(name=collection.name, model_id=model_id, version=version, ready=ready)


class ChromaEventIndexStore:
    """The index of one embedding model in a Chroma folder. Only one process writes to a folder (design,
    Index Refresh: One writer); within it, publications take turns and searches never wait for them."""

    def __init__(self, *, path: Path, model_id: str) -> None:
        self._path = path
        self._model_id = model_id
        model_key = hashlib.sha256(model_id.encode()).hexdigest()[:16]
        self._name_prefix = f"{COLLECTION_PREFIX}-{model_key}-"
        self._client: ClientAPI | None = None
        self._current: ChromaIndexSnapshot | None = None
        self._opening: asyncio.Task[tuple[ClientAPI, ChromaIndexSnapshot]] | None = None
        self._lock = asyncio.Lock()

    def __repr__(self) -> str:
        return f"ChromaEventIndexStore(path={str(self._path)!r}, model_id={self._model_id!r})"

    async def current(self) -> ChromaIndexSnapshot:
        _, current = await self._open()
        return current

    async def publish(self, entries: Sequence[IndexEntry]) -> ChromaIndexSnapshot:
        written = tuple(entries)
        async with self._lock:
            client, previous = await self._open()
            version = previous.version + 1
            collection = await _run(lambda: self._write(client, version, written))
            self._current = ChromaIndexSnapshot(version, collection)
            # The new version is already current, so a failed cleanup does not fail the publication; the next
            # swap deletes what this one left.
            with suppress(IndexUnavailable):
                await _run(lambda: self._delete_versions_older_than(client, previous.version))
            return self._current

    async def _open(self) -> tuple[ClientAPI, ChromaIndexSnapshot]:
        """The client and the current snapshot, opening the folder if it is not open yet.

        The open runs in a task of its own that every caller shares, so a caller that gives up, such as
        /health after 2 seconds, does not cancel it: the open goes on, and the next caller uses it instead of
        opening the folder again (SR-07, SR-15). An open that failed is forgotten, so the next caller tries
        again."""
        if self._client is not None and self._current is not None:
            return self._client, self._current
        if self._opening is None:
            self._opening = asyncio.create_task(_run(self._open_folder))
            self._opening.add_done_callback(self._opened)
        client, current = await asyncio.shield(self._opening)
        if self._client is None or self._current is None:
            self._client, self._current = client, current
            return client, current
        return self._client, self._current

    def _opened(self, opening: asyncio.Task[tuple[ClientAPI, ChromaIndexSnapshot]]) -> None:
        """Keeps what an open gave, even when every caller gave up on it, and forgets the open."""
        self._opening = None
        if opening.cancelled() or opening.exception() is not None:
            return
        if self._client is None or self._current is None:
            self._client, self._current = opening.result()

    def _open_folder(self) -> tuple[ClientAPI, ChromaIndexSnapshot]:
        client = self._new_client()
        newest: _Version | None = None
        for version in self._versions(client):
            if not version.ready:
                client.delete_collection(version.name)
            elif version.model_id == self._model_id and (newest is None or version.version > newest.version):
                newest = version
        if newest is None:
            return client, ChromaIndexSnapshot(FIRST_VERSION, None)
        collection = client.get_collection(newest.name, embedding_function=None)
        return client, ChromaIndexSnapshot(newest.version, collection)

    def _new_client(self) -> ClientAPI:
        """A client of the folder, which is created if missing. Chroma opens only a folder it can use: when
        an open fails, chromadb 1.5.9 hides the cause behind an AttributeError raised while it cleans up."""
        self._path.mkdir(exist_ok=True)
        if not os.access(self._path, os.R_OK | os.W_OK | os.X_OK):
            raise PermissionError(f"the index folder cannot be used: {self._path}")
        try:
            return chromadb.PersistentClient(
                path=str(self._path), settings=Settings(anonymized_telemetry=False)
            )
        except AttributeError as error:
            raise OSError("Chroma could not open the index folder") from error

    def _write(self, client: ClientAPI, version: int, entries: Sequence[IndexEntry]) -> Collection:
        """Writes a version as a new collection and marks it ready once every entry is in it. A version that
        fails is deleted, as is one left with the same name by an earlier failure."""
        name = f"{self._name_prefix}{version:010d}"
        metadata: dict[str, str | int | float | bool] = {
            "model_id": self._model_id,
            "version": version,
            "ready": False,
        }
        with suppress(*CHROMA_FAILURES):
            client.delete_collection(name)
        collection = client.create_collection(
            name, configuration=COLLECTION_CONFIGURATION, metadata=metadata, embedding_function=None
        )
        try:
            for batch in _batches(entries, client.get_max_batch_size()):
                collection.add(
                    ids=[entry.event.event_id for entry in batch],
                    embeddings=_embeddings([entry.vector for entry in batch]),
                    documents=[_document(entry.event) for entry in batch],
                    metadatas=[_metadata(entry) for entry in batch],
                )
            collection.modify(metadata={**metadata, "ready": True})
        except BaseException:
            with suppress(*CHROMA_FAILURES):
                client.delete_collection(name)
            raise
        return collection

    def _delete_versions_older_than(self, client: ClientAPI, version: int) -> None:
        for stored in self._versions(client):
            if stored.model_id == self._model_id and stored.ready and stored.version < version:
                client.delete_collection(stored.name)

    def _versions(self, client: ClientAPI) -> Iterator[_Version]:
        for collection in client.list_collections():
            version = _Version.of(collection)
            if version is not None:
                yield version


def _batches(entries: Sequence[IndexEntry], size: int) -> Iterator[Sequence[IndexEntry]]:
    for start in range(0, len(entries), size):
        yield entries[start : start + size]


def _embeddings(vectors: Sequence[Vector]) -> list[Sequence[float] | Sequence[int]]:
    """Vectors as lists, since Chroma refuses tuples."""
    return [list(vector) for vector in vectors]


def _where(criteria: SearchCriteria) -> Where:
    """Listed, not started at the criteria time (an event that starts at `now` has started), not excluded."""
    conditions: list[Where] = [
        {"listed": True},
        cast(Where, {"starts_at": {"$gt": criteria.now.timestamp()}}),
    ]
    if criteria.excluded_ids:
        conditions.append(cast(Where, {"event_id": {"$nin": sorted(criteria.excluded_ids)}}))
    return {"$and": conditions}


def _metadata(entry: IndexEntry) -> dict[str, str | float | bool]:
    """What the searches filter on; the event itself is the document."""
    return {
        "event_id": entry.event.event_id,
        "listed": entry.listed,
        "starts_at": entry.event.starts_at.timestamp(),
    }


def _document(event: CatalogEvent) -> str:
    return json.dumps(
        {
            "event_id": event.event_id,
            "title": event.title,
            "description": event.description,
            "type": event.type,
            "participants": list(event.participants),
            "starts_at": event.starts_at.isoformat(),
            "venue": {"name": event.venue.name, "city": event.venue.city},
        },
        ensure_ascii=False,
    )


def _event(document: str) -> CatalogEvent:
    data = json.loads(document)
    return CatalogEvent(
        event_id=EventId(data["event_id"]),
        title=data["title"],
        description=data["description"],
        type=data["type"],
        participants=tuple(data["participants"]),
        starts_at=datetime.fromisoformat(data["starts_at"]),
        venue=Venue(name=data["venue"]["name"], city=data["venue"]["city"]),
    )


def _entries(result: GetResult) -> list[IndexEntry]:
    documents = result["documents"] or []
    metadatas = result["metadatas"] or []
    embeddings = result["embeddings"]
    vectors = [] if embeddings is None else [tuple(float(value) for value in row) for row in embeddings]
    return [
        IndexEntry(event=_event(document), vector=vector, listed=bool(metadata["listed"]))
        for document, vector, metadata in zip(documents, vectors, metadatas, strict=True)
    ]
