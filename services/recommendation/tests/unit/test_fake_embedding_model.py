"""Unit tests of KeywordEmbeddingModel, the embedding model the service uses without GEMINI_API_KEY (SR-09).

Design, Ports and Parallel Work: one dimension per concept of the design's table, with keywords in Spanish
and English; it ignores case and accents, counts whole words and normalizes the vector; a constant dimension
keeps the vector of a text without keywords valid. It records every call, and its failure settings stay
mutable so tests can simulate an exhausted quota and its recovery (SR-06).
"""

import asyncio
import math
from typing import TYPE_CHECKING, Any

import pytest

from recommendation.domain.models import CatalogEvent, PreferenceText
from tests.builders import catalog_event, numbered_events

if TYPE_CHECKING:
    from recommendation.infrastructure.fakes.embedding import KeywordEmbeddingModel

pytestmark = pytest.mark.anyio

CONCEPT_KEYWORDS = [
    ("music", "concierto", "concert"),
    ("theater", "teatro", "theater"),
    ("comedy", "comedia", "comedy"),
    ("sports", "deporte", "sports"),
    ("technology", "conferencia", "conference"),
    ("family", "familia", "family"),
]
PLURAL_KEYWORDS = [
    ("music", "conciertos"),
    ("music", "bandas"),
    ("music", "concerts"),
    ("theater", "obras"),
    ("theater", "plays"),
    ("sports", "partidos"),
    ("technology", "conferencias"),
]
BATCH_SIZE = 20


def _model(**settings: Any) -> "KeywordEmbeddingModel":
    from recommendation.infrastructure.fakes.embedding import KeywordEmbeddingModel

    return KeywordEmbeddingModel(**settings)


def _dimension(concept: str) -> int:
    from recommendation.infrastructure.fakes.embedding import KeywordEmbeddingModel

    return KeywordEmbeddingModel.CONCEPTS.index(concept)


async def _embed(text: str) -> tuple[float, ...]:
    return await _model().embed_text(PreferenceText(text))


def _cosine(first: tuple[float, ...], second: tuple[float, ...]) -> float:
    return sum(a * b for a, b in zip(first, second, strict=True))


def _batches(count: int) -> list[list[CatalogEvent]]:
    events = numbered_events(count)
    return [events[start : start + BATCH_SIZE] for start in range(0, count, BATCH_SIZE)]


# Vectors


async def test_vector_has_one_dimension_per_concept_and_a_constant_one() -> None:
    """Design, Ports and Parallel Work: one dimension per concept of the table, plus a constant dimension."""
    from recommendation.infrastructure.fakes.embedding import KeywordEmbeddingModel

    vector = await _embed("rock")

    expected_concepts = tuple(concept for concept, _, _ in CONCEPT_KEYWORDS)

    assert expected_concepts == KeywordEmbeddingModel.CONCEPTS
    assert len(vector) == len(CONCEPT_KEYWORDS) + 1


@pytest.mark.parametrize(("concept", "spanish", "english"), CONCEPT_KEYWORDS)
async def test_each_concept_has_spanish_and_english_keywords(
    concept: str, spanish: str, english: str
) -> None:
    """Design, Ports and Parallel Work: each concept has keywords in Spanish and English, and a keyword counts
    only for its own concept and the constant dimension."""
    for word in (spanish, english):
        vector = await _embed(word)

        non_zero = {index for index, value in enumerate(vector) if value > 0}
        assert non_zero == {_dimension(concept), len(vector) - 1}


@pytest.mark.parametrize(("concept", "plural"), PLURAL_KEYWORDS)
async def test_plural_keywords_count_for_their_concept(concept: str, plural: str) -> None:
    """Design, Ports and Parallel Work: the model counts whole words, so the keyword lists include the Spanish
    and English plurals; a plural counts only for its own concept and the constant dimension."""
    vector = await _embed(plural)

    non_zero = {index for index, value in enumerate(vector) if value > 0}
    assert non_zero == {_dimension(concept), len(vector) - 1}


async def test_case_and_accents_are_ignored() -> None:
    """Design, Ports and Parallel Work: the model ignores case and accents."""
    vectors = [await _embed(text) for text in ("FÚTBOL", "fútbol", "futbol")]

    assert vectors[0] == vectors[1] == vectors[2]


async def test_only_whole_words_count() -> None:
    """Design, Ports and Parallel Work: the model counts whole words, so "rockero" is not "rock"."""
    assert await _embed("rockero") == await _embed("nada que ver")


async def test_repeated_keywords_weigh_more() -> None:
    """Design, Ports and Parallel Work: the model counts keywords, so two music words weigh more than one."""
    music = _dimension("music")

    assert (await _embed("rock jazz"))[music] > (await _embed("rock"))[music]


@pytest.mark.parametrize("text", ["rock", "teatro y comedia", "nada que ver", "fútbol fútbol niños"])
async def test_vectors_are_normalized(text: str) -> None:
    """Design, Ports and Parallel Work: the model normalizes the vector."""
    vector = await _embed(text)

    assert math.isclose(math.sqrt(sum(value * value for value in vector)), 1.0)


async def test_text_without_keywords_keeps_a_valid_vector() -> None:
    """Design, Ports and Parallel Work: a constant dimension keeps the vector of a text without keywords
    valid."""
    vector = await _embed("nada que ver")

    assert vector == (0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0)


async def test_a_concert_counts_as_music_through_its_type() -> None:
    """Design, Ports and Parallel Work: an event's text includes its type, so a CONCERT always counts as
    music."""
    event = catalog_event(title="Los Piojos", description="Gira 2027", event_type="CONCERT")

    [vector] = await _model().embed_events([event])

    assert vector[_dimension("music")] > 0


async def test_a_rock_concert_is_closer_to_a_jazz_concert_than_to_a_play() -> None:
    """Design, Ports and Parallel Work: events of the same concept are closer than events of different ones,
    which the History only and Preference text only scenarios of event-recommendations rely on."""
    rock = catalog_event("evt-rock", title="Noche de rock", description="Bandas de rock.")
    jazz = catalog_event("evt-jazz", title="Jazz en el club", description="Cuarteto de jazz.")
    play = catalog_event("evt-play", title="Hamlet", description="Obra de teatro.", event_type="THEATER")

    rock_vector, jazz_vector, play_vector = await _model().embed_events([rock, jazz, play])

    assert _cosine(rock_vector, jazz_vector) > _cosine(rock_vector, play_vector)


async def test_embed_events_returns_one_vector_per_event_in_order() -> None:
    """Design, Ports and Parallel Work: embed_events gives one vector per event, in the order received."""
    concert = catalog_event("evt-1")
    play = catalog_event("evt-2", title="Hamlet", description="Obra clásica.", event_type="THEATER")

    vectors = await _model().embed_events([concert, play])

    assert len(vectors) == 2
    assert vectors[0][_dimension("music")] > 0
    assert vectors[1][_dimension("theater")] > 0


def test_model_id_names_the_keyword_model() -> None:
    """Design SR-09: the fake has its own model_id, so its embeddings are never mixed with Gemini's."""
    assert _model().model_id == "keyword-embedding-v1"


async def test_every_call_is_recorded() -> None:
    """Design SR-06: every fake records what it receives, so tests can inspect what a model got."""
    model = _model()
    first, second = catalog_event("evt-1"), catalog_event("evt-2", title="Hamlet")

    await model.embed_events([first, second])
    await model.embed_text(PreferenceText("teatro"))

    assert model.requests == [(first.embedding_text(), second.embedding_text()), ("teatro",)]


# embed_text modes


async def test_embed_text_answers_in_answer_mode() -> None:
    """Design SR-09: in ANSWER mode, the default one used without a key, embed_text answers."""
    from recommendation.infrastructure.fakes.behavior import FakeBehavior

    vector = await _model(mode=FakeBehavior.ANSWER).embed_text(PreferenceText("rock"))

    assert vector[_dimension("music")] > 0


async def test_embed_text_fails_in_fail_mode() -> None:
    """Design, Ports and Parallel Work: in FAIL mode embed_text raises ModelUnavailable, and the call is still
    recorded."""
    from recommendation.application.ports import ModelUnavailable
    from recommendation.infrastructure.fakes.behavior import FakeBehavior

    model = _model(mode=FakeBehavior.FAIL)

    with pytest.raises(ModelUnavailable):
        await model.embed_text(PreferenceText("rock"))
    assert model.requests == [("rock",)]


async def test_embed_text_never_answers_in_never_answer_mode() -> None:
    """Design SR-07: in NEVER_ANSWER mode embed_text does not answer, so only the caller's time limit ends it;
    the call is still recorded."""
    from recommendation.infrastructure.fakes.behavior import FakeBehavior

    model = _model(mode=FakeBehavior.NEVER_ANSWER)

    with pytest.raises(TimeoutError):
        async with asyncio.timeout(0.05):
            await model.embed_text(PreferenceText("rock"))
    assert model.requests == [("rock",)]


async def test_mode_can_change_after_construction() -> None:
    """Design SR-06: the mode stays mutable, so a test can make the model available again."""
    from recommendation.application.ports import ModelUnavailable
    from recommendation.infrastructure.fakes.behavior import FakeBehavior

    model = _model(mode=FakeBehavior.FAIL)
    with pytest.raises(ModelUnavailable):
        await model.embed_text(PreferenceText("rock"))

    model.mode = FakeBehavior.ANSWER

    assert (await model.embed_text(PreferenceText("rock")))[_dimension("music")] > 0


async def test_mode_applies_only_to_embed_text() -> None:
    """Design, Ports and Parallel Work: the mode governs embed_text; embed_events fails only through
    fail_after_events."""
    from recommendation.infrastructure.fakes.behavior import FakeBehavior

    vectors = await _model(mode=FakeBehavior.FAIL).embed_events([catalog_event()])

    assert len(vectors) == 1


# embed_events failures


async def test_embed_events_fails_once_the_count_would_pass_fail_after_events() -> None:
    """Req Events that cannot be embedded are retried - Scenario: Embedding model quota exhausted, at fake
    level: with fail_after_events=60 and batches of 20, three batches are embedded and the fourth raises
    ModelUnavailable; the failed call is recorded too."""
    from recommendation.application.ports import ModelUnavailable

    model = _model(fail_after_events=60)
    first, second, third, fourth, _ = _batches(100)

    for batch in (first, second, third):
        assert len(await model.embed_events(batch)) == BATCH_SIZE
    with pytest.raises(ModelUnavailable):
        await model.embed_events(fourth)
    assert len(model.requests) == 4


async def test_embed_events_recovers_when_fail_after_events_is_cleared() -> None:
    """Req Events that cannot be embedded are retried - Scenario: Embedding model quota exhausted, at fake
    level: after fail_after_events is set back to None, the other 40 events are embedded."""
    from recommendation.application.ports import ModelUnavailable

    model = _model(fail_after_events=60)
    batches = _batches(100)
    for batch in batches[:3]:
        await model.embed_events(batch)
    with pytest.raises(ModelUnavailable):
        await model.embed_events(batches[3])

    model.fail_after_events = None

    for batch in batches[3:]:
        assert len(await model.embed_events(batch)) == BATCH_SIZE
    assert len(model.requests) == 6


async def test_fail_after_events_zero_makes_every_call_fail() -> None:
    """Design, Ports and Parallel Work: with fail_after_events=0 every embed_events call raises
    ModelUnavailable, and each one is recorded."""
    from recommendation.application.ports import ModelUnavailable

    model = _model(fail_after_events=0)

    for _ in range(2):
        with pytest.raises(ModelUnavailable):
            await model.embed_events([catalog_event()])
    assert len(model.requests) == 2
