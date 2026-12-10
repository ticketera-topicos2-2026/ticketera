"""Acceptance tests of the request log on the recommendation app (change e2-semantic-recommendations,
task 1.10).

Spec recommendation/service-access (Req Recommendation requests are logged like those of the other services)
and platform/request-log. The app writes its lines to standard output, captured here with capfd. The test-only
admin route also writes sentinel lines there, so `logged_lines` keeps only the lines that parse as JSON
objects. Each request about the logged user also carries an `X-User-Id` header naming another user, which must
never be logged as `user_id`.
"""

import logging
import re
from typing import Any

import pytest

from tests.acceptance.support import (
    ADMIN_ROUTE,
    ADMIN_SUB,
    CLIENT_SUB,
    CORRELATION_ID,
    HEADER_SEGMENT,
    OTHER_SUB,
    app_under_test,
    bearer,
    logged_lines,
    raw_segment,
)

FIELDS = {
    "timestamp",
    "service",
    "correlation_id",
    "method",
    "route",
    "status",
    "duration_seconds",
    "user_id",
}
FORGED_IDENTITY = {"X-User-Id": OTHER_SUB}
PREFERENCE_MARKER = "preferencia-marcador-5d8e"
PREFERENCE_TEXT = f"Me gustan los conciertos de jazz {PREFERENCE_MARKER}"
# httpx logs each request of the test client, query string included, at INFO; that line is the client's, not
# the service's.
TEST_CLIENT_URL = "http://testserver/"


def service_records(caplog: pytest.LogCaptureFixture) -> list[str]:
    """Every captured log record, except the test client's own request lines."""
    return [
        f"{record.name} {record.getMessage()} {record.args!r} {record.exc_text}"
        for record in caplog.records
        if not (record.name == "httpx" and TEST_CLIENT_URL in record.getMessage())
    ]


def only_line(output: str) -> dict[str, Any]:
    lines = logged_lines(output)
    assert len(lines) == 1, lines
    return lines[0]


def test_each_request_writes_one_line_with_the_fixed_fields(capfd: pytest.CaptureFixture[str]) -> None:
    """Req: Recommendation requests are logged like those of the other services.

    Also platform/request-log, Req: Every backend service writes one log line per request. Scenario:
    Successful request. Req: The request log line has a fixed set of fields. Scenario: Fields of a request log
    line.
    """
    headers = {**bearer(ADMIN_SUB, "ADMIN"), "X-Correlation-ID": CORRELATION_ID}

    response = app_under_test().client.post(ADMIN_ROUTE, headers=headers)

    line = only_line(capfd.readouterr().out)
    assert response.status_code == 200
    assert set(line) == FIELDS
    assert line["service"] == "recommendation"
    assert line["correlation_id"] == CORRELATION_ID
    assert line["method"] == "POST"
    assert line["route"] == ADMIN_ROUTE
    assert line["status"] == 200
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}\+00:00", line["timestamp"])
    assert isinstance(line["duration_seconds"], float)
    assert line["duration_seconds"] >= 0


def test_accepted_request_logs_the_token_sub(capfd: pytest.CaptureFixture[str]) -> None:
    """Platform/request-log, Req: The logged user is the token's sub.

    Scenarios: Authenticated request; Forged identity header.
    """
    response = app_under_test().client.post(
        ADMIN_ROUTE, headers={**bearer(ADMIN_SUB, "ADMIN"), **FORGED_IDENTITY}
    )

    out = capfd.readouterr().out
    line = only_line(out)
    assert response.status_code == 200
    assert (line["status"], line["user_id"]) == (200, ADMIN_SUB)
    assert OTHER_SUB not in out


def test_request_refused_with_403_logs_the_token_sub(capfd: pytest.CaptureFixture[str]) -> None:
    """Platform/request-log, Req: Every backend service writes one log line per request.

    Scenario: Request rejected by the service's access rules. Also Req: The logged user is the token's sub.
    Scenario: Forged identity header.
    """
    response = app_under_test().client.post(
        ADMIN_ROUTE, headers={**bearer(CLIENT_SUB, "CLIENT"), **FORGED_IDENTITY}
    )

    out = capfd.readouterr().out
    line = only_line(out)
    assert response.status_code == 403
    assert (line["status"], line["user_id"]) == (403, CLIENT_SUB)
    assert OTHER_SUB not in out


def test_token_that_cannot_be_decoded_logs_a_null_user(capfd: pytest.CaptureFixture[str]) -> None:
    """Platform/request-log, Req: Every backend service writes one log line per request.

    Scenario: Token whose payload cannot be decoded. Also Req: The logged user is the token's sub: a forged
    identity header is not logged when the token is refused.
    """
    undecodable = f"Bearer {HEADER_SEGMENT}.{raw_segment(b'not json')}.c2ln"

    response = app_under_test().client.post(
        ADMIN_ROUTE, headers={"Authorization": undecodable, **FORGED_IDENTITY}
    )

    out = capfd.readouterr().out
    line = only_line(out)
    assert response.status_code == 401
    assert (line["status"], line["user_id"]) == (401, None)
    assert OTHER_SUB not in out


def test_request_with_a_preference_text(
    capfd: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    """Req: Recommendation requests are logged like those of the other services.

    Scenario: Request with a preference text (RL-08: the query string is never logged). The line names the
    route and the CLIENT's sub, never the text.
    """
    caplog.set_level(logging.DEBUG)

    response = app_under_test().client.get(
        "/recommendations", params={"preference_text": PREFERENCE_TEXT}, headers=bearer(CLIENT_SUB, "CLIENT")
    )

    out, err = capfd.readouterr()
    output = "\n".join([out, err, *service_records(caplog)])
    line = only_line(out)
    assert response.status_code == 200
    assert set(line) == FIELDS
    assert (line["service"], line["method"]) == ("recommendation", "GET")
    assert (line["route"], line["status"], line["user_id"]) == ("/recommendations", 200, CLIENT_SUB)
    assert PREFERENCE_MARKER not in output
    assert "preference_text" not in output
