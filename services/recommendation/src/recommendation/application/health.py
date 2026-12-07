"""Check-health use case (spec platform/service-health).

In this service `database` reports the embedded index (SR-03): it is `ok` when the current snapshot can be
read, even when it is empty. The check gives up on a read that takes longer than INDEX_CHECK_TIMEOUT_SECONDS
(SR-07), so `/health` still answers within the 3 seconds of the spec when the index is stuck.
"""

import asyncio
import logging
from dataclasses import dataclass
from typing import Literal

from recommendation.application.ports import EventIndexStore

logger = logging.getLogger(__name__)

ComponentStatus = Literal["ok", "unavailable"]

# The design names no limit; 2 seconds is the connect timeout of the database probes of sales and catalog,
# well within the 3 seconds of the spec. The index store's current() must stay cancellable for it to work.
INDEX_CHECK_TIMEOUT_SECONDS = 2.0


@dataclass(frozen=True)
class HealthReport:
    """Health of the service; only these three fields ever leave the service (DS-11)."""

    status: ComponentStatus
    service: str
    database: ComponentStatus

    @property
    def is_healthy(self) -> bool:
        return self.status == "ok"


async def check_health(service: str, index_store: EventIndexStore) -> HealthReport:
    """Reports the service as healthy only when the current snapshot of the index can be read in time."""
    try:
        async with asyncio.timeout(INDEX_CHECK_TIMEOUT_SECONDS):
            await index_store.current()
        readable = True
    except Exception as error:  # noqa: BLE001 - any failure to read the index means it is unavailable
        # Exception, never BaseException: a cancellation of the request still propagates. Only the type of
        # the error is logged; its message could carry a path or a secret, and the report never carries it.
        logger.warning("The embedded index cannot be read: %s", type(error).__name__)
        readable = False

    status: ComponentStatus = "ok" if readable else "unavailable"
    return HealthReport(status=status, service=service, database=status)
