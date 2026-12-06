"""Unit tests of the Gemini embedding adapter with a simulated httpx transport (SR-08; spec
event-recommendations, Req Models receive no personal data).

The adapter calls `POST /v1beta/models/gemini-embedding-2:batchEmbedContents` with 768 output dimensions
and at most 20 texts per request. The key goes only in the `x-goog-api-key` header. The body holds only
event texts or the preference text, with the task written in the text as the model's documentation asks,
since gemini-embedding-2 takes no task type. An error status, a timeout or a body that is not one vector of
768 numbers per text raise ModelUnavailable.
"""

import json
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

import httpx
import pytest

from recommendation.application.ports import ModelUnavailable
from recommendation.domain.models import PreferenceText
from tests.builders import catalog_event, numbered_events

if TYPE_CHECKING:
    from recommendation.infrastructure.gemini_embedding import GeminiEmbeddingModel

pytestmark = pytest.mark.anyio

API_KEY = "test-gemini-key-not-real"
DIMENSIONS = 768
Handler = Callable[[httpx.Request], httpx.Response]


def _model(handler: Handler) -> "GeminiEmbeddingModel":
    from recommendation.infrastructure.gemini_embedding import GeminiEmbeddingModel

    return GeminiEmbeddingModel(api_key=API_KEY, transport=httpx.MockTransport(handler))


def _vector(seed: int) -> list[float]:
    return [float(seed)] + [0.0] * (DIMENSIONS - 1)


class Gemini:
    """A simulated Gemini API that answers one vector per requested text and records every request."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        texts = _body(request)["requests"]
        return httpx.Response(200, json={"embeddings": [{"values": _vector(n)} for n in range(len(texts))]})


def _body(request: httpx.Request) -> dict[str, Any]:
    body: dict[str, Any] = json.loads(request.content)
    return body


def _texts(request: httpx.Request) -> list[str]:
    return [part["text"] for entry in _body(request)["requests"] for part in entry["content"]["parts"]]


async def test_calls_batch_embed_contents_of_gemini_embedding_2() -> None:
    """SR-08: the adapter asks POST .../v1beta/models/gemini-embedding-2:batchEmbedContents, one request entry
    per text, each for the same model and with 768 output dimensions."""
    gemini = Gemini()

    await _model(gemini).embed_events([catalog_event("evt-1"), catalog_event("evt-2")])

    request = gemini.requests[0]
    assert request.method == "POST"
    assert str(request.url) == (
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-embedding-2:batchEmbedContents"
    )
    entries = _body(request)["requests"]
    assert len(entries) == 2
    assert {entry["model"] for entry in entries} == {"models/gemini-embedding-2"}
    assert {entry["outputDimensionality"] for entry in entries} == {DIMENSIONS}


async def test_returns_one_vector_per_event_in_order() -> None:
    """The port: one vector per event, in the order of the events."""
    vectors = await _model(Gemini()).embed_events(numbered_events(3))

    assert vectors == [tuple(_vector(0)), tuple(_vector(1)), tuple(_vector(2))]


async def test_sends_at_most_20_events_per_request() -> None:
    """Design, Index Refresh: at most 20 events per request, so 45 events take requests of 20, 20 and 5, and
    their vectors come back in order."""
    gemini = Gemini()

    vectors = await _model(gemini).embed_events(numbered_events(45))

    assert [len(_body(request)["requests"]) for request in gemini.requests] == [20, 20, 5]
    assert len(vectors) == 45


async def test_no_events_sends_no_request() -> None:
    """Embedding no events asks the model nothing."""
    gemini = Gemini()

    assert await _model(gemini).embed_events([]) == []
    assert gemini.requests == []


async def test_key_goes_only_in_a_header() -> None:
    """SR-08, STRIDE: the key goes in the x-goog-api-key header, and never in the URL or the body."""
    gemini = Gemini()

    await _model(gemini).embed_text(PreferenceText("rock"))

    request = gemini.requests[0]
    assert request.headers["x-goog-api-key"] == API_KEY
    assert API_KEY not in str(request.url)
    assert "key" not in request.url.params
    assert API_KEY.encode() not in request.content


async def test_event_request_holds_only_the_event_texts() -> None:
    """Req Models receive no personal data - Scenario: Request content sent to the models, embedding side: the
    body of an event request holds only each event's text, as a document with its title."""
    gemini = Gemini()
    event = catalog_event("evt-1", title="Noche de rock", participants=("Los Eléctricos del Sur",))

    await _model(gemini).embed_events([event])

    assert _texts(gemini.requests[0]) == [f"title: Noche de rock | text: {event.embedding_text()}"]
    assert set(_body(gemini.requests[0])) == {"requests"}
    assert set(_body(gemini.requests[0])["requests"][0]) == {"model", "content", "outputDimensionality"}


async def test_preference_request_holds_only_the_preference_text() -> None:
    """Req Models receive no personal data - Scenario: Request content sent to the models, embedding side: the
    body of a preference request holds only the preference text, as a search query."""
    gemini = Gemini()

    vector = await _model(gemini).embed_text(PreferenceText("  me gusta el jazz  "))

    assert _texts(gemini.requests[0]) == ["task: search result | query: me gusta el jazz"]
    assert vector == tuple(_vector(0))


def test_model_id_names_the_model_and_the_dimensions() -> None:
    """SR-08: model_id names the model and its dimensions, so embeddings of another model or size are never
    mixed with these."""
    assert _model(Gemini()).model_id == "gemini-embedding-2@768"


@pytest.mark.parametrize("status", [400, 403, 429, 500, 503])
async def test_error_status_is_unavailable(status: int) -> None:
    """An error status, such as an exhausted quota (429), raises ModelUnavailable."""
    with pytest.raises(ModelUnavailable):
        await _model(lambda request: httpx.Response(status)).embed_events([catalog_event()])


async def test_timeout_is_unavailable() -> None:
    """A model that does not answer in time raises ModelUnavailable."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("no answer", request=request)

    with pytest.raises(ModelUnavailable):
        await _model(handler).embed_text(PreferenceText("rock"))


async def test_connection_error_is_unavailable() -> None:
    """A model that cannot be reached raises ModelUnavailable."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    with pytest.raises(ModelUnavailable):
        await _model(handler).embed_events([catalog_event()])


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        b"{}",
        b'{"embeddings": []}',
        json.dumps({"embeddings": [{"values": [0.1, 0.2]}]}).encode(),
        json.dumps({"embeddings": [{"values": ["x"] * DIMENSIONS}]}).encode(),
        json.dumps({"embeddings": [{"values": _vector(1)}, {"values": _vector(2)}]}).encode(),
    ],
)
async def test_malformed_body_is_unavailable(body: bytes) -> None:
    """A body that is not one vector of 768 numbers per text raises ModelUnavailable: not JSON, no embeddings,
    another number of vectors, another size, or values that are not numbers."""
    with pytest.raises(ModelUnavailable):
        await _model(lambda request: httpx.Response(200, content=body)).embed_events([catalog_event()])


async def test_error_never_shows_the_key() -> None:
    """STRIDE: the error raised for a failed request never contains the key."""
    with pytest.raises(ModelUnavailable) as raised:
        await _model(lambda request: httpx.Response(403, text=f"bad key {API_KEY}")).embed_text(
            PreferenceText("rock")
        )

    assert API_KEY not in str(raised.value)
    assert API_KEY not in repr(raised.value)
