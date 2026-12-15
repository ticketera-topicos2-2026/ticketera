"""Unit tests of the types of the application ports (design, Ports and Parallel Work).

The ports are the contract between indexing and recommending, so their types are checked before any use case
builds on them (SR-06).
"""

from dataclasses import fields
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

from recommendation.domain.models import EventId, PreferenceText
from tests.builders import catalog_event

if TYPE_CHECKING:
    from recommendation.application.ports import Caller, ResultKey

TOKEN = "eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJ1c3ItMSJ9.c2lnbmF0dXJl"
AUTHORIZATION = f"Bearer {TOKEN}"
CORRELATION_ID = "0123456789abcdef0123456789abcdef"
NOW = datetime(2027, 3, 1, 12, 0, tzinfo=UTC)


def _caller() -> "Caller":
    from recommendation.application.ports import Caller

    return Caller(sub="usr-1", authorization=AUTHORIZATION, correlation_id=CORRELATION_ID)


def _result_key(sub: str, embedding_model_id: str = "keyword-embedding-v1") -> "ResultKey":
    from recommendation.application.ports import ResultKey

    return ResultKey(
        sub=sub,
        bought_event_ids=frozenset({EventId("evt-1"), EventId("evt-2")}),
        preference_text=PreferenceText("rock"),
        embedding_model_id=embedding_model_id,
        index_version=3,
    )


# Caller


def test_caller_repr_never_contains_the_authorization_header() -> None:
    """Req Services never expose or accept tokens outside the Authorization header - Scenario: Request with a
    token is logged, at type level: no text form of a Caller contains the token."""
    caller = _caller()

    for text in (repr(caller), str(caller), f"{caller}", f"{caller!r}"):
        assert TOKEN not in text
        assert "Bearer" not in text


def test_caller_keeps_the_authorization_header_for_sales() -> None:
    """Design SR-02: the user's Authorization header goes to sales unchanged, so the Caller keeps it as it was
    received."""
    caller = _caller()

    assert caller.authorization == AUTHORIZATION
    assert caller.sub == "usr-1"
    assert caller.correlation_id == CORRELATION_ID


# SearchCriteria


@pytest.mark.parametrize("limit", [0, -1])
def test_search_criteria_rejects_a_limit_below_one(limit: int) -> None:
    """Design, Ports and Parallel Work: SearchCriteria holds the limit of a search, which asks for at least
    one event."""
    from recommendation.application.ports import SearchCriteria

    with pytest.raises(ValueError, match="limit"):
        SearchCriteria(limit=limit, now=NOW)


def test_search_criteria_rejects_a_current_time_without_a_time_zone() -> None:
    """Design, Ports and Parallel Work: the store compares the current time with the events' start times,
    which have a time zone, so a current time without one is rejected."""
    from recommendation.application.ports import SearchCriteria

    with pytest.raises(ValueError, match="now"):
        SearchCriteria(limit=5, now=datetime(2027, 3, 1, 12, 0))


def test_search_criteria_excludes_no_event_by_default() -> None:
    """Design, Ports and Parallel Work: SearchCriteria holds the excluded event ids, none unless given."""
    from recommendation.application.ports import SearchCriteria

    criteria = SearchCriteria(limit=5, now=NOW)

    assert criteria.excluded_ids == frozenset()


# IndexEntry


def test_index_entry_is_listed_by_default() -> None:
    """Design, Domain Model: an entry is a CatalogEvent, its vector and whether the catalog still lists it."""
    from recommendation.application.ports import IndexEntry

    event = catalog_event()

    entry = IndexEntry(event=event, vector=(0.0, 1.0))

    assert entry.event == event
    assert entry.vector == (0.0, 1.0)
    assert entry.listed is True


# ExplanationRequest


def test_explanation_request_has_no_field_for_personal_data() -> None:
    """Req Models receive no personal data - Scenario: Request content sent to the models, at type level: the
    request to the chat model has fields only for public event data, the preference text and bought titles
    (SR-11)."""
    from recommendation.application.ports import ExplanationRequest

    names = {field.name for field in fields(ExplanationRequest)}

    assert names == {"events", "preference_text", "bought_titles"}


def test_explanation_request_accepts_three_bought_titles() -> None:
    """Design SR-11: the chat model receives the titles of up to 3 bought events."""
    from recommendation.application.ports import ExplanationRequest

    titles = ("Noche de rock", "Rock en el parque", "Festival de rock")

    request = ExplanationRequest(events=(catalog_event(),), preference_text=None, bought_titles=titles)

    assert request.bought_titles == titles


def test_explanation_request_rejects_more_than_three_bought_titles() -> None:
    """Design SR-11: the chat model receives the titles of up to 3 bought events, so a fourth is rejected."""
    from recommendation.application.ports import ExplanationRequest

    titles = ("Uno", "Dos", "Tres", "Cuatro")

    with pytest.raises(ValueError, match="bought_titles"):
        ExplanationRequest(events=(catalog_event(),), preference_text=None, bought_titles=titles)


# ResultKey


def test_result_key_differs_by_sub() -> None:
    """Req Repeated requests reuse the cached result - Scenario: Two CLIENTs at the same time, at type level:
    the sub is part of the key, so equal requests of two CLIENTs never share a cached result."""
    first = _result_key("usr-1")

    assert first == _result_key("usr-1")
    assert first != _result_key("usr-2")
    assert len({first, _result_key("usr-1"), _result_key("usr-2")}) == 2


def test_result_key_differs_by_embedding_model() -> None:
    """Req Repeated requests reuse the cached result - Scenario: Embedding model changed, at type level: each
    model numbers its index versions on its own, so the model id is part of the key (CS-05)."""
    assert _result_key("usr-1", "keyword-embedding-v1") != _result_key("usr-1", "gemini-embedding-2@768")
