"""The gateway's correlation id (e1-request-log, RL-01, RL-03).

The single definition of its header and its form: the authentication adapter uses it to build the `Caller`,
and the request log middleware of task 1.11 uses it for the `correlation_id` field. The service never
generates one.
"""

import re
from collections.abc import Sequence

CORRELATION_HEADER = "x-correlation-id"
# The gateway's $request_id: 32 lowercase hexadecimal characters.
CORRELATION_ID_PATTERN = re.compile(r"[0-9a-f]{32}")


def well_formed_correlation_id(values: Sequence[str]) -> str | None:
    """The id when the header appears exactly once with the gateway's form, otherwise None."""
    if len(values) != 1:
        return None
    return values[0] if CORRELATION_ID_PATTERN.fullmatch(values[0]) else None
