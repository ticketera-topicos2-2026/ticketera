"""Unit tests of FakeOrderHistory, the fake of the OrderHistory port (design, Ports and Parallel Work).

It holds the bought event ids per sub, newest first, can fail or never answer, and records the callers it
receives (SR-06).
"""

import asyncio
from typing import TYPE_CHECKING, Any

import pytest

from recommendation.domain.models import EventId

if TYPE_CHECKING:
    from recommendation.application.ports import Caller
    from recommendation.infrastructure.fakes.order_history import FakeOrderHistory

pytestmark = pytest.mark.anyio

ORDERS = {"usr-1": [EventId("evt-3"), EventId("evt-1"), EventId("evt-2")]}


def _caller(sub: str = "usr-1") -> "Caller":
    from recommendation.application.ports import Caller

    return Caller(sub=sub, authorization="Bearer header.payload.signature", correlation_id=None)


def _history(**settings: Any) -> "FakeOrderHistory":
    from recommendation.infrastructure.fakes.order_history import FakeOrderHistory

    return FakeOrderHistory(ORDERS, **settings)


async def test_returns_the_bought_event_ids_of_the_caller_newest_first() -> None:
    """Design, Ports and Parallel Work: the order history gives the event ids of the caller's orders, newest
    first, and none for a user without orders."""
    history = _history()

    assert await history.bought_event_ids(_caller("usr-1")) == ["evt-3", "evt-1", "evt-2"]
    assert await history.bought_event_ids(_caller("usr-2")) == []


async def test_fail_raises_order_history_unavailable() -> None:
    """Req Recommendations work without sales - Scenario: Sales stopped, without preference text, at fake
    level."""
    from recommendation.application.ports import OrderHistoryUnavailable
    from recommendation.infrastructure.fakes.behavior import FakeBehavior

    with pytest.raises(OrderHistoryUnavailable):
        await _history(mode=FakeBehavior.FAIL).bought_event_ids(_caller())


async def test_never_answer_does_not_answer() -> None:
    """Req Recommendations are answered within 10 seconds - Scenario: Nothing responds, at fake level: only
    the caller's time limit ends the call (SR-07)."""
    from recommendation.infrastructure.fakes.behavior import FakeBehavior

    with pytest.raises(TimeoutError):
        async with asyncio.timeout(0.05):
            await _history(mode=FakeBehavior.NEVER_ANSWER).bought_event_ids(_caller())


async def test_mode_can_change_after_construction() -> None:
    """Design SR-06: the mode stays mutable, so a test can make sales available again between two
    requests."""
    from recommendation.application.ports import OrderHistoryUnavailable
    from recommendation.infrastructure.fakes.behavior import FakeBehavior

    history = _history(mode=FakeBehavior.FAIL)
    with pytest.raises(OrderHistoryUnavailable):
        await history.bought_event_ids(_caller())

    history.mode = FakeBehavior.ANSWER

    assert await history.bought_event_ids(_caller()) == ["evt-3", "evt-1", "evt-2"]


async def test_records_the_callers_it_receives() -> None:
    """Design SR-06: every fake records what it receives, so tests can check which caller asked."""
    history = _history()
    caller = _caller()

    await history.bought_event_ids(caller)

    assert history.callers == [caller]
