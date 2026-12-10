"""Composition root: wires the adapters and exposes the ASGI app.

`bin/run` and the image's CMD start `recommendation.api.main:app`. Every port runs on its fake until groups 3
and 4 wire the real adapters, so the service starts without catalog, sales or a Gemini key (SR-09).
"""

from recommendation.api.adapters import ServiceAdapters
from recommendation.api.app import create_app
from recommendation.infrastructure.fakes.catalog import FixedCatalogReader
from recommendation.infrastructure.fakes.chat import FakeChatModel
from recommendation.infrastructure.fakes.embedding import KeywordEmbeddingModel
from recommendation.infrastructure.fakes.index_store import InMemoryEventIndexStore
from recommendation.infrastructure.fakes.order_history import FakeOrderHistory

app = create_app(
    ServiceAdapters(
        index_store=InMemoryEventIndexStore(),
        catalog_reader=FixedCatalogReader([]),
        embedding_model=KeywordEmbeddingModel(),
        chat_model=FakeChatModel(),
        order_history=FakeOrderHistory({}),
    )
)
