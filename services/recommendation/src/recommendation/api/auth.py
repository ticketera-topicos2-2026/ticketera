"""Authentication adapter of the recommendation service (token-claims contract of e1-identity-access; spec
recommendation/service-access).

The gateway validated the token, so the service only decodes its payload, without checking the signature or
calling the identity service. Identity and roles come only from the token in the `Authorization` header; any
other header, the query string and the body are ignored for that. Only the platform roles in
`realm_access.roles` count. No setting turns authentication off: a request without a valid bearer token always
gets `401`.
"""

import base64
import binascii
import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, Header, HTTPException, Request, status

from recommendation.api.correlation import CORRELATION_HEADER, well_formed_correlation_id
from recommendation.application.ports import Caller

PLATFORM_ROLES = frozenset({"ADMIN", "EVENT_OWNER", "CLIENT"})
UNAUTHORIZED_HEADERS = {"WWW-Authenticate": "Bearer"}


@dataclass(frozen=True)
class AuthenticatedUser:
    """The caller and the platform roles its token holds."""

    caller: Caller
    roles: frozenset[str]


def _unauthorized(reason: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED, detail=reason, headers=UNAUTHORIZED_HEADERS
    )


def _payload(token: str) -> dict[str, Any]:
    parts = token.split(".")
    if len(parts) != 3:
        raise _unauthorized("Malformed bearer token")
    segment = parts[1]
    try:
        decoded = json.loads(base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4)))
    except (binascii.Error, ValueError) as error:
        raise _unauthorized("The token payload cannot be decoded") from error
    if not isinstance(decoded, dict):
        raise _unauthorized("The token payload cannot be decoded")
    return decoded


def _platform_roles(payload: dict[str, Any]) -> frozenset[str]:
    """Only ADMIN, EVENT_OWNER and CLIENT from realm_access.roles; every other role or claim is ignored."""
    realm_access = payload.get("realm_access")
    roles = realm_access.get("roles") if isinstance(realm_access, dict) else None
    if not isinstance(roles, list):
        return frozenset()
    return frozenset(role for role in roles if isinstance(role, str)) & PLATFORM_ROLES


def authenticated_user(
    request: Request, authorization: Annotated[str | None, Header()] = None
) -> AuthenticatedUser:
    scheme, _, token = (authorization or "").partition(" ")
    if authorization is None or scheme.lower() != "bearer" or not token.strip():
        raise _unauthorized("A bearer token is required")
    payload = _payload(token.strip())
    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub:
        raise _unauthorized("The token has no subject")
    # The request log records the accepted sub (e1-request-log, RL-06).
    request.state.user_id = sub
    caller = Caller(
        sub=sub,
        # Forwarded to sales unchanged, and to no other destination (SR-02).
        authorization=authorization,
        correlation_id=well_formed_correlation_id(request.headers.getlist(CORRELATION_HEADER)),
    )
    return AuthenticatedUser(caller=caller, roles=_platform_roles(payload))


def require_role(role: str) -> Callable[[AuthenticatedUser], Caller]:
    """A dependency that answers `403` unless the token holds `role`, and otherwise gives the `Caller`."""

    def caller_with_role(user: Annotated[AuthenticatedUser, Depends(authenticated_user)]) -> Caller:
        if role not in user.roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail=f"This operation requires the {role} role"
            )
        return user.caller

    return caller_with_role
