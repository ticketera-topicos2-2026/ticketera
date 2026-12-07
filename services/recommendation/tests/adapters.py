"""The adapters of the app under test: every port wired to its deterministic fake (SR-06).

A test changes one of them with `dataclasses.replace(fake_adapters(), index_store=...)`.
"""

from recommendation.api.adapters import ServiceAdapters
from recommendation.infrastructure.fakes.catalog import FixedCatalogReader
from recommendation.infrastructure.fakes.chat import FakeChatModel
from recommendation.infrastructure.fakes.embedding import KeywordEmbeddingModel
from recommendation.infrastructure.fakes.index_store import InMemoryEventIndexStore
from recommendation.infrastructure.fakes.order_history import FakeOrderHistory


def fake_adapters() -> ServiceAdapters:
    """An empty in-memory index, an empty catalog, no orders, and the fake models in their default mode."""
    return ServiceAdapters(
        index_store=InMemoryEventIndexStore(),
        catalog_reader=FixedCatalogReader([]),
        embedding_model=KeywordEmbeddingModel(),
        chat_model=FakeChatModel(),
        order_history=FakeOrderHistory({}),
    )
