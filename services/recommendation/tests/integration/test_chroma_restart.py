"""Restart tests of the Chroma EventIndexStore, in a temporary folder (design, Index Refresh: Restart; SR-03,
SR-05; spec event-indexing).

A restart is a new store on the same folder after the Chroma clients of the process are forgotten, as a new
process would find it. The store uses the newest collection marked ready for its own embedding model, deletes
unfinished ones, never reads the entries of another model, and lets searches of the current snapshot run while
a new version is written.
"""

import asyncio
import shutil
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from recommendation.application.ports import IndexEntry, SearchCriteria
from recommendation.application.refresh_index import RefreshIndex
from recommendation.domain.models import CatalogEvent, Vector
from recommendation.infrastructure.fakes.catalog import FixedCatalogReader
from recommendation.infrastructure.fakes.embedding import KeywordEmbeddingModel
from tests.builders import catalog_event, numbered_events
from tests.integration.chroma_folder import StoredVersion, leave_unfinished, restart, stored_versions

if TYPE_CHECKING:
    from recommendation.infrastructure.chroma_index_store import ChromaEventIndexStore

pytestmark = pytest.mark.anyio

MODEL_ID = "keyword@3"
OTHER_MODEL_ID = "gemini-embedding-2@768"
NOW = datetime(2027, 1, 1, tzinfo=UTC)


@pytest.fixture
def index_path(tmp_path: Path) -> Iterator[Path]:
    yield tmp_path / "index"
    restart()


def _store(path: Path, model_id: str = MODEL_ID) -> "ChromaEventIndexStore":
    from recommendation.infrastructure.chroma_index_store import ChromaEventIndexStore

    return ChromaEventIndexStore(path=path, model_id=model_id)


def _entry(event_id: str, vector: Vector = (1.0, 0.0, 0.0)) -> IndexEntry:
    return IndexEntry(event=catalog_event(event_id), vector=vector)


def _entry_ids(entries: Sequence[IndexEntry]) -> list[str]:
    return sorted(entry.event.event_id for entry in entries)


def _event_ids(events: Sequence[CatalogEvent]) -> list[str]:
    return [event.event_id for event in events]


async def test_new_store_uses_the_newest_ready_collection_of_its_model(index_path: Path) -> None:
    """Design, Index Refresh (Restart): after a restart the store uses the newest version marked ready for
    its embedding model, so the index survives the restart."""
    store = _store(index_path)
    await store.publish([_entry("evt-1")])
    newest = await store.publish([_entry("evt-1"), _entry("evt-2")])
    restart()

    reopened = await _store(index_path).current()

    assert reopened.version == newest.version
    assert _entry_ids(await reopened.entries()) == ["evt-1", "evt-2"]


async def test_new_store_deletes_unfinished_collections(index_path: Path) -> None:
    """Design, Index Refresh (Restart): a version left unfinished by a process stopped during a write is
    deleted, the last ready one stays current, and the next publication gets a higher version."""
    store = _store(index_path)
    ready = await store.publish([_entry("evt-1")])
    leave_unfinished(index_path, model_id=MODEL_ID, version=ready.version + 1)
    restart()
    reopened = _store(index_path)

    assert (await reopened.current()).version == ready.version
    assert stored_versions(index_path) == [StoredVersion(MODEL_ID, ready.version, ready=True)]
    assert (await reopened.publish([_entry("evt-2")])).version > ready.version


async def test_refresh_indexes_the_events_again_on_an_emptied_folder(index_path: Path) -> None:
    """Req The index is built at startup - Scenario: Index deleted: with the folder emptied, the store starts
    empty and a refresh indexes the listed events again."""
    catalog = FixedCatalogReader(numbered_events(3))
    model = KeywordEmbeddingModel()
    first = _store(index_path, model.model_id)
    await RefreshIndex(catalog=catalog, embedding_model=model, store=first).execute()
    restart()
    shutil.rmtree(index_path)
    store = _store(index_path, model.model_id)
    assert await (await store.current()).entries() == []

    snapshot = await RefreshIndex(catalog=catalog, embedding_model=model, store=store).execute()

    assert _entry_ids(await snapshot.entries()) == ["evt-1", "evt-2", "evt-3"]


async def test_store_of_another_model_never_reads_the_entries_of_the_first(index_path: Path) -> None:
    """Req Embeddings of different models are never mixed - Scenario: Model key added to a development
    environment: a store opened with another model_id sees none of the entries of the first model, and after a
    refresh searches only its own collection. The vectors differ in size, as those of the two models do."""
    await _store(index_path, MODEL_ID).publish([_entry("evt-1", (1.0, 0.0, 0.0))])
    restart()
    other = _store(index_path, OTHER_MODEL_ID)
    assert await (await other.current()).entries() == []

    snapshot = await other.publish([_entry("evt-2", (0.0, 1.0))])

    assert _event_ids(await snapshot.most_similar((0.0, 1.0), SearchCriteria(limit=5, now=NOW))) == ["evt-2"]
    assert _entry_ids(await snapshot.entries()) == ["evt-2"]


async def test_20_readers_search_the_current_snapshot_while_a_version_is_written(index_path: Path) -> None:
    """Req A refresh does not interrupt recommendations - Scenario: Requests during a refresh, at store level:
    20 concurrent searches of the current snapshot all succeed, with its events, while a new version of 200
    entries is written."""
    store = _store(index_path)
    snapshot = await store.publish([_entry(f"evt-{number:02d}") for number in range(1, 31)])
    criteria = SearchCriteria(limit=5, now=NOW)
    expected = await snapshot.most_similar((1.0, 0.0, 0.0), criteria)

    publishing = asyncio.create_task(store.publish([_entry(f"new-{number:03d}") for number in range(200)]))
    searches = await asyncio.gather(*(snapshot.most_similar((1.0, 0.0, 0.0), criteria) for _ in range(20)))
    publication = await publishing

    assert searches == [expected] * 20
    assert publication.version > snapshot.version
