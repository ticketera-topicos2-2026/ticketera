"""GeminiEmbeddingModel: the EmbeddingModel port over the Gemini REST API (SR-08, D-42).

It calls `batchEmbedContents` of `gemini-embedding-2` with 768 output dimensions, which the model returns
normalized. gemini-embedding-2 takes no task type, so, as its documentation asks, the task goes in the text:
an event is a document with its title, and a preference text is a search query. The body holds nothing else
(Req Models receive no personal data). The key goes only in a header, and no error repeats what the API
answered, since an answer could quote the key.
"""

from collections.abc import Sequence

import httpx
from pydantic import BaseModel, ValidationError

from recommendation.application.ports import ModelUnavailable
from recommendation.domain.models import CatalogEvent, PreferenceText, Vector
from recommendation.infrastructure.http import new_http_client

GEMINI_URL = "https://generativelanguage.googleapis.com"
MODEL = "gemini-embedding-2"
DIMENSIONS = 768
MAX_TEXTS_PER_REQUEST = 20
# Per request. The use case applies its own, shorter limit to the embedding of a preference text (SR-07).
TIMEOUT_SECONDS = 10.0


class _Embedding(BaseModel):
    values: list[float]


class _Response(BaseModel):
    embeddings: list[_Embedding]


class GeminiEmbeddingModel:
    def __init__(
        self,
        *,
        api_key: str,
        timeout: float = TIMEOUT_SECONDS,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = api_key
        self._timeout = timeout
        self._transport = transport

    def __repr__(self) -> str:
        return f"GeminiEmbeddingModel(model_id={self.model_id!r})"

    @property
    def model_id(self) -> str:
        return f"{MODEL}@{DIMENSIONS}"

    async def embed_events(self, events: Sequence[CatalogEvent]) -> list[Vector]:
        texts = [f"title: {event.title} | text: {event.embedding_text()}" for event in events]
        vectors: list[Vector] = []
        for start in range(0, len(texts), MAX_TEXTS_PER_REQUEST):
            vectors.extend(await self._embed(texts[start : start + MAX_TEXTS_PER_REQUEST]))
        return vectors

    async def embed_text(self, text: PreferenceText) -> Vector:
        (vector,) = await self._embed([f"task: search result | query: {text.value}"])
        return vector

    async def _embed(self, texts: Sequence[str]) -> list[Vector]:
        body = {
            "requests": [
                {
                    "model": f"models/{MODEL}",
                    "content": {"parts": [{"text": text}]},
                    "outputDimensionality": DIMENSIONS,
                }
                for text in texts
            ]
        }
        try:
            async with new_http_client(
                base_url=GEMINI_URL, timeout=self._timeout, transport=self._transport
            ) as client:
                response = await client.post(
                    f"/v1beta/models/{MODEL}:batchEmbedContents",
                    json=body,
                    headers={"x-goog-api-key": self._api_key},
                )
        except httpx.HTTPError as error:
            raise ModelUnavailable(
                f"the embedding model could not be reached: {type(error).__name__}"
            ) from None
        if response.status_code != httpx.codes.OK:
            raise ModelUnavailable(f"the embedding model answered {response.status_code}")
        return _vectors(response.content, expected=len(texts))


def _vectors(content: bytes, *, expected: int) -> list[Vector]:
    try:
        embeddings = _Response.model_validate_json(content).embeddings
    except ValidationError:
        raise ModelUnavailable(
            "the embedding model answered a body that is not a list of embeddings"
        ) from None
    if len(embeddings) != expected:
        raise ModelUnavailable(f"the embedding model answered {len(embeddings)} vectors for {expected} texts")
    if any(len(embedding.values) != DIMENSIONS for embedding in embeddings):
        raise ModelUnavailable(f"the embedding model answered vectors that do not have {DIMENSIONS} values")
    return [tuple(embedding.values) for embedding in embeddings]
