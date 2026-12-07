"""Acceptance tests of the token-claims contract on the recommendation service (change
e2-semantic-recommendations, task 1.8; spec recommendation/service-access).

The application has no route that requires ADMIN, and no CLIENT route until task 1.15, so `app_under_test`
adds two routes to the app that `create_app` builds, only in this module and never in the application's
router: `POST /test-only/admin-operation` requires ADMIN and records every operation it performs, so a test
can show that a refused request performed none; `GET /test-only/identity` needs only a valid token and answers
the sub, the platform roles and the correlation id the service took from it, never the Authorization header.

Tokens are unsigned JWTs: the gateway validated them, so the service only decodes the payload (token-claims
contract of e1-identity-access).
"""

import base64
import json
import logging
from dataclasses import dataclass
from typing import Annotated, Any

import pytest
from fastapi import Body, Depends
from fastapi.testclient import TestClient

from recommendation.api.app import create_app
from recommendation.api.auth import AuthenticatedUser, authenticated_user, require_role
from recommendation.application.ports import Caller

ADMIN_ROUTE = "/test-only/admin-operation"
IDENTITY_ROUTE = "/test-only/identity"

ADMIN_SUB = "b2e1d3c4-0000-4000-8000-000000000001"
OWNER_SUB = "b2e1d3c4-0000-4000-8000-000000000002"
CLIENT_SUB = "b2e1d3c4-0000-4000-8000-000000000003"
OTHER_SUB = "b2e1d3c4-0000-4000-8000-000000000004"
LOGGED_SUB = "b2e1d3c4-0000-4000-8000-000000000005"

DEFAULT_ROLES = ("offline_access", "uma_authorization", "default-roles-ticketera")
CORRELATION_ID = "0123456789abcdef0123456789abcdef"
# Written by the admin route while it handles a request: the positive control of the log scenario.
SENTINEL = "test-only-sentinel-7c41"

sentinel_logger = logging.getLogger("tests.acceptance.test_service_access")


@dataclass(frozen=True)
class AppUnderTest:
    client: TestClient
    operations: list[Caller]


def app_under_test() -> AppUnderTest:
    """The application's app, from `create_app`, with the two test-only routes added to it."""
    app = create_app()
    operations: list[Caller] = []

    @app.post(ADMIN_ROUTE)
    def admin_operation(
        caller: Annotated[Caller, Depends(require_role("ADMIN"))],
        body: Annotated[dict[str, Any] | None, Body()] = None,
    ) -> dict[str, str]:
        operations.append(caller)
        print(f"{SENTINEL} stdout {caller.sub}")
        sentinel_logger.warning("%s log %s", SENTINEL, caller.sub)
        return {"performed_by": caller.sub}

    @app.get(IDENTITY_ROUTE)
    def identity(user: Annotated[AuthenticatedUser, Depends(authenticated_user)]) -> dict[str, Any]:
        return {
            "sub": user.caller.sub,
            "roles": sorted(user.roles),
            "correlation_id": user.caller.correlation_id,
        }

    return AppUnderTest(TestClient(app), operations)


def _segment(value: Any) -> str:
    return base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=").decode()


def _raw_segment(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()


HEADER_SEGMENT = _segment({"alg": "RS256", "typ": "JWT"})


def token(sub: str, *roles: str, extra_claims: dict[str, Any] | None = None) -> str:
    payload: dict[str, Any] = {"sub": sub, "realm_access": {"roles": list(roles)}, **(extra_claims or {})}
    return f"{HEADER_SEGMENT}.{_segment(payload)}.{_raw_segment(f'signature-of-{sub}'.encode())}"


def bearer(sub: str, *roles: str, extra_claims: dict[str, Any] | None = None) -> dict[str, str]:
    return {"Authorization": f"Bearer {token(sub, *roles, extra_claims=extra_claims)}"}


def assert_unauthorized(response: Any) -> None:
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_default_roles_of_the_identity_service() -> None:
    """Req: Services take roles only from the platform roles in realm_access.roles.

    Scenario: Default roles of the identity service.
    """
    headers = bearer(CLIENT_SUB, "CLIENT", *DEFAULT_ROLES)

    response = app_under_test().client.get(IDENTITY_ROUTE, headers=headers)

    assert response.status_code == 200
    assert response.json()["roles"] == ["CLIENT"]


def test_role_in_another_claim() -> None:
    """Req: Services take roles only from the platform roles in realm_access.roles.

    Scenario: Role in another claim.
    """
    headers = bearer(
        CLIENT_SUB,
        "CLIENT",
        extra_claims={
            "resource_access": {"recommendation": {"roles": ["ADMIN"]}},
            "role": "ADMIN",
            "groups": ["ADMIN"],
        },
    )
    under_test = app_under_test()

    identity = under_test.client.get(IDENTITY_ROUTE, headers=headers)
    operation = under_test.client.post(ADMIN_ROUTE, headers=headers)

    assert identity.json()["roles"] == ["CLIENT"]
    assert operation.status_code == 403
    assert under_test.operations == []


def test_token_without_realm_roles() -> None:
    """Req: Services take roles only from the platform roles in realm_access.roles.

    Scenario: Token without realm roles.
    """
    headers = {"Authorization": f"Bearer {HEADER_SEGMENT}.{_segment({'sub': OWNER_SUB})}.c2ln"}

    response = app_under_test().client.get(IDENTITY_ROUTE, headers=headers)

    assert response.status_code == 200
    assert response.json()["roles"] == []


def test_forged_identity_header() -> None:
    """Req: Services identify the user only from the token. Scenario: Forged identity header."""
    headers = {**bearer(CLIENT_SUB, "CLIENT"), "X-User-Id": OTHER_SUB}

    response = app_under_test().client.get(IDENTITY_ROUTE, headers=headers)

    assert response.status_code == 200
    assert response.json()["sub"] == CLIENT_SUB


def test_forged_role_in_the_body() -> None:
    """Req: Services identify the user only from the token. Scenario: Forged role in the body."""
    under_test = app_under_test()
    body = {"roles": ["ADMIN"], "realm_access": {"roles": ["ADMIN"]}}

    response = under_test.client.post(ADMIN_ROUTE, json=body, headers=bearer(CLIENT_SUB, "CLIENT"))

    assert response.status_code == 403
    assert under_test.operations == []


def test_client_calls_an_admin_only_endpoint() -> None:
    """Req: Services authorize by role. Scenario: CLIENT calls an ADMIN-only endpoint."""
    under_test = app_under_test()

    response = under_test.client.post(ADMIN_ROUTE, headers=bearer(CLIENT_SUB, "CLIENT"))

    assert response.status_code == 403
    assert under_test.operations == []


def test_event_owner_calls_an_admin_only_endpoint() -> None:
    """Req: Services authorize by role. Scenario: EVENT_OWNER calls an ADMIN-only endpoint."""
    under_test = app_under_test()

    response = under_test.client.post(ADMIN_ROUTE, headers=bearer(OWNER_SUB, "EVENT_OWNER"))

    assert response.status_code == 403
    assert under_test.operations == []


def test_admin_calls_an_admin_only_endpoint() -> None:
    """Req: Services authorize by role. Scenario: ADMIN calls an ADMIN-only endpoint."""
    under_test = app_under_test()

    response = under_test.client.post(ADMIN_ROUTE, headers=bearer(ADMIN_SUB, "ADMIN"))

    assert response.is_success
    assert response.json() == {"performed_by": ADMIN_SUB}
    assert [caller.sub for caller in under_test.operations] == [ADMIN_SUB]


def test_protected_endpoint_reached_without_a_token() -> None:
    """Req: Services authorize by role. Scenario: Protected endpoint reached without a token."""
    under_test = app_under_test()

    response = under_test.client.post(ADMIN_ROUTE)

    assert_unauthorized(response)
    assert under_test.operations == []


def test_valid_token_forwarded_by_the_gateway() -> None:
    """Req: Services trust the token validated by the gateway. Scenario: Valid token forwarded by the gateway.

    The test app has no identity service to call, and the checks run without a network: an accepted token
    proves that the payload alone was read, without checking the signature.
    """
    response = app_under_test().client.get(IDENTITY_ROUTE, headers=bearer(OWNER_SUB, "EVENT_OWNER"))

    assert response.status_code == 200
    assert response.json()["sub"] == OWNER_SUB
    assert response.json()["roles"] == ["EVENT_OWNER"]


@pytest.mark.parametrize(
    "authorization",
    [
        f"Bearer {HEADER_SEGMENT}.{_raw_segment(b'not json')}.c2ln",
        f"Bearer {HEADER_SEGMENT}.{_segment(['not', 'an', 'object'])}.c2ln",
        f"Bearer {HEADER_SEGMENT}.{_segment({'realm_access': {'roles': ['ADMIN']}})}.c2ln",
        f"Bearer {HEADER_SEGMENT}.{_segment({'sub': '', 'realm_access': {'roles': ['ADMIN']}})}.c2ln",
        f"Bearer {HEADER_SEGMENT}.{_segment({'sub': 7, 'realm_access': {'roles': ['ADMIN']}})}.c2ln",
        "Bearer x",
        "Bearer ",
        "Basic dXNlcjpwYXNz",
    ],
    ids=[
        "payload-not-json",
        "payload-not-object",
        "no-sub",
        "empty-sub",
        "sub-not-text",
        "not-a-jwt",
        "empty",
        "basic-scheme",
    ],
)
def test_payload_that_cannot_be_decoded(authorization: str) -> None:
    """Req: Services trust the token validated by the gateway. Scenario: Payload that cannot be decoded.

    A token whose payload has no usable sub, or a header that is not a bearer token, is refused the same way.
    """
    under_test = app_under_test()

    response = under_test.client.post(ADMIN_ROUTE, headers={"Authorization": authorization})

    assert_unauthorized(response)
    assert under_test.operations == []


def test_request_with_a_token_is_logged(
    capfd: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> None:
    """Req: Services never expose or accept tokens outside the Authorization header.

    Scenario: Request with a token is logged.

    Everything the process writes is captured: standard output and error at the file-descriptor level, and
    every log record at DEBUG. The admin route writes a sentinel to both, so the test also proves that the
    capture sees output written while a request is handled; without it, the absence of the token would prove
    nothing while the service has no request log middleware (task 1.11). Both an accepted token and a refused
    one are sent, so an error path that echoed the token would also be caught. Task 1.10 adds that the request
    log line of each request exists in that output.
    """
    caplog.set_level(logging.DEBUG)
    accepted = token(LOGGED_SUB, "ADMIN")
    refused_payload = _raw_segment(b"refused-payload-marker-9e3f")
    refused = f"{HEADER_SEGMENT}.{refused_payload}.{_raw_segment(b'refused-signature')}"
    under_test = app_under_test()

    accepted_response = under_test.client.post(ADMIN_ROUTE, headers={"Authorization": f"Bearer {accepted}"})
    refused_response = under_test.client.post(ADMIN_ROUTE, headers={"Authorization": f"Bearer {refused}"})

    out, err = capfd.readouterr()
    records = [f"{record.getMessage()} {record.args!r}" for record in caplog.records]
    output = "\n".join([out, err, caplog.text, *records])
    assert accepted_response.status_code == 200
    assert refused_response.status_code == 401
    assert f"{SENTINEL} stdout {LOGGED_SUB}" in out
    assert f"{SENTINEL} log {LOGGED_SUB}" in caplog.text
    for secret in (accepted, *accepted.split("."), refused, *refused.split(".")):
        assert secret not in output


def test_token_in_the_query_string() -> None:
    """Req: Services never expose or accept tokens outside the Authorization header.

    Scenario: Token in the query string.
    """
    under_test = app_under_test()

    response = under_test.client.post(ADMIN_ROUTE, params={"access_token": token(ADMIN_SUB, "ADMIN")})

    assert_unauthorized(response)
    assert under_test.operations == []


def test_the_caller_forwards_the_authorization_header_unchanged() -> None:
    """Req: Services identify the user only from the token; SR-02: the user's bearer token goes to sales
    unchanged.

    The `Caller` that reaches the route holds the Authorization header exactly as received, for the order
    history adapter of task 4.11.
    """
    under_test = app_under_test()
    headers = bearer(ADMIN_SUB, "ADMIN")

    under_test.client.post(ADMIN_ROUTE, headers=headers)

    assert [caller.authorization for caller in under_test.operations] == [headers["Authorization"]]


def test_the_caller_holds_the_gateway_correlation_id() -> None:
    """Req: Calls to other services carry the correlation id.

    Scenario: Request followed into sales, at the edge of the service: the `Caller` keeps the gateway's id for
    the order history adapter (RL-01, RL-03).
    """
    headers = {**bearer(CLIENT_SUB, "CLIENT"), "X-Correlation-ID": CORRELATION_ID}

    response = app_under_test().client.get(IDENTITY_ROUTE, headers=headers)

    assert response.json()["correlation_id"] == CORRELATION_ID


@pytest.mark.parametrize(
    "correlation_headers",
    [
        [],
        [("X-Correlation-ID", CORRELATION_ID), ("X-Correlation-ID", CORRELATION_ID)],
        [("X-Correlation-ID", CORRELATION_ID.upper())],
        [("X-Correlation-ID", CORRELATION_ID[:-1])],
        [("X-Correlation-ID", f"{CORRELATION_ID}0")],
        [("X-Correlation-ID", "client-chosen-id")],
    ],
    ids=["missing", "repeated", "uppercase", "too-short", "too-long", "not-hexadecimal"],
)
def test_the_caller_has_no_correlation_id_unless_well_formed(
    correlation_headers: list[tuple[str, str]],
) -> None:
    """Req: Calls to other services carry the correlation id.

    The service never generates one, and takes it only when the gateway's header appears once with 32
    lowercase hexadecimal characters (RL-03).
    """
    headers = [*bearer(CLIENT_SUB, "CLIENT").items(), *correlation_headers]

    response = app_under_test().client.get(IDENTITY_ROUTE, headers=headers)

    assert response.status_code == 200
    assert response.json()["correlation_id"] is None
