"""Health tests of the recommendation app with the Chroma index store in a temporary folder, and of the
composition root that wires Chroma at the volume path (change e2-semantic-recommendations, task 3.14; spec
platform/service-health; SR-03, SR-15).

`database` reports the embedded index: `ok` when Chroma can open and read it, even empty, and `unavailable`
with 503 when it cannot. The index opens on first use, so an unreadable folder never stops the process:
/health keeps answering, and answers `ok` again once the folder can be opened.
"""

import dataclasses
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI

from recommendation.api.app import create_app
from recommendation.infrastructure.chroma_index_store import ChromaEventIndexStore
from tests.adapters import fake_adapters
from tests.integration.chroma_folder import restart
from tests.test_health_api import (
    HEALTHY_BODY,
    HEALTHY_LIMIT_SECONDS,
    UNAVAILABLE_BODY,
    UNAVAILABLE_LIMIT_SECONDS,
    request_health,
)

pytestmark = pytest.mark.anyio

VOLUME_PATH = Path("/var/lib/recommendation/index")


@pytest.fixture
def index_path(tmp_path: Path) -> Iterator[Path]:
    yield tmp_path / "index"
    restart()


def _app_with_chroma(index_path: Path) -> FastAPI:
    store = ChromaEventIndexStore(path=index_path, model_id="keyword@3")
    return create_app(dataclasses.replace(fake_adapters(), index_store=store))


async def test_healthy_recommendation_service_with_an_empty_chroma_index(index_path: Path) -> None:
    """Req The health endpoint reports a healthy service - Scenario: Healthy recommendation service with an
    empty index, with Chroma: the first request opens an empty folder and answers 200 within 1 second."""
    app = _app_with_chroma(index_path)

    get, get_seconds = await request_health(app, HEALTHY_LIMIT_SECONDS)
    head, head_seconds = await request_health(app, HEALTHY_LIMIT_SECONDS, method="HEAD")

    assert (get.status_code, get.json()) == (200, HEALTHY_BODY)
    assert head.status_code == 200
    assert max(get_seconds, head_seconds) < HEALTHY_LIMIT_SECONDS


async def test_embedded_index_unreadable_with_chroma(index_path: Path) -> None:
    """Req The health endpoint reports an unreachable database - Scenario: Embedded index unreadable, with
    Chroma (SR-15): a file where the folder should be gives 503 within 3 seconds, every time it is asked, and
    the process keeps running, so /health answers 200 once the folder can be opened."""
    index_path.write_text("not an index")
    app = _app_with_chroma(index_path)

    first, first_seconds = await request_health(app, UNAVAILABLE_LIMIT_SECONDS)
    second, second_seconds = await request_health(app, UNAVAILABLE_LIMIT_SECONDS, method="HEAD")
    index_path.unlink()
    recovered, _ = await request_health(app, HEALTHY_LIMIT_SECONDS)

    assert (first.status_code, first.json()) == (503, UNAVAILABLE_BODY)
    assert second.status_code == 503
    assert max(first_seconds, second_seconds) < UNAVAILABLE_LIMIT_SECONDS
    assert (recovered.status_code, recovered.json()) == (200, HEALTHY_BODY)


def test_composition_root_wires_chroma_at_the_volume_path() -> None:
    """SR-03: the service runs with the Chroma index store in the folder of the volume
    ticketera-recommendation-index, which the image creates for its non-root user."""
    from recommendation.api import main

    adapters = main.build_adapters(environ={})

    assert main.INDEX_PATH == VOLUME_PATH
    assert isinstance(adapters.index_store, ChromaEventIndexStore)


async def test_composition_root_opens_the_index_only_on_first_use(index_path: Path) -> None:
    """SR-15: building the adapters does not touch the folder; the first read of the index opens it."""
    from recommendation.api import main

    adapters = main.build_adapters(environ={}, index_path=index_path)
    assert not index_path.exists()

    assert await (await adapters.index_store.current()).entries() == []
    assert index_path.is_dir()
