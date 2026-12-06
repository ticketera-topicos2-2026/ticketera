"""How a fake answers a call: normally, with an error, or never (SR-07)."""

import asyncio
from enum import StrEnum
from typing import NoReturn


class FakeBehavior(StrEnum):
    ANSWER = "ANSWER"
    FAIL = "FAIL"
    NEVER_ANSWER = "NEVER_ANSWER"


async def wait_forever() -> NoReturn:
    """Never returns: only the caller's time limit ends it, by cancelling the task (SR-07)."""
    await asyncio.Event().wait()
    raise AssertionError("an event nobody sets was set")
