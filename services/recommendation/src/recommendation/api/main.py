"""Composition root: wires the adapters and exposes the ASGI app.

`bin/run` and the image's CMD start `recommendation.api.main:app`. The index is Chroma in the folder of the
volume ticketera-recommendation-index (SR-03); it opens on first use, so building the adapters touches no file
(SR-15). The refresh reads the public catalog API. With GEMINI_API_KEY the events are embedded and explained
by Gemini; without it, or with it blank as in .env.example, by the deterministic KeywordEmbeddingModel and
FakeChatModel, so the service runs without a key (SR-09). Each model has an index of its own, so their
embeddings are never mixed. With REDIS_URL the results are cached in Redis, and without it in the memory of
the process (CS-08); the cache connects on first use, so a stopped Redis never stops the service from
starting.
"""

import os
from collections.abc import Mapping
from pathlib import Path

from recommendation.api.adapters import ServiceAdapters
from recommendation.api.app import create_app
from recommendation.application.ports import ChatModel, EmbeddingModel, RecommendationCache
from recommendation.infrastructure.cache import InMemoryRecommendationCache
from recommendation.infrastructure.catalog_reader import HttpCatalogReader
from recommendation.infrastructure.chroma_index_store import ChromaEventIndexStore
from recommendation.infrastructure.fakes.chat import FakeChatModel
from recommendation.infrastructure.fakes.embedding import KeywordEmbeddingModel
from recommendation.infrastructure.gemini_chat import GeminiChatModel
from recommendation.infrastructure.gemini_embedding import GeminiEmbeddingModel
from recommendation.infrastructure.redis_cache import RedisRecommendationCache
from recommendation.infrastructure.sales_order_history import SalesOrderHistory

# The mount point of the volume, created by the image for its non-root user (Dockerfile).
INDEX_PATH = Path("/var/lib/recommendation/index")
GEMINI_API_KEY = "GEMINI_API_KEY"
REDIS_URL = "REDIS_URL"


def build_adapters(
    *, environ: Mapping[str, str] = os.environ, index_path: Path = INDEX_PATH
) -> ServiceAdapters:
    """The adapters of the service, from its environment. Tests pass their own environment and folder."""
    embedding_model = embedding_model_for(environ)
    return ServiceAdapters(
        index_store=ChromaEventIndexStore(path=index_path, model_id=embedding_model.model_id),
        catalog_reader=HttpCatalogReader(),
        embedding_model=embedding_model,
        chat_model=chat_model_for(environ),
        order_history=SalesOrderHistory(),
        cache=cache_for(environ),
    )


def embedding_model_for(environ: Mapping[str, str]) -> EmbeddingModel:
    """Gemini when the environment has a key that is not blank, KeywordEmbeddingModel otherwise (SR-09)."""
    api_key = environ.get(GEMINI_API_KEY, "").strip()
    if api_key:
        return GeminiEmbeddingModel(api_key=api_key)
    return KeywordEmbeddingModel()


def chat_model_for(environ: Mapping[str, str]) -> ChatModel:
    """Gemini when the environment has a key that is not blank, FakeChatModel otherwise (SR-09)."""
    api_key = environ.get(GEMINI_API_KEY, "").strip()
    if api_key:
        return GeminiChatModel(api_key=api_key)
    return FakeChatModel()


def cache_for(environ: Mapping[str, str]) -> RecommendationCache:
    """Redis when the environment has a URL that is not blank, the memory of the process otherwise (CS-08)."""
    url = environ.get(REDIS_URL, "").strip()
    if url:
        return RedisRecommendationCache(url)
    return InMemoryRecommendationCache()


app = create_app(build_adapters())
