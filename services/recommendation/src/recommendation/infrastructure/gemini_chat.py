"""Gemini REST adapter for ChatModel (SR-08, SR-11)."""

import json
from typing import Any

import httpx

from recommendation.application.ports import ExplanationRequest, ModelUnavailable
from recommendation.domain.models import EventId
from recommendation.infrastructure.http import new_http_client

MODEL_NAME = "gemini-3.5-flash-lite"
DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
TIMEOUT_SECONDS = 5.0


class GeminiChatModel:
    """Calls Gemini generateContent over REST asking for a JSON map of event_id -> Spanish sentence."""

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = TIMEOUT_SECONDS,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._transport = transport

    async def explain(self, request: ExplanationRequest) -> dict[EventId, str]:
        if not request.events:
            return {}

        prompt = _build_prompt(request)
        body: dict[str, Any] = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json"},
        }

        try:
            async with new_http_client(
                base_url=self._base_url,
                timeout=self._timeout,
                transport=self._transport,
            ) as client:
                response = await client.post(
                    f"/models/{MODEL_NAME}:generateContent",
                    headers={"x-goog-api-key": self._api_key},
                    json=body,
                )
        except httpx.HTTPError as exc:
            raise ModelUnavailable("Gemini chat request failed") from exc

        if response.status_code != 200:
            raise ModelUnavailable(f"Gemini chat returned HTTP {response.status_code}")

        return _parse_explanations(response)


def _build_prompt(request: ExplanationRequest) -> str:
    payload = {
        "instruction": (
            "Respond ONLY with a JSON object mapping each event_id to one short sentence in Spanish "
            "explaining why the event fits the user. Do not invent event_ids."
        ),
        "preference_text": request.preference_text.value if request.preference_text else None,
        "bought_titles": list(request.bought_titles),
        "events": [
            {
                "event_id": str(ev.event_id),
                "title": ev.title,
                "type": ev.type,
                "participants": list(ev.participants),
                "description": ev.description,
                "venue": f"{ev.venue.name}, {ev.venue.city}",
            }
            for ev in request.events
        ],
    }
    return json.dumps(payload, ensure_ascii=False)


def _parse_explanations(response: httpx.Response) -> dict[EventId, str]:
    try:
        data = response.json()
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        parsed = json.loads(text)
    except (ValueError, TypeError, KeyError, IndexError) as exc:
        raise ModelUnavailable("malformed response from Gemini chat") from exc

    if not isinstance(parsed, dict):
        raise ModelUnavailable("Gemini chat response JSON is not an object")

    return {EventId(k): v for k, v in parsed.items() if isinstance(k, str) and isinstance(v, str)}
