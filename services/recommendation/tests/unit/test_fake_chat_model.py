"""Unit tests of FakeChatModel, the chat model the service uses without GEMINI_API_KEY (SR-09).

Design, Ports and Parallel Work: it takes its behavior in the constructor: explain every event (the one
used without a key), invent an event id, explain only some events, raise an error, or never answer. It records
every request it receives (SR-06).
"""

import asyncio
import contextlib
from typing import TYPE_CHECKING, Any

import pytest

from recommendation.domain.models import EventId
from tests.builders import numbered_events

if TYPE_CHECKING:
    from recommendation.application.ports import ExplanationRequest
    from recommendation.infrastructure.fakes.chat import FakeChatModel

pytestmark = pytest.mark.anyio

EXPLANATION_MAX_LENGTH = 300


def _request() -> "ExplanationRequest":
    from recommendation.application.ports import ExplanationRequest

    return ExplanationRequest(events=tuple(numbered_events(5)), preference_text=None, bought_titles=())


def _event_ids(request: "ExplanationRequest") -> list[EventId]:
    return [event.event_id for event in request.events]


def _chat(**settings: Any) -> "FakeChatModel":
    from recommendation.infrastructure.fakes.chat import FakeChatModel

    return FakeChatModel(**settings)


async def test_explain_all_is_the_default_and_explains_every_event() -> None:
    """Design SR-09: without a key the service uses FakeChatModel explaining every event, with one short
    sentence each."""
    request = _request()

    explanations = await _chat().explain(request)

    assert list(explanations) == _event_ids(request)
    for explanation in explanations.values():
        assert explanation.strip()
        assert len(explanation) <= EXPLANATION_MAX_LENGTH


async def test_invent_event_adds_an_id_that_was_not_retrieved() -> None:
    """Req The chat model only explains retrieved events - Scenario: Invented event, at fake level: the answer
    explains every retrieved event and one more id."""
    from recommendation.infrastructure.fakes.chat import ChatMode

    request = _request()

    explanations = await _chat(mode=ChatMode.INVENT_EVENT).explain(request)

    retrieved = set(_event_ids(request))
    assert retrieved < set(explanations)
    assert len(set(explanations) - retrieved) == 1


async def test_explain_some_explains_only_the_first_events() -> None:
    """Req The chat model only explains retrieved events - Scenario: Event without an explanation, at fake
    level: with explain_first=4, only the first 4 of the 5 retrieved events are explained."""
    from recommendation.infrastructure.fakes.chat import ChatMode

    request = _request()

    explanations = await _chat(mode=ChatMode.EXPLAIN_SOME, explain_first=4).explain(request)

    assert list(explanations) == _event_ids(request)[:4]


async def test_fail_raises_model_unavailable() -> None:
    """Req Recommendations work without the chat model - Scenario: Chat model error, at fake level."""
    from recommendation.application.ports import ModelUnavailable
    from recommendation.infrastructure.fakes.chat import ChatMode

    with pytest.raises(ModelUnavailable):
        await _chat(mode=ChatMode.FAIL).explain(_request())


async def test_never_answer_does_not_answer() -> None:
    """Req Recommendations work without the chat model - Scenario: Chat model timeout, at fake level: only the
    caller's time limit ends the call (SR-07)."""
    from recommendation.infrastructure.fakes.chat import ChatMode

    with pytest.raises(TimeoutError):
        async with asyncio.timeout(0.05):
            await _chat(mode=ChatMode.NEVER_ANSWER).explain(_request())


async def test_mode_can_change_after_construction() -> None:
    """Req Recommendations work without the chat model - Scenario: Chat model available again, at fake level:
    the mode stays mutable, so the same chat model goes from FAIL to EXPLAIN_ALL between two requests."""
    from recommendation.application.ports import ModelUnavailable
    from recommendation.infrastructure.fakes.chat import ChatMode

    chat = _chat(mode=ChatMode.FAIL)
    request = _request()
    with pytest.raises(ModelUnavailable):
        await chat.explain(request)

    chat.mode = ChatMode.EXPLAIN_ALL

    assert list(await chat.explain(request)) == _event_ids(request)


@pytest.mark.parametrize("mode_name", ["EXPLAIN_ALL", "INVENT_EVENT", "EXPLAIN_SOME", "FAIL", "NEVER_ANSWER"])
async def test_every_request_is_recorded(mode_name: str) -> None:
    """Design SR-06: every fake records what it receives, in every mode, so tests can inspect what the chat
    model got."""
    from recommendation.application.ports import ModelUnavailable
    from recommendation.infrastructure.fakes.chat import ChatMode

    chat = _chat(mode=ChatMode[mode_name], explain_first=4)
    request = _request()

    with contextlib.suppress(ModelUnavailable, TimeoutError):
        async with asyncio.timeout(0.05):
            await chat.explain(request)

    assert chat.requests == [request]
