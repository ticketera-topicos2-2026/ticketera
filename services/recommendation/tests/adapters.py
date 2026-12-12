"""The adapters of the app under test: every port wired to its deterministic fake (SR-06), and two index
stores that fail in ways the in-memory fake does not.

A test changes one of them with `dataclasses.replace(fake_adapters(), index_store=...)`.
"""

from collections.abc import Sequence

from recommendation.api.adapters import ServiceAdapters
from recommendation.application.ports import IndexEntry, IndexSnapshot
from recommendation.infrastructure.cache import InMemoryRecommendationCache
from recommendation.infrastructure.fakes.behavior import wait_forever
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
        cache=InMemoryRecommendationCache(),
    )


# Internal details that must never leave the service: not in a response, not in a log line.
SECRET = "token=s3cr3t-7a1f"


class NeverAnsweringIndexStore:
    """An index whose reads never return, as a stuck embedded database would."""

    async def current(self) -> IndexSnapshot:
        await wait_forever()

    async def publish(self, entries: Sequence[IndexEntry]) -> IndexSnapshot:
        await wait_forever()


class LeakingIndexStore:
    """An index that raises an unexpected error with internal details in its message."""

    async def current(self) -> IndexSnapshot:
        raise RuntimeError(f"chroma at /var/lib/recommendation/index failed: {SECRET}")

    async def publish(self, entries: Sequence[IndexEntry]) -> IndexSnapshot:
        raise RuntimeError(f"chroma at /var/lib/recommendation/index failed: {SECRET}")
