"""Router of GET /recommendations (spec recommendation/event-recommendations; design, API Contracts).

The statuses of the contract come from here: 401 and 403 from `require_role`, 422 from the 200-character
limit on the raw query value, and 503 when the index cannot be read. The query string, and so the preference
text, is never logged (SR-13, RL-08).
"""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from recommendation.api.adapters import ServiceAdapters, get_adapters
from recommendation.api.auth import require_role
from recommendation.api.schemas import RecommendationList
from recommendation.application.ports import Caller, IndexUnavailable
from recommendation.application.recommend_events import RecommendEvents
from recommendation.domain.models import PreferenceText

logger = logging.getLogger(__name__)

router = APIRouter()


def recommend_events(adapters: Annotated[ServiceAdapters, Depends(get_adapters)]) -> RecommendEvents:
    """The only place that builds the use case from the adapters. It holds no state of its own, so one per
    request costs nothing; a test can replace it through `app.dependency_overrides`, for example to set the
    clock."""
    return RecommendEvents(
        index_store=adapters.index_store,
        order_history=adapters.order_history,
        embedding_model=adapters.embedding_model,
        chat_model=adapters.chat_model,
        cache=adapters.cache,
    )


# An async route: the ports are asynchronous and the use case applies the time limits (SR-07).
@router.get("/recommendations", operation_id="get_recommendations")
async def get_recommendations(
    caller: Annotated[Caller, Depends(require_role("CLIENT"))],
    use_case: Annotated[RecommendEvents, Depends(recommend_events)],
    # The limit applies to the text as sent, like maxLength in openapi.yaml; a longer one answers 422 naming
    # preference_text before the route runs, so no model receives it.
    preference_text: Annotated[str | None, Query(max_length=PreferenceText.MAX_LENGTH)] = None,
) -> RecommendationList:
    """Up to 5 upcoming events for the CLIENT of the token. A text made only of spaces counts as not sent."""
    try:
        result = await use_case.execute(caller, PreferenceText.parse(preference_text))
    except IndexUnavailable as error:
        # Only the type of the error is logged, and the body carries a fixed message, as in /health.
        logger.warning("The embedded index cannot be read: %s", type(error).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="The index cannot be read"
        ) from error
    return RecommendationList.of(result)
