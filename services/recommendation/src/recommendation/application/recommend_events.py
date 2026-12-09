"""Recommend-events use case (spec recommendation/event-recommendations).

Task 1.15 gives it only the minimum the API needs: the next upcoming events of the current index snapshot.
Group 4 (C) completes it with the bases, the exclusions, the explanations, the time limits and the cache
(SR-07, SR-10 to SR-12).
"""

from collections.abc import Callable
from datetime import UTC, datetime

from recommendation.application.ports import Caller, EventIndexStore, SearchCriteria
from recommendation.domain.models import Basis, PreferenceText, Recommendation, RecommendationList


def utc_now() -> datetime:
    return datetime.now(UTC)


class RecommendEvents:
    """Recommends at most 5 events to a caller. `clock` gives the current time, so a test can set it; the
    real UTC time is the default."""

    def __init__(self, index_store: EventIndexStore, clock: Callable[[], datetime] = utc_now) -> None:
        self._index_store = index_store
        self._clock = clock

    async def execute(self, caller: Caller, preference_text: PreferenceText | None) -> RecommendationList:
        """The next upcoming events of the current snapshot, earliest first, without explanations, or
        IndexUnavailable.

        Group 4 uses both parameters: `caller` to read the caller's orders from sales and to key the cache,
        and `preference_text` to search the index by it. Until then they are ignored.
        """
        snapshot = await self._index_store.current()
        criteria = SearchCriteria(limit=RecommendationList.MAX_ITEMS, now=self._clock())
        events = await snapshot.next_upcoming(criteria)
        return RecommendationList(Basis.UPCOMING, tuple(Recommendation(event) for event in events))
