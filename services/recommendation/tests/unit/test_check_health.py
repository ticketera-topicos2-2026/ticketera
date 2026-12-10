"""Unit tests of the check-health use case, with no FastAPI (change e2-semantic-recommendations, task 1.13;
spec platform/service-health).

They pin what the API tests cannot see: a cancelled check is not turned into a report, and the error of the
index never reaches a log record. Every await runs inside `anyio.fail_after`, so a check that ignores its
cancellation fails the test instead of hanging.
"""

import asyncio
import logging

import anyio
import pytest

from recommendation.application import health
from recommendation.application.health import HealthReport, check_health
from tests.adapters import SECRET, LeakingIndexStore, NeverAnsweringIndexStore

SERVICE = "recommendation"
DEADLINE_SECONDS = 1.0


@pytest.mark.anyio
async def test_a_cancelled_check_propagates_the_cancellation(monkeypatch: pytest.MonkeyPatch) -> None:
    """SR-07: the check catches Exception, never BaseException, so cancelling the request that runs it still
    cancels it, instead of producing an unavailable report."""
    monkeypatch.setattr(health, "INDEX_CHECK_TIMEOUT_SECONDS", 60.0)
    task = asyncio.create_task(check_health(SERVICE, NeverAnsweringIndexStore()))
    await asyncio.sleep(0.05)

    task.cancel()

    with anyio.fail_after(DEADLINE_SECONDS), pytest.raises(asyncio.CancelledError):
        await task


@pytest.mark.anyio
async def test_the_error_of_the_index_is_never_logged(caplog: pytest.LogCaptureFixture) -> None:
    """Req: The health response reveals no internal details. Scenario: Response while the database is
    unavailable: the error message of the index, which can hold a path or a secret, is neither returned nor
    logged; only its type is."""
    caplog.set_level(logging.DEBUG)

    with anyio.fail_after(DEADLINE_SECONDS):
        report = await check_health(SERVICE, LeakingIndexStore())

    assert report == HealthReport(status="unavailable", service=SERVICE, database="unavailable")
    assert [record.getMessage() for record in caplog.records] == [
        "The embedded index cannot be read: RuntimeError"
    ]
    assert SECRET not in caplog.text
    assert all(record.exc_info is None for record in caplog.records)
