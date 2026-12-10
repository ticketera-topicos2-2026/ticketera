"""Helpers of the recommendation acceptance tests: the real app with two test-only routes, test tokens and the
request log lines of the captured output.

The application has no route that requires ADMIN, and no CLIENT route until task 1.15, so `app_under_test`
adds two routes to the app that `create_app` builds, only in the tests and never in the application's router
(task 1.8): `POST /test-only/admin-operation` requires ADMIN and records every operation it performs, so a
test can show that a refused request performed none; `GET /test-only/identity` needs only a valid token and
answers the sub, the platform roles and the correlation id the service took from it, never the Authorization
header.

Tokens are unsigned JWTs: the gateway validated them, so the service only decodes the payload (token-claims
contract of e1-identity-access).
"""

import base64
import json
import logging
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Body, Depends
from fastapi.testclient import TestClient

from recommendation.api.adapters import ServiceAdapters
from recommendation.api.app import create_app
from recommendation.api.auth import AuthenticatedUser, authenticated_user, require_role
from recommendation.application.ports import Caller
from tests.adapters import fake_adapters

ADMIN_ROUTE = "/test-only/admin-operation"
IDENTITY_ROUTE = "/test-only/identity"

ADMIN_SUB = "b2e1d3c4-0000-4000-8000-000000000001"
OWNER_SUB = "b2e1d3c4-0000-4000-8000-000000000002"
CLIENT_SUB = "b2e1d3c4-0000-4000-8000-000000000003"
OTHER_SUB = "b2e1d3c4-0000-4000-8000-000000000004"

# The gateway's $request_id: 32 lowercase hexadecimal characters (RL-01).
CORRELATION_ID = "0123456789abcdef0123456789abcdef"
# Written by the admin route to standard output and to a logger while it handles a request, so a test can show
# that the capture sees what is written then.
SENTINEL = "test-only-sentinel-7c41"

sentinel_logger = logging.getLogger("tests.acceptance.support")


@dataclass(frozen=True)
class AppUnderTest:
    client: TestClient
    operations: list[Caller]


def app_under_test(adapters: ServiceAdapters | None = None) -> AppUnderTest:
    """The application's app, from `create_app` with these adapters or the fakes, and the two test-only routes
    added to it."""
    app = create_app(adapters if adapters is not None else fake_adapters())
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


def segment(value: Any) -> str:
    """A token segment holding `value` as JSON."""
    return raw_segment(json.dumps(value).encode())


def raw_segment(value: bytes) -> str:
    """A token segment holding any bytes, such as a payload that is not JSON."""
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()


HEADER_SEGMENT = segment({"alg": "RS256", "typ": "JWT"})


def token(sub: str, *roles: str, extra_claims: dict[str, Any] | None = None) -> str:
    payload: dict[str, Any] = {"sub": sub, "realm_access": {"roles": list(roles)}, **(extra_claims or {})}
    return f"{HEADER_SEGMENT}.{segment(payload)}.{raw_segment(f'signature-of-{sub}'.encode())}"


def bearer(sub: str, *roles: str, extra_claims: dict[str, Any] | None = None) -> dict[str, str]:
    return {"Authorization": f"Bearer {token(sub, *roles, extra_claims=extra_claims)}"}


def logged_lines(output: str) -> list[dict[str, Any]]:
    """The request log lines of captured standard output.

    Standard output also holds the sentinel lines of the admin route, so only the lines that parse as JSON
    objects are kept, and every other line is ignored.
    """
    return [line for text in output.splitlines() if (line := _json_object(text)) is not None]


def _json_object(text: str) -> dict[str, Any] | None:
    if not text.startswith("{"):
        return None
    try:
        value = json.loads(text)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None
