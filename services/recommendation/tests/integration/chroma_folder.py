"""Helpers of the Chroma store tests: what the folder holds, read with a client of its own, and a restart.

The store keeps one collection per index version, with its embedding model, its version and whether it is
ready in the metadata of the collection (SR-03, SR-05). The tests read that metadata to see what is on disk.
"""

from dataclasses import dataclass
from pathlib import Path

import chromadb
from chromadb.api.shared_system_client import SharedSystemClient
from chromadb.config import Settings


@dataclass(frozen=True)
class StoredVersion:
    model_id: str
    version: int
    ready: bool


def stored_versions(path: Path) -> list[StoredVersion]:
    """The index versions in the folder, ordered by model and version."""
    client = chromadb.PersistentClient(path=str(path), settings=Settings(anonymized_telemetry=False))
    versions = [
        StoredVersion(
            model_id=str(metadata["model_id"]),
            version=int(str(metadata["version"])),
            ready=bool(metadata["ready"]),
        )
        for collection in client.list_collections()
        if (metadata := collection.metadata) is not None
    ]
    return sorted(versions, key=lambda stored: (stored.model_id, stored.version))


def restart() -> None:
    """Forgets the Chroma clients of this process, as a new process would, so the next store reads the folder
    again."""
    SharedSystemClient.clear_system_cache()
