"""KeywordEmbeddingModel: the deterministic embedding model used without GEMINI_API_KEY (SR-09).

Design, Ports and Parallel Work: one dimension per concept, with keywords in Spanish and English, and a
constant last dimension that keeps the vector of a text without keywords valid. It ignores case and accents,
counts whole words and normalizes the vector.
"""

import math
import re
import unicodedata
from collections.abc import Sequence

from recommendation.application.ports import ModelUnavailable
from recommendation.domain.models import CatalogEvent, PreferenceText, Vector
from recommendation.infrastructure.fakes.behavior import FakeBehavior, wait_forever

MODEL_ID = "keyword-embedding-v1"

# Keywords without accents and in lowercase, singular and plural. An event's text starts with its type, so the
# catalog types CONCERT, FESTIVAL, THEATER, SPORTS and CONFERENCE are keywords too.
KEYWORDS: dict[str, frozenset[str]] = {
    "music": frozenset(
        {
            "music",
            "musica",
            "concert",
            "concerts",
            "concierto",
            "conciertos",
            "recital",
            "recitales",
            "festival",
            "festivals",
            "festivales",
            "rock",
            "jazz",
            "band",
            "bands",
            "banda",
            "bandas",
        }
    ),
    "theater": frozenset(
        {
            "theater",
            "theaters",
            "theatre",
            "teatro",
            "teatros",
            "play",
            "plays",
            "obra",
            "obras",
            "drama",
            "dramas",
        }
    ),
    "comedy": frozenset({"comedy", "comedies", "comedia", "comedias", "humor", "stand-up"}),
    "sports": frozenset(
        {
            "sports",
            "sport",
            "deporte",
            "deportes",
            "futbol",
            "football",
            "soccer",
            "partido",
            "partidos",
            "match",
            "matches",
        }
    ),
    "technology": frozenset(
        {
            "conference",
            "conferences",
            "conferencia",
            "conferencias",
            "technology",
            "tecnologia",
            "software",
            "data",
            "datos",
        }
    ),
    "family": frozenset(
        {"family", "families", "familia", "familias", "kids", "children", "ninos", "circus", "circo"}
    ),
}
CONSTANT_WEIGHT = 1.0
_WORD = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


class KeywordEmbeddingModel:
    """Embeds texts by counting the keywords of each concept.

    `mode` governs embed_text. `fail_after_events` makes embed_events raise ModelUnavailable for any call that
    would take the count of embedded events past it; with 0 every call fails. Both stay mutable.
    """

    CONCEPTS: tuple[str, ...] = tuple(KEYWORDS)

    def __init__(
        self, *, mode: FakeBehavior = FakeBehavior.ANSWER, fail_after_events: int | None = None
    ) -> None:
        self.mode = mode
        self.fail_after_events = fail_after_events
        self.requests: list[tuple[str, ...]] = []
        self._embedded_events = 0

    @property
    def model_id(self) -> str:
        return MODEL_ID

    async def embed_events(self, events: Sequence[CatalogEvent]) -> list[Vector]:
        texts = tuple(event.embedding_text() for event in events)
        self.requests.append(texts)
        if self._quota_exhausted_by(len(texts)):
            raise ModelUnavailable("the fake quota of embedded events is exhausted")
        self._embedded_events += len(texts)
        return [_vector(text) for text in texts]

    async def embed_text(self, text: PreferenceText) -> Vector:
        self.requests.append((text.value,))
        if self.mode is FakeBehavior.FAIL:
            raise ModelUnavailable("the fake embedding model is set to fail")
        if self.mode is FakeBehavior.NEVER_ANSWER:
            await wait_forever()
        return _vector(text.value)

    def _quota_exhausted_by(self, count: int) -> bool:
        if self.fail_after_events is None:
            return False
        return self.fail_after_events == 0 or self._embedded_events + count > self.fail_after_events


def _vector(text: str) -> Vector:
    words = _WORD.findall(_without_accents(text.casefold()))
    counts = [float(sum(word in keywords for word in words)) for keywords in KEYWORDS.values()]
    raw = [*counts, CONSTANT_WEIGHT]
    norm = math.sqrt(sum(value * value for value in raw))
    return tuple(value / norm for value in raw)


def _without_accents(text: str) -> str:
    return "".join(char for char in unicodedata.normalize("NFKD", text) if not unicodedata.combining(char))
