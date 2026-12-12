"""HTTP adapter reading the caller's order history from sales (SR-01, SR-02)."""

import httpx

from recommendation.application.ports import Caller, OrderHistoryUnavailable
from recommendation.domain.models import EventId
from recommendation.infrastructure.http import new_http_client

PAGE_LIMIT = 100
TIMEOUT_SECONDS = 5.0


class SalesOrderHistory:
    """Reads GET /orders from the sales service over the internal backend network."""

    def __init__(
        self,
        base_url: str = "http://sales:8000",
        *,
        timeout: float = TIMEOUT_SECONDS,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._transport = transport

    def build_client(self) -> httpx.AsyncClient:
        return new_http_client(
            base_url=self._base_url,
            timeout=self._timeout,
            transport=self._transport,
        )

    async def bought_event_ids(self, caller: Caller) -> list[EventId]:
        headers: dict[str, str] = {"Authorization": caller.authorization}
        if caller.correlation_id is not None:
            headers["X-Correlation-ID"] = caller.correlation_id

        event_ids: list[EventId] = []
        offset = 0

        try:
            async with self.build_client() as client:
                while True:
                    response = await client.get(
                        "/orders",
                        params={"limit": PAGE_LIMIT, "offset": offset},
                        headers=headers,
                    )
                    if response.status_code != 200:
                        raise OrderHistoryUnavailable(f"sales returned HTTP {response.status_code}")

                    payload = response.json()
                    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
                        raise OrderHistoryUnavailable("malformed response from sales")

                    items = payload["items"]
                    total = payload.get("total", len(items))
                    if not isinstance(total, int):
                        raise OrderHistoryUnavailable("malformed total from sales")

                    for item in items:
                        if not isinstance(item, dict) or not isinstance(item.get("event_id"), str):
                            raise OrderHistoryUnavailable("malformed order item from sales")
                        event_ids.append(EventId(item["event_id"]))

                    offset += len(items)
                    if not items or offset >= total:
                        break
        except OrderHistoryUnavailable:
            raise
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            raise OrderHistoryUnavailable("failed to read order history from sales") from exc

        return event_ids
