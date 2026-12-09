"""Response schemas of the recommendation API (design, API Contracts).

The class names RecommendationList and Recommendation are those of openapi.yaml, which the contract test
compares with the generated schema. Responses are built from the domain's RecommendationList.
"""

from typing import Self

from pydantic import AwareDatetime, BaseModel, Field

from recommendation.domain import models


class Venue(BaseModel):
    name: str
    city: str

    @classmethod
    def of(cls, venue: models.Venue) -> Self:
        return cls(name=venue.name, city=venue.city)


class Recommendation(BaseModel):
    event_id: str
    title: str
    type: str
    starts_at: AwareDatetime
    venue: Venue
    # Required and nullable: a recommendation without an explanation shows null, never leaves the field out.
    explanation: str | None

    @classmethod
    def of(cls, recommendation: models.Recommendation) -> Self:
        event = recommendation.event
        return cls(
            event_id=event.event_id,
            title=event.title,
            type=event.type,
            starts_at=event.starts_at,
            venue=Venue.of(event.venue),
            explanation=recommendation.explanation,
        )


class RecommendationList(BaseModel):
    basis: models.Basis
    items: list[Recommendation] = Field(max_length=models.RecommendationList.MAX_ITEMS)

    @classmethod
    def of(cls, result: models.RecommendationList) -> Self:
        return cls(basis=result.basis, items=[Recommendation.of(item) for item in result.items])
