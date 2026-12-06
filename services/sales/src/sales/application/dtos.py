"""Data Transfer Objects for sales application layer."""

from dataclasses import dataclass


@dataclass(frozen=True)
class SeatInitDTO:
    seat_id: str
    category: str
    price_centavos: int


@dataclass(frozen=True)
class OrderSummaryDTO:
    """Lightweight order summary without ticket codes (SR-14)."""

    order_id: str
    event_id: str
    status: str
    total_amount_centavos: int
    currency: str


@dataclass(frozen=True)
class OrderSummaryPageDTO:
    """Paginated list of order summaries."""

    items: list[OrderSummaryDTO]
    limit: int
    offset: int
    total: int
