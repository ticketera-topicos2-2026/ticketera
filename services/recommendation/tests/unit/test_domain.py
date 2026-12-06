"""Unit tests of the recommendation domain: its value objects and their invariants.

Design, Domain Model: `PreferenceText` (1 to 200 characters), `Basis`, `Recommendation` (an event and an
optional explanation), `RecommendationList` (a basis and up to 5 recommendations, each event once) and
`CatalogEvent`, whose embedding text includes its type and participants and whose start time has a time zone.
The domain imports no framework (D-33), so these tests need no fake and no app.
"""

from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from recommendation.domain.models import CatalogEvent, Recommendation

STARTS_AT = datetime(2027, 3, 14, 21, 0, tzinfo=UTC)


def _catalog_event(
    event_id: str = "evt-1",
    title: str = "Noche de rock",
    event_type: str = "CONCERT",
    description: str = "Bandas de rock nacional en vivo.",
    participants: tuple[str, ...] = ("Banda Invitada",),
    starts_at: datetime = STARTS_AT,
) -> "CatalogEvent":
    from recommendation.domain.models import CatalogEvent, EventId, Venue

    return CatalogEvent(
        event_id=EventId(event_id),
        title=title,
        description=description,
        type=event_type,
        participants=participants,
        starts_at=starts_at,
        venue=Venue(name="Estadio Obras", city="Buenos Aires"),
    )


def _recommendations(count: int) -> "tuple[Recommendation, ...]":
    from recommendation.domain.models import Recommendation

    return tuple(Recommendation(event=_catalog_event(event_id=f"evt-{n}")) for n in range(1, count + 1))


# PreferenceText


def test_preference_text_at_the_limit_is_accepted() -> None:
    """Req The preference text has at most 200 characters - Scenario: Text at the limit, at domain level."""
    from recommendation.domain.models import PreferenceText

    text = "a" * 200

    assert PreferenceText(text).value == text


def test_preference_text_over_the_limit_is_rejected() -> None:
    """Req The preference text has at most 200 characters - Scenario: Text over the limit, at domain level."""
    from recommendation.domain.exceptions import InvalidPreferenceText
    from recommendation.domain.models import PreferenceText

    with pytest.raises(InvalidPreferenceText):
        PreferenceText("a" * 201)


def test_preference_text_of_one_character_is_accepted() -> None:
    """Design, Domain Model: a PreferenceText has 1 to 200 characters; 1 is the lower limit."""
    from recommendation.domain.models import PreferenceText

    assert PreferenceText("a").value == "a"


def test_preference_text_is_trimmed_before_its_length_is_checked() -> None:
    """Design, Domain Model: the 1 to 200 characters are counted after trimming the surrounding spaces."""
    from recommendation.domain.models import PreferenceText

    text = "a" * 200

    assert PreferenceText(f"  {text}  ").value == text


@pytest.mark.parametrize("raw", ["", " ", "   \t  "])
def test_blank_preference_text_cannot_be_built(raw: str) -> None:
    """Design, Domain Model: a text made only of spaces has no characters after trimming, so it is no
    PreferenceText."""
    from recommendation.domain.exceptions import InvalidPreferenceText
    from recommendation.domain.models import PreferenceText

    with pytest.raises(InvalidPreferenceText):
        PreferenceText(raw)


@pytest.mark.parametrize("raw", [None, "", "     "])
def test_blank_preference_text_is_no_preference_text(raw: str | None) -> None:
    """Req The preference text has at most 200 characters - Scenario: Blank text, at domain level: a text made
    only of spaces is treated as not sent."""
    from recommendation.domain.models import PreferenceText

    assert PreferenceText.parse(raw) is None


def test_parse_rejects_a_text_over_the_limit() -> None:
    """Req The preference text has at most 200 characters - Scenario: Text over the limit, at domain level: a
    long text is an error, never treated as not sent."""
    from recommendation.domain.exceptions import InvalidPreferenceText
    from recommendation.domain.models import PreferenceText

    with pytest.raises(InvalidPreferenceText):
        PreferenceText.parse("a" * 201)


def test_parse_keeps_a_valid_preference_text_trimmed() -> None:
    """Design, Domain Model: a sent text with characters becomes a PreferenceText without the surrounding
    spaces."""
    from recommendation.domain.models import PreferenceText

    assert PreferenceText.parse("  teatro clásico ") == PreferenceText("teatro clásico")


# Basis


def test_basis_has_the_four_values_of_the_contract() -> None:
    """Req A CLIENT gets a short list of recommended events: basis is HISTORY, PREFERENCES,
    HISTORY_AND_PREFERENCES or UPCOMING."""
    from recommendation.domain.models import Basis

    expected = {"HISTORY", "PREFERENCES", "HISTORY_AND_PREFERENCES", "UPCOMING"}

    assert {basis.value for basis in Basis} == expected


# Recommendation


def test_recommendation_without_an_explanation_has_none() -> None:
    """Design, Domain Model: a Recommendation has an event and an optional explanation."""
    from recommendation.domain.models import Recommendation

    event = _catalog_event()

    recommendation = Recommendation(event=event)

    assert recommendation.event == event
    assert recommendation.explanation is None


def test_recommendation_keeps_its_explanation() -> None:
    """Design, Domain Model: a Recommendation has an event and an optional explanation."""
    from recommendation.domain.models import Recommendation

    recommendation = Recommendation(event=_catalog_event(), explanation="Se parece al rock que compraste.")

    assert recommendation.explanation == "Se parece al rock que compraste."


# RecommendationList


def test_recommendation_list_holds_five_recommendations_in_order() -> None:
    """Design, Domain Model: a RecommendationList has up to 5 recommendations, in retrieval order, so it keeps
    5 recommendations in the order it received them."""
    from recommendation.domain.models import Basis, RecommendationList

    recommendations = _recommendations(5)

    result = RecommendationList(basis=Basis.HISTORY, items=recommendations)

    assert result.basis is Basis.HISTORY
    assert result.items == recommendations


def test_recommendation_list_rejects_more_than_five_recommendations() -> None:
    """Design, Domain Model: a RecommendationList has up to 5 recommendations."""
    from recommendation.domain.exceptions import InvalidRecommendationList
    from recommendation.domain.models import Basis, RecommendationList

    with pytest.raises(InvalidRecommendationList):
        RecommendationList(basis=Basis.HISTORY, items=_recommendations(6))


def test_recommendation_list_rejects_an_event_twice() -> None:
    """Design, Domain Model: a RecommendationList contains each event once. Two events with the same id are
    the same event, even when their other data differ."""
    from recommendation.domain.exceptions import InvalidRecommendationList
    from recommendation.domain.models import Basis, Recommendation, RecommendationList

    first = _catalog_event(event_id="evt-7", title="Noche de rock")
    same_id = _catalog_event(event_id="evt-7", title="Noche de rock, función extra")
    repeated = (Recommendation(event=first), Recommendation(event=same_id))

    with pytest.raises(InvalidRecommendationList):
        RecommendationList(basis=Basis.PREFERENCES, items=repeated)


def test_empty_recommendation_list_is_valid() -> None:
    """Req A CLIENT gets a short list of recommended events - Scenario: Empty index, at domain level."""
    from recommendation.domain.models import Basis, RecommendationList

    result = RecommendationList(basis=Basis.UPCOMING, items=())

    assert result.items == ()


# CatalogEvent


def test_catalog_event_embedding_text_includes_its_type_and_participants() -> None:
    """Design, Ports and Parallel Work: an event's text includes its type, so a CONCERT always counts as
    music, even when its title and description name no music word. It also includes the participants, which
    the public catalog API lists."""
    event = _catalog_event(
        title="Gira 2027",
        event_type="CONCERT",
        description="Una noche única.",
        participants=("Los Piojos", "Invitado Sorpresa"),
    )

    text = event.embedding_text()

    assert "CONCERT" in text
    assert "Gira 2027" in text
    assert "Una noche única." in text
    assert "Los Piojos" in text
    assert "Invitado Sorpresa" in text


def test_catalog_event_rejects_a_start_time_without_a_time_zone() -> None:
    """Design, Domain Model: the index compares start times with the criteria's current time, which has a time
    zone, so a start time without one is rejected."""
    from recommendation.domain.exceptions import InvalidCatalogEvent

    with pytest.raises(InvalidCatalogEvent):
        _catalog_event(starts_at=datetime(2027, 3, 14, 21, 0))
