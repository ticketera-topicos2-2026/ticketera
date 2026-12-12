"""Unit tests for SalesOrderHistory HTTP adapter with simulated transport (task 4.11, TDD)."""

import httpx
import pytest

from recommendation.application.ports import Caller, OrderHistoryUnavailable
from recommendation.domain.models import EventId

pytestmark = pytest.mark.anyio


async def test_sales_order_history_paginates_and_forwards_auth_and_correlation_id() -> None:
    """Req: Calls to other services carry the correlation id.
    Scenario: Request followed into sales, at adapter level (SR-01, SR-02).
    """
    from recommendation.infrastructure.sales_order_history import SalesOrderHistory

    captured_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        offset = int(request.url.params.get("offset", "0"))
        if offset == 0:
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "order_id": "o3",
                            "event_id": "evt-3",
                            "status": "CONFIRMED",
                            "total_amount_centavos": 100,
                            "currency": "ARS",
                        },
                        {
                            "order_id": "o2",
                            "event_id": "evt-2",
                            "status": "CONFIRMED",
                            "total_amount_centavos": 100,
                            "currency": "ARS",
                        },
                    ],
                    "limit": 100,
                    "offset": 0,
                    "total": 3,
                },
            )
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "order_id": "o1",
                        "event_id": "evt-1",
                        "status": "CONFIRMED",
                        "total_amount_centavos": 100,
                        "currency": "ARS",
                    },
                ],
                "limit": 100,
                "offset": 2,
                "total": 3,
            },
        )

    transport = httpx.MockTransport(handler)
    adapter = SalesOrderHistory(base_url="http://sales:8000", transport=transport)
    caller = Caller(sub="usr-1", authorization="Bearer my-jwt-token", correlation_id="corr-abc-123")

    event_ids = await adapter.bought_event_ids(caller)

    assert event_ids == [EventId("evt-3"), EventId("evt-2"), EventId("evt-1")]
    assert len(captured_requests) == 2
    assert captured_requests[0].url.path == "/orders"
    assert captured_requests[0].url.params["limit"] == "100"
    assert captured_requests[0].headers["Authorization"] == "Bearer my-jwt-token"
    assert captured_requests[0].headers["X-Correlation-ID"] == "corr-abc-123"


async def test_sales_order_history_omits_correlation_id_when_none() -> None:
    """Task 4.11: No correlation header when the request had none."""
    from recommendation.infrastructure.sales_order_history import SalesOrderHistory

    captured_headers: list[httpx.Headers] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_headers.append(request.headers)
        return httpx.Response(200, json={"items": [], "limit": 100, "offset": 0, "total": 0})

    adapter = SalesOrderHistory(base_url="http://sales:8000", transport=httpx.MockTransport(handler))
    caller = Caller(sub="usr-1", authorization="Bearer tok", correlation_id=None)

    result = await adapter.bought_event_ids(caller)

    assert result == []
    assert "x-correlation-id" not in captured_headers[0]


@pytest.mark.parametrize(
    "handler",
    [
        lambda req: httpx.Response(503, json={"detail": "unavailable"}),
        lambda req: httpx.Response(401, json={"detail": "unauthorized"}),
        lambda req: httpx.Response(200, text="not-json"),
        lambda req: (_ for _ in ()).throw(httpx.ConnectError("connection refused", request=req)),
        lambda req: (_ for _ in ()).throw(httpx.ReadTimeout("timed out", request=req)),
    ],
)
async def test_sales_order_history_raises_order_history_unavailable_on_errors(
    handler: object,
) -> None:
    """Task 4.11: Error status, malformed body, connection error, or timeout raise OrderHistoryUnavailable."""
    from recommendation.infrastructure.sales_order_history import SalesOrderHistory

    adapter = SalesOrderHistory(
        base_url="http://sales:8000",
        transport=httpx.MockTransport(handler),  # type: ignore[arg-type]
    )
    caller = Caller(sub="usr-1", authorization="Bearer tok", correlation_id="corr-1")

    with pytest.raises(OrderHistoryUnavailable):
        await adapter.bought_event_ids(caller)


def test_sales_order_history_client_disables_redirects_and_env_proxies() -> None:
    """Task 4.11: Follows no redirect and ignores proxy variables."""
    from recommendation.infrastructure.sales_order_history import SalesOrderHistory

    adapter = SalesOrderHistory(base_url="http://sales:8000")
    client = adapter.build_client()
    try:
        assert client.follow_redirects is False
        assert client.trust_env is False
    finally:
        # Close synchronously via private transport or skip async close
        pass
