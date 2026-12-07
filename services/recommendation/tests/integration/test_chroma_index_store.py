"""Chroma-only tests of the Chroma EventIndexStore, in a temporary folder, never the volume (SR-03, SR-05;
design, Index Refresh). The behavior both stores share is in tests/contract/test_event_index_store.py.

Each version is a new collection, marked ready only when every entry is written, so a request never reads half
a refresh; after a swap the store keeps the current and the previous version and deletes the older ones, since
a request in progress may still read the previous one.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from recommendation.application.ports import IndexEntry, IndexUnavailable
from tests.builders import catalog_event
from tests.integration.chroma_folder import StoredVersion, restart, stored_versions

if TYPE_CHECKING:
    from recommendation.infrastructure.chroma_index_store import ChromaEventIndexStore

pytestmark = pytest.mark.anyio

MODEL_ID = "keyword@3"


@pytest.fixture
def index_path(tmp_path: Path) -> Iterator[Path]:
    yield tmp_path / "index"
    restart()


def _store(path: Path) -> "ChromaEventIndexStore":
    from recommendation.infrastructure.chroma_index_store import ChromaEventIndexStore

    return ChromaEventIndexStore(path=path, model_id=MODEL_ID)


def _entry(event_id: str, vector: tuple[float, ...] = (1.0, 0.0, 0.0)) -> IndexEntry:
    return IndexEntry(event=catalog_event(event_id), vector=vector)


async def test_each_version_is_a_new_collection(index_path: Path) -> None:
    """SR-05: a publication writes a new collection and never changes the one before, which stays readable
    until the next swap."""
    store = _store(index_path)
    first = await store.publish([_entry("evt-1")])

    second = await store.publish([_entry("evt-2")])

    assert stored_versions(index_path) == [
        StoredVersion(MODEL_ID, first.version, ready=True),
        StoredVersion(MODEL_ID, second.version, ready=True),
    ]
    assert [entry.event.event_id for entry in await first.entries()] == ["evt-1"]


async def test_version_is_marked_ready_only_when_complete(index_path: Path) -> None:
    """SR-05: when a version cannot be written completely, publish raises IndexUnavailable, the previous
    version stays current, and no ready collection holds the incomplete one. Vectors of different sizes make
    Chroma refuse the write halfway."""
    store = _store(index_path)
    first = await store.publish([_entry("evt-1")])

    with pytest.raises(IndexUnavailable):
        await store.publish([_entry("evt-2"), _entry("evt-3", vector=(1.0, 0.0))])

    assert (await store.current()).version == first.version
    assert [stored for stored in stored_versions(index_path) if stored.ready] == [
        StoredVersion(MODEL_ID, first.version, ready=True)
    ]


async def test_failed_version_does_not_block_the_next_one(index_path: Path) -> None:
    """Design, Index Refresh: after a failed write, the next refresh publishes a new version."""
    store = _store(index_path)
    await store.publish([_entry("evt-1")])
    with pytest.raises(IndexUnavailable):
        await store.publish([_entry("evt-2"), _entry("evt-3", vector=(1.0, 0.0))])

    published = await store.publish([_entry("evt-2")])

    assert (await store.current()).version == published.version
    assert [entry.event.event_id for entry in await published.entries()] == ["evt-2"]


async def test_versions_older_than_the_previous_are_deleted_after_a_swap(index_path: Path) -> None:
    """Design, Index Refresh (Swap): requests in progress finish with the previous version, which is kept
    until the next swap; older versions are deleted."""
    store = _store(index_path)
    await store.publish([_entry("evt-1")])
    second = await store.publish([_entry("evt-2")])

    third = await store.publish([_entry("evt-3")])

    assert stored_versions(index_path) == [
        StoredVersion(MODEL_ID, second.version, ready=True),
        StoredVersion(MODEL_ID, third.version, ready=True),
    ]


async def test_store_does_not_touch_the_folder_until_first_use(index_path: Path) -> None:
    """SR-15: the index opens on first use, never when the store is created."""
    _store(index_path)

    assert not index_path.exists()


async def test_unavailable_store_recovers_when_the_folder_can_be_opened(index_path: Path) -> None:
    """SR-15: a store that could not open its folder tries again on the next use, so the service recovers
    without a restart."""
    index_path.write_text("not an index")
    store = _store(index_path)
    with pytest.raises(IndexUnavailable):
        await store.current()

    index_path.unlink()

    assert await (await store.current()).entries() == []
