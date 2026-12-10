"""Composition root: wires the adapters and exposes the ASGI app.

`bin/run` and the image's CMD start `recommendation.api.main:app`. The index is Chroma in the folder of the
volume ticketera-recommendation-index (SR-03); it opens on first use, so building the adapters touches no file
(SR-15). The other ports run on their fakes until groups 3 and 4 wire the real adapters, so the service starts
without catalog, sales or a Gemini key (SR-09).
"""

import os
from collections.abc import Mapping
from pathlib import Path

from recommendation.api.adapters import ServiceAdapters
from recommendation.api.app import create_app
from recommendation.infrastructure.chroma_index_store import ChromaEventIndexStore
from recommendation.infrastructure.fakes.catalog import FixedCatalogReader
from recommendation.infrastructure.fakes.chat import FakeChatModel
from recommendation.infrastructure.fakes.embedding import KeywordEmbeddingModel
from recommendation.infrastructure.fakes.order_history import FakeOrderHistory

# The mount point of the volume, created by the image for its non-root user (Dockerfile).
INDEX_PATH = Path("/var/lib/recommendation/index")


def build_adapters(
    *, environ: Mapping[str, str] = os.environ, index_path: Path = INDEX_PATH
) -> ServiceAdapters:
    """The adapters of the service, from its environment. Tests pass their own environment and folder."""
    embedding_model = KeywordEmbeddingModel()
    return ServiceAdapters(
        index_store=ChromaEventIndexStore(path=index_path, model_id=embedding_model.model_id),
        catalog_reader=FixedCatalogReader([]),
        embedding_model=embedding_model,
        chat_model=FakeChatModel(),
        order_history=FakeOrderHistory({}),
    )


app = create_app(build_adapters())
