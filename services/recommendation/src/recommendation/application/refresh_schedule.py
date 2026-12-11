"""The refresh schedule: runs RefreshIndex as soon as the service starts, then every 60 seconds (design, Index
Refresh; spec event-indexing).

60 seconds keeps a change well within the 5 minutes of the spec. A refresh that fails leaves the index as it
was (RefreshIndex) and is only logged, so the schedule never stops while the service runs; the next run, 60
seconds later, tries again.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable

from recommendation.application.refresh_index import RefreshIndex

logger = logging.getLogger(__name__)

REFRESH_INTERVAL_SECONDS = 60.0

Sleep = Callable[[float], Awaitable[None]]


async def refresh_periodically(
    refresh: RefreshIndex,
    *,
    interval_seconds: float = REFRESH_INTERVAL_SECONDS,
    sleep: Sleep = asyncio.sleep,
) -> None:
    """Refreshes the index, then waits `interval_seconds`, until it is cancelled. `sleep` lets a test hold the
    schedule between runs."""
    while True:
        try:
            await refresh.execute()
        except Exception as error:  # noqa: BLE001 - a failed refresh must never stop the schedule
            # Exception, never BaseException: cancelling the schedule still stops it. Only the type is logged;
            # the message could carry a path or an address.
            logger.warning("The index refresh failed: %s", type(error).__name__)
        await sleep(interval_seconds)
