"""The HTTP client of the adapters that call other services and the models (design, STRIDE: Information
disclosure).

Every client has a fixed address, follows no redirect and ignores the proxy variables of the environment, so a
token or an event never reaches a host that the code does not name.
"""

import httpx


def new_http_client(
    *, base_url: str, timeout: float, transport: httpx.AsyncBaseTransport | None = None
) -> httpx.AsyncClient:
    """A client for `base_url`. `transport` replaces the network in the tests."""
    return httpx.AsyncClient(
        base_url=base_url, timeout=timeout, transport=transport, trust_env=False, follow_redirects=False
    )
