"""The adapters the app runs with, one per port (D-17, SR-06), and the one dependency that gives them to
routes.

The composition root chooses them; `create_app` only stores them in the app's state.
"""

from dataclasses import dataclass

from fastapi import Request

from recommendation.application.ports import (
    CatalogReader,
    ChatModel,
    EmbeddingModel,
    EventIndexStore,
    OrderHistory,
    RecommendationCache,
)


@dataclass(frozen=True)
class ServiceAdapters:
    index_store: EventIndexStore
    catalog_reader: CatalogReader
    embedding_model: EmbeddingModel
    chat_model: ChatModel
    order_history: OrderHistory
    cache: RecommendationCache


def get_adapters(request: Request) -> ServiceAdapters:
    """The only place that reads the adapters from the app's state; routes depend on it."""
    adapters: ServiceAdapters = request.app.state.adapters
    return adapters
