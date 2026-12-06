"""Builders of the test data shared by the recommendation tests."""

from datetime import UTC, datetime

from recommendation.domain.models import CatalogEvent, EventId, Venue

STARTS_AT = datetime(2027, 3, 14, 21, 0, tzinfo=UTC)


def catalog_event(
    event_id: str = "evt-1",
    *,
    title: str = "Noche de rock",
    event_type: str = "CONCERT",
    description: str = "Bandas de rock nacional en vivo.",
    participants: tuple[str, ...] = (),
    starts_at: datetime = STARTS_AT,
) -> CatalogEvent:
    """A published event as the public catalog API lists it; every field can be overridden."""
    return CatalogEvent(
        event_id=EventId(event_id),
        title=title,
        description=description,
        type=event_type,
        participants=participants,
        starts_at=starts_at,
        venue=Venue(name="Estadio Obras", city="Buenos Aires"),
    )


def numbered_events(count: int) -> list[CatalogEvent]:
    """Events evt-1 to evt-<count>, all with the default data."""
    return [catalog_event(f"evt-{number}") for number in range(1, count + 1)]
