"""Static check that every fake satisfies its port (design, Ports and Parallel Work; SR-06).

mypy (strict) is what checks this module: each assignment to a variable typed with a port fails type checking
when a fake stops matching that port. At run time the test only builds the fakes.
"""

from recommendation.application.ports import (
    CatalogReader,
    ChatModel,
    EmbeddingModel,
    EventIndexStore,
    IndexSnapshot,
    OrderHistory,
)
from recommendation.infrastructure.fakes.catalog import FixedCatalogReader
from recommendation.infrastructure.fakes.chat import FakeChatModel
from recommendation.infrastructure.fakes.embedding import KeywordEmbeddingModel
from recommendation.infrastructure.fakes.index_store import InMemoryEventIndexStore, InMemoryIndexSnapshot
from recommendation.infrastructure.fakes.order_history import FakeOrderHistory


def test_each_fake_satisfies_its_port() -> None:
    """Design SR-06: B and C build on the fakes of the skeleton, so each fake must keep the shape of its port;
    mypy reports the assignment of any fake that does not."""
    catalog: CatalogReader = FixedCatalogReader([])
    embedding: EmbeddingModel = KeywordEmbeddingModel()
    chat: ChatModel = FakeChatModel()
    order_history: OrderHistory = FakeOrderHistory({})
    index_store: EventIndexStore = InMemoryEventIndexStore()
    snapshot: IndexSnapshot = InMemoryIndexSnapshot(version=0, entries=())

    assert all(fake is not None for fake in (catalog, embedding, chat, order_history, index_store, snapshot))
