"""FakeOrderHistory: a fake of the OrderHistory port with the bought event ids of each sub."""

from collections.abc import Mapping, Sequence

from recommendation.application.ports import Caller, OrderHistoryUnavailable
from recommendation.domain.models import EventId
from recommendation.infrastructure.fakes.behavior import FakeBehavior, wait_forever


class FakeOrderHistory:
    """Returns the event ids of the caller's sub, newest first as given; `mode` stays mutable."""

    def __init__(
        self, orders: Mapping[str, Sequence[EventId]], *, mode: FakeBehavior = FakeBehavior.ANSWER
    ) -> None:
        self.orders = {sub: list(event_ids) for sub, event_ids in orders.items()}
        self.mode = mode
        self.callers: list[Caller] = []

    async def bought_event_ids(self, caller: Caller) -> list[EventId]:
        self.callers.append(caller)
        if self.mode is FakeBehavior.FAIL:
            raise OrderHistoryUnavailable("the fake order history is set to fail")
        if self.mode is FakeBehavior.NEVER_ANSWER:
            await wait_forever()
        return list(self.orders.get(caller.sub, []))
