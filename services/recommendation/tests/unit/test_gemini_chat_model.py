"""Unit tests for GeminiChatModel REST adapter with simulated transport (task 4.13, TDD)."""

import json

import httpx
import pytest

from recommendation.application.ports import ExplanationRequest, ModelUnavailable
from recommendation.domain.models import EventId, PreferenceText
from tests.builders import catalog_event

pytestmark = pytest.mark.anyio


async def test_gemini_chat_model_sends_key_in_header_and_no_personal_data() -> None:
    """Req: Models receive no personal data.
    Scenario: Request content sent to the models (chat side, SR-08).
    """
    from recommendation.infrastructure.gemini_chat import MODEL_NAME, GeminiChatModel

    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "evt-1": "Ideal para vos si te gusta el rock.",
                                            "evt-bad": 12345,
                                            "evt-null": None,
                                        }
                                    )
                                }
                            ]
                        }
                    }
                ]
            },
        )

    adapter = GeminiChatModel(api_key="secret-gemini-key", transport=httpx.MockTransport(handler))
    req = ExplanationRequest(
        events=(catalog_event("evt-1", title="Rock en Obras"),),
        preference_text=PreferenceText("rock nacional"),
        bought_titles=("Recital anterior",),
    )

    explanations = await adapter.explain(req)

    # Non-string values are dropped
    assert explanations == {EventId("evt-1"): "Ideal para vos si te gusta el rock."}

    assert len(captured) == 1
    http_req = captured[0]
    assert MODEL_NAME == "gemini-3.5-flash-lite"
    assert MODEL_NAME in str(http_req.url)
    assert "secret-gemini-key" not in str(http_req.url)
    assert http_req.headers["x-goog-api-key"] == "secret-gemini-key"

    body_text = http_req.content.decode("utf-8")
    assert "Rock en Obras" in body_text
    assert "rock nacional" in body_text
    assert "Recital anterior" in body_text


@pytest.mark.parametrize(
    "handler",
    [
        lambda req: httpx.Response(500, json={"error": "server error"}),
        lambda req: httpx.Response(429, json={"error": "rate limit"}),
        lambda req: httpx.Response(200, text="not-json"),
        lambda req: httpx.Response(200, json={"candidates": []}),
        lambda req: httpx.Response(
            200, json={"candidates": [{"content": {"parts": [{"text": "not-json"}]}}]}
        ),
        lambda req: httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "[1, 2]"}]}}]}),
        lambda req: (_ for _ in ()).throw(httpx.ReadTimeout("timed out", request=req)),
        lambda req: (_ for _ in ()).throw(httpx.ConnectError("network error", request=req)),
    ],
)
async def test_gemini_chat_model_raises_model_unavailable_on_errors(handler: object) -> None:
    """Task 4.13: Error status, timeout, or malformed answer raise ModelUnavailable."""
    from recommendation.infrastructure.gemini_chat import GeminiChatModel

    adapter = GeminiChatModel(
        api_key="secret-gemini-key",
        transport=httpx.MockTransport(handler),  # type: ignore[arg-type]
    )
    req = ExplanationRequest(
        events=(catalog_event("evt-1"),),
        preference_text=None,
        bought_titles=(),
    )

    with pytest.raises(ModelUnavailable):
        await adapter.explain(req)
