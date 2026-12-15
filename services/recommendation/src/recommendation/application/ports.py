"""Ports of the recommendation service: the contract between indexing and recommending (design, Ports and
Parallel Work; SR-06).

Every port is asynchronous and the use cases apply the time limits (SR-07). The exceptions are named after the
condition they report, as in the design.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from recommendation.domain.models import CatalogEvent, EventId, PreferenceText, RecommendationList, Vector

MAX_BOUGHT_TITLES = 3


class CatalogUnavailable(Exception):
    """The catalog could not be read completely."""


class ModelUnavailable(Exception):
    """A model failed, refused the request or answered something that cannot be used."""


class IndexUnavailable(Exception):
    """The embedded index cannot be read or written."""


class OrderHistoryUnavailable(Exception):
    """The orders of the caller could not be read from sales."""


class CacheUnavailable(Exception):
    """The cache could not be read or written. The service works without it (CS-03)."""


@dataclass(frozen=True)
class Caller:
    """Who asks for recommendations. The Authorization header is kept only to forward it to sales unchanged
    (SR-02), and is left out of repr so no log line can show it."""

    sub: str
    authorization: str = field(repr=False)
    correlation_id: str | None


@dataclass(frozen=True)
class SearchCriteria:
    """What a search of the index returns: at most `limit` events that have not started at `now` and are not
    excluded."""

    limit: int
    now: datetime
    excluded_ids: frozenset[EventId] = frozenset()

    def __post_init__(self) -> None:
        if self.limit < 1:
            raise ValueError("limit must be at least 1")
        if self.now.utcoffset() is None:
            raise ValueError("now must include a time zone")


@dataclass(frozen=True)
class IndexEntry:
    """An indexed event, its vector and whether the catalog still lists it (design, Domain Model)."""

    event: CatalogEvent
    vector: Vector
    listed: bool = True


@dataclass(frozen=True)
class ExplanationRequest:
    """What the chat model receives: the retrieved events, the preference text and the titles of up to 3
    bought events, with nothing that identifies the user (SR-11)."""

    events: tuple[CatalogEvent, ...]
    preference_text: PreferenceText | None
    bought_titles: tuple[str, ...]

    def __post_init__(self) -> None:
        if len(self.bought_titles) > MAX_BOUGHT_TITLES:
            raise ValueError(f"bought_titles must hold at most {MAX_BOUGHT_TITLES} titles")


@dataclass(frozen=True)
class ResultKey:
    """The key of a cached result: the sub, the bought event ids, the preference text, the embedding model
    and the index version. The model counts because each one numbers its index versions on its own (CS-05).
    The cache normalizes the text."""

    sub: str
    bought_event_ids: frozenset[EventId]
    preference_text: PreferenceText | None
    embedding_model_id: str
    index_version: int


class CatalogReader(Protocol):
    async def list_events(self) -> list[CatalogEvent]:
        """Every listed event, read completely, or CatalogUnavailable."""
        ...


class EmbeddingModel(Protocol):
    @property
    def model_id(self) -> str:
        """Names the model and its dimensions; embeddings of different models are never mixed."""
        ...

    async def embed_events(self, events: Sequence[CatalogEvent]) -> list[Vector]:
        """One vector per event, in order, or ModelUnavailable."""
        ...

    async def embed_text(self, text: PreferenceText) -> Vector:
        """The vector of a preference text, or ModelUnavailable."""
        ...


class IndexSnapshot(Protocol):
    """One version of the index; it never changes."""

    @property
    def version(self) -> int: ...

    async def entries(self) -> list[IndexEntry]: ...

    async def find(self, event_ids: Sequence[EventId]) -> list[IndexEntry]: ...

    async def most_similar(self, vector: Vector, criteria: SearchCriteria) -> list[CatalogEvent]: ...

    async def next_upcoming(self, criteria: SearchCriteria) -> list[CatalogEvent]: ...


class EventIndexStore(Protocol):
    async def current(self) -> IndexSnapshot:
        """The current snapshot, or IndexUnavailable."""
        ...

    async def publish(self, entries: Sequence[IndexEntry]) -> IndexSnapshot:
        """Writes a new version with these entries and makes it current."""
        ...


class OrderHistory(Protocol):
    async def bought_event_ids(self, caller: Caller) -> list[EventId]:
        """The event ids of the caller's orders, newest first, or OrderHistoryUnavailable."""
        ...


class ChatModel(Protocol):
    async def explain(self, request: ExplanationRequest) -> dict[EventId, str]:
        """One sentence per event id, or ModelUnavailable."""
        ...


class RecommendationCache(Protocol):
    """Every method may raise CacheUnavailable (CS-02)."""

    async def get_result(self, key: ResultKey) -> RecommendationList | None:
        """The result written with this key, or None when there is none or it expired."""
        ...

    async def put_result(self, key: ResultKey, result: RecommendationList) -> None: ...

    async def get_embedding(self, model_id: str, text: PreferenceText) -> Vector | None:
        """The vector that this model gave to the text, or None when there is none or it expired."""
        ...

    async def put_embedding(self, model_id: str, text: PreferenceText, vector: Vector) -> None: ...
