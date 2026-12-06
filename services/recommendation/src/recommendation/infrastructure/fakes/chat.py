"""FakeChatModel: the deterministic chat model used without GEMINI_API_KEY (SR-09).

Design, Ports and Parallel Work: it takes its behavior in the constructor, and the mode stays mutable so a
test can make it available again between two requests.
"""

from enum import StrEnum

from recommendation.application.ports import ExplanationRequest, ModelUnavailable
from recommendation.domain.models import CatalogEvent, EventId
from recommendation.infrastructure.fakes.behavior import wait_forever

INVENTED_EVENT_ID = EventId("evt-invented-by-the-chat-model")

# Without a Gemini key these sentences are what users see, so the catalog type becomes a Spanish label.
TYPE_LABELS = {
    "CONCERT": "un concierto",
    "FESTIVAL": "un festival",
    "THEATER": "una obra de teatro",
    "SPORTS": "un evento deportivo",
    "CONFERENCE": "una conferencia",
}
DEFAULT_TYPE_LABEL = "un evento"


class ChatMode(StrEnum):
    EXPLAIN_ALL = "EXPLAIN_ALL"
    INVENT_EVENT = "INVENT_EVENT"
    EXPLAIN_SOME = "EXPLAIN_SOME"
    FAIL = "FAIL"
    NEVER_ANSWER = "NEVER_ANSWER"


class FakeChatModel:
    """Explains every event by default. INVENT_EVENT also explains an id that was not retrieved,
    EXPLAIN_SOME explains only the first `explain_first` events, FAIL raises ModelUnavailable and NEVER_ANSWER
    never returns."""

    def __init__(self, *, mode: ChatMode = ChatMode.EXPLAIN_ALL, explain_first: int = 0) -> None:
        self.mode = mode
        self.explain_first = explain_first
        self.requests: list[ExplanationRequest] = []

    async def explain(self, request: ExplanationRequest) -> dict[EventId, str]:
        self.requests.append(request)
        if self.mode is ChatMode.FAIL:
            raise ModelUnavailable("the fake chat model is set to fail")
        if self.mode is ChatMode.NEVER_ANSWER:
            await wait_forever()
        events = request.events
        if self.mode is ChatMode.EXPLAIN_SOME:
            events = events[: self.explain_first]
        explanations = {event.event_id: _sentence(event) for event in events}
        if self.mode is ChatMode.INVENT_EVENT:
            explanations[INVENTED_EVENT_ID] = "Un evento que nadie recuperó."
        return explanations


def _sentence(event: CatalogEvent) -> str:
    # A catalog title has at most 200 characters, so the sentence stays within the 300 the service accepts.
    return f"Te puede interesar «{event.title}», {TYPE_LABELS.get(event.type, DEFAULT_TYPE_LABEL)}."
