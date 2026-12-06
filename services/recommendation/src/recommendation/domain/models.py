"""Value objects of the recommendation context (design, Domain Model).

Pure Python, with no framework: the forbidden contract of .importlinter checks it (D-33).
"""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import ClassVar, NewType, Self

from recommendation.domain.exceptions import (
    InvalidCatalogEvent,
    InvalidPreferenceText,
    InvalidRecommendationList,
)

EventId = NewType("EventId", str)

# An embedding: one float per dimension of the model that made it. A tuple, so the entries that hold it stay
# immutable.
Vector = tuple[float, ...]


@dataclass(frozen=True)
class Venue:
    """Where an event takes place, as the public catalog API lists it."""

    name: str
    city: str


@dataclass(frozen=True)
class CatalogEvent:
    """A published event read from the public catalog API: what the index embeds and a recommendation
    shows."""

    event_id: EventId
    title: str
    description: str
    type: str
    participants: tuple[str, ...]
    starts_at: datetime
    venue: Venue

    def __post_init__(self) -> None:
        # The index compares start times with the criteria's current time, which has a time zone.
        if self.starts_at.utcoffset() is None:
            raise InvalidCatalogEvent("starts_at must include a time zone")

    def embedding_text(self) -> str:
        """The text the embedding model receives. It starts with the type, so a CONCERT counts as music even
        when nothing else names it (design, Ports and Parallel Work)."""
        return "\n".join((self.type, self.title, *self.participants, self.description))


@dataclass(frozen=True)
class PreferenceText:
    """What a CLIENT says they like: 1 to 200 characters, counted after trimming the surrounding spaces."""

    MAX_LENGTH: ClassVar[int] = 200

    value: str

    def __post_init__(self) -> None:
        trimmed = self.value.strip()
        if not 1 <= len(trimmed) <= self.MAX_LENGTH:
            raise InvalidPreferenceText(f"must have 1 to {self.MAX_LENGTH} characters after trimming")
        object.__setattr__(self, "value", trimmed)

    @classmethod
    def parse(cls, raw: str | None) -> Self | None:
        """The preference text of a request, or None when it was not sent or is made only of spaces. A text
        over the limit raises InvalidPreferenceText: it is an error, never treated as not sent."""
        if raw is None or not raw.strip():
            return None
        return cls(raw)


class Basis(StrEnum):
    """What a recommendation list is based on."""

    HISTORY = "HISTORY"
    PREFERENCES = "PREFERENCES"
    HISTORY_AND_PREFERENCES = "HISTORY_AND_PREFERENCES"
    UPCOMING = "UPCOMING"


@dataclass(frozen=True)
class Recommendation:
    """A recommended event and, when the chat model gave one, why it fits."""

    event: CatalogEvent
    explanation: str | None = None


@dataclass(frozen=True)
class RecommendationList:
    """A basis and up to 5 recommendations in retrieval order, each event once, compared by its id."""

    MAX_ITEMS: ClassVar[int] = 5

    basis: Basis
    items: tuple[Recommendation, ...]

    def __post_init__(self) -> None:
        if len(self.items) > self.MAX_ITEMS:
            raise InvalidRecommendationList(f"must have at most {self.MAX_ITEMS} recommendations")
        event_ids = [item.event.event_id for item in self.items]
        if len(set(event_ids)) != len(event_ids):
            raise InvalidRecommendationList("must contain each event once")
