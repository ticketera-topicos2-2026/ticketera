"""Tests of what only the Redis cache has: expiry, stored content, failures and connections
(e2-cache-strategy, task 1.4; CS-04, CS-06). What every cache must do is in
tests/contract/test_recommendation_cache.py.

The tests marked with `redis` need the server of REDIS_URL. The others simulate a server that fails. Those
failures use PASSWORD, which is not a real one, so a failing test can print it.
"""

import asyncio
import re
import socket
import time
import traceback
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager, suppress
from dataclasses import dataclass, replace
from datetime import timedelta
from typing import TYPE_CHECKING, Any, Self

import httpx
import pytest

from recommendation.application.ports import CacheUnavailable, Caller, IndexEntry, ResultKey
from recommendation.application.recommend_events import RecommendEvents
from recommendation.domain.models import Basis, EventId, PreferenceText, Recommendation, RecommendationList
from recommendation.infrastructure.fakes.behavior import FakeBehavior
from recommendation.infrastructure.fakes.chat import ChatMode, FakeChatModel
from recommendation.infrastructure.fakes.embedding import KeywordEmbeddingModel
from recommendation.infrastructure.fakes.index_store import InMemoryEventIndexStore
from recommendation.infrastructure.sales_order_history import SalesOrderHistory
from tests.builders import STARTS_AT, catalog_event
from tests.redis_support import RedisServer, RedisSpace, redis_space

if TYPE_CHECKING:
    from recommendation.infrastructure.redis_cache import RedisRecommendationCache

pytestmark = pytest.mark.anyio

MODEL_ID = "keyword-embedding-v1"
TEXT = PreferenceText("rock nacional")
VECTOR = (0.6, 0.8, -0.1)
RESULT = RecommendationList(
    basis=Basis.HISTORY,
    items=(Recommendation(event=catalog_event("evt-1"), explanation="Te puede interesar."),),
)
KEY = ResultKey(
    sub="usr-1",
    bought_event_ids=frozenset({EventId("evt-8"), EventId("evt-9")}),
    preference_text=TEXT,
    embedding_model_id=MODEL_ID,
    index_version=3,
)

PASSWORD = "s3cr3t-cache-password"
# A failure without retries takes milliseconds; this leaves room for a loaded machine.
QUICK = 1.0
LOCALHOST = "127.0.0.1"
UNKNOWN_HOST = "stopped-redis.invalid"


@pytest.fixture
async def space() -> AsyncIterator[RedisSpace]:
    async with redis_space() as opened:
        yield opened


# Stored keys and values


@pytest.mark.redis
async def test_result_expires_after_30_minutes(space: RedisSpace) -> None:
    """Req Repeated requests reuse the cached result - Scenario: Expired result: Redis drops a result 30
    minutes after it was written."""
    await space.open_cache().put_result(KEY, RESULT)

    remaining = await space.client.ttl(await space.only_key())

    assert 30 * 60 - 10 <= remaining <= 30 * 60


@pytest.mark.redis
async def test_embedding_expires_after_24_hours(space: RedisSpace) -> None:
    """Design, Port, Keys and Values: Redis drops an embedding 24 hours after it was written."""
    await space.open_cache().put_embedding(MODEL_ID, TEXT, VECTOR)

    remaining = await space.client.ttl(await space.only_key())

    assert 24 * 60 * 60 - 10 <= remaining <= 24 * 60 * 60


@pytest.mark.redis
async def test_keys_are_hashes_under_the_prefix(space: RedisSpace) -> None:
    """Design, Port, Keys and Values: a key is the prefix, the kind of entry and a SHA-256, so it shows
    neither who asked nor what for."""
    cache = space.open_cache()
    await cache.put_result(KEY, RESULT)
    await cache.put_embedding(MODEL_ID, TEXT, VECTOR)

    embedding_key, result_key = await space.keys()

    assert re.fullmatch(rf"{space.prefix}:embedding:[0-9a-f]{{64}}", embedding_key)
    assert re.fullmatch(rf"{space.prefix}:result:[0-9a-f]{{64}}", result_key)


async def test_default_prefix_holds_the_version_of_the_format() -> None:
    """Design, Port, Keys and Values: the prefix names the service and the version of the format, which any
    change to a key or a value must raise."""
    from recommendation.infrastructure.redis_cache import KEY_PREFIX

    assert KEY_PREFIX == "recommendation:v1"


@pytest.mark.redis
async def test_key_does_not_depend_on_the_order_of_a_set(space: RedisSpace) -> None:
    """Req Cached results survive a restart of the service, at key level: Python orders a set of ids in
    another way in each process, so the key sorts them. With 500 ids, the two sets iterate in different
    orders."""
    event_ids = [EventId(f"evt-{number}") for number in range(500)]
    cache = space.open_cache()
    await cache.put_result(replace(KEY, bought_event_ids=frozenset(event_ids)), RESULT)

    same_orders = replace(KEY, bought_event_ids=frozenset(reversed(event_ids)))

    assert await cache.get_result(same_orders) == RESULT


@pytest.mark.redis
async def test_vector_is_stored_as_float32(space: RedisSpace) -> None:
    """CS-06: a vector takes 4 bytes per dimension, about 3 KB for 768 dimensions."""
    await space.open_cache().put_embedding(MODEL_ID, TEXT, (0.5,) * 768)

    assert await space.client.strlen(await space.only_key()) == 768 * 4


@pytest.mark.redis
@pytest.mark.parametrize(
    "corrupt",
    [
        pytest.param(lambda value: b"", id="empty"),
        pytest.param(lambda value: value[: len(value) // 2], id="truncated"),
        pytest.param(lambda value: b"\xff\xfe\x00", id="not_text"),
        pytest.param(lambda value: b"\x80\x04N.", id="pickle"),
        pytest.param(lambda value: b"null", id="null"),
        pytest.param(lambda value: b"{}", id="other_fields"),
        pytest.param(lambda value: value.replace(b"HISTORY", b"UNKNOWN"), id="unknown_basis"),
    ],
)
async def test_unreadable_result_is_a_miss(space: RedisSpace, corrupt: Callable[[bytes], bytes]) -> None:
    """Design, Port, Keys and Values and STRIDE (Tampering): every value is validated when it is read. One
    that cannot be read counts as a miss, and the next write replaces it."""
    cache = space.open_cache()
    await cache.put_result(KEY, RESULT)
    key = await space.only_key()
    await space.client.set(key, corrupt(await space.value(key)))

    assert await cache.get_result(KEY) is None

    await cache.put_result(KEY, RESULT)
    assert await cache.get_result(KEY) == RESULT


@pytest.mark.redis
@pytest.mark.parametrize(
    "value",
    [
        pytest.param(b"", id="empty"),
        pytest.param(b"\x00\x00\x80", id="not_whole_floats"),
        pytest.param(b"\x00\x00\xc0\x7f", id="not_a_number"),
        pytest.param(b"\x00\x00\x80\x7f", id="infinity"),
    ],
)
async def test_unreadable_embedding_is_a_miss(space: RedisSpace, value: bytes) -> None:
    """Design, Port, Keys and Values and STRIDE (Tampering): a vector that cannot be searched with counts as a
    miss, and the next write replaces it."""
    cache = space.open_cache()
    await cache.put_embedding(MODEL_ID, TEXT, VECTOR)
    await space.client.set(await space.only_key(), value)

    assert await cache.get_embedding(MODEL_ID, TEXT) is None

    await cache.put_embedding(MODEL_ID, TEXT, VECTOR)
    assert await cache.get_embedding(MODEL_ID, TEXT) == pytest.approx(VECTOR)


# The use case with Redis

TOKEN = "eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJ1c3ItMSJ9.c2lnbmF0dXJl"
CALLER = Caller(sub="usr-7f3a", authorization=f"Bearer {TOKEN}", correlation_id="corr-1")
PREFERENCE = "algo tranquilo para ir con mi abuela"
ORDER = {
    "order_id": "ord-5b1c9e",
    "event_id": "evt-bought",
    "status": "CONFIRMED",
    "total_amount_centavos": 7654321,
    "currency": "ARS",
    "tickets": [{"ticket_id": "tkt-90ab12", "code": "QR-CODE-44F0"}],
}


def _sales() -> SalesOrderHistory:
    """The real adapter of sales, with a simulated answer that holds the order."""
    body = {"items": [ORDER], "limit": 100, "offset": 0, "total": 1}
    return SalesOrderHistory(transport=httpx.MockTransport(lambda _: httpx.Response(200, json=body)))


async def _published_index() -> InMemoryEventIndexStore:
    events = [catalog_event("evt-bought", title="Rock en vivo"), catalog_event("evt-2", title="Festival")]
    vectors = await KeywordEmbeddingModel().embed_events(events)
    store = InMemoryEventIndexStore()
    await store.publish([IndexEntry(event=e, vector=v) for e, v in zip(events, vectors, strict=True)])
    return store


def _use_case(
    index: InMemoryEventIndexStore,
    embedding_model: KeywordEmbeddingModel,
    chat_model: FakeChatModel,
    cache: "RedisRecommendationCache",
) -> RecommendEvents:
    # A wide limit for the cache: these tests are about its content, not about its time.
    return RecommendEvents(
        index,
        _sales(),
        embedding_model,
        chat_model,
        cache,
        clock=lambda: STARTS_AT - timedelta(days=2),
        cache_timeout=5.0,
    )


@pytest.mark.redis
async def test_service_restarted_between_two_equal_requests(space: RedisSpace) -> None:
    """Req Cached results survive a restart of the service - Scenario: Service restarted between two equal
    requests. A restart opens a new cache and new models; the index keeps its version in its volume."""
    index = await _published_index()
    before = _use_case(index, KeywordEmbeddingModel(), FakeChatModel(), space.open_cache())
    first = await before.execute(CALLER, PREFERENCE)

    embedding_model = KeywordEmbeddingModel(mode=FakeBehavior.FAIL)
    chat_model = FakeChatModel(mode=ChatMode.FAIL)
    after = _use_case(index, embedding_model, chat_model, space.open_cache())
    second = await after.execute(CALLER, PREFERENCE)

    assert second == first
    assert second.items[0].explanation is not None
    assert embedding_model.requests == []
    assert chat_model.requests == []


@pytest.mark.redis
async def test_content_of_the_cache_after_a_request(space: RedisSpace) -> None:
    """Req The cache stores no credentials or plain preference text - Scenario: Content of the cache after a
    request. Nothing identifies the CLIENT either (design, STRIDE: Information disclosure)."""
    use_case = _use_case(
        await _published_index(), KeywordEmbeddingModel(), FakeChatModel(), space.open_cache()
    )
    await use_case.execute(CALLER, PREFERENCE)

    keys = await space.keys()
    values = [await space.value(key) for key in keys]

    assert len(keys) == 2, "the result and the embedding of the text"
    content = b"\n".join([*(key.encode() for key in keys), *values]).lower()
    private = [TOKEN, CALLER.sub, PREFERENCE, "ord-5b1c9e", "7654321", "tkt-90ab12", "QR-CODE-44F0"]
    assert [text for text in private if text.lower().encode() in content] == []


# Failures


@dataclass(frozen=True)
class Target:
    """The address of a server that fails."""

    host: str
    port: int

    @property
    def url(self) -> str:
        return f"redis://:{PASSWORD}@{self.host}:{self.port}/0"


FailureOpener = Callable[[pytest.MonkeyPatch], AbstractAsyncContextManager[Target]]


@asynccontextmanager
async def _refused(_: pytest.MonkeyPatch) -> AsyncIterator[Target]:
    """Redis is down, and its address still exists: nothing listens on the port."""
    with socket.socket() as closed_again:
        closed_again.bind((LOCALHOST, 0))
        port = closed_again.getsockname()[1]
    yield Target(LOCALHOST, port)


@asynccontextmanager
async def _dropped(_: pytest.MonkeyPatch) -> AsyncIterator[Target]:
    """Redis is going down: it accepts the connection and closes it."""

    async def close(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        writer.close()

    async with _local_server(close) as target:
        yield target


@asynccontextmanager
async def _unknown_host(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Target]:
    """The container is stopped: Docker removes its name, so it does not resolve. The lookup is simulated,
    because a real one can take seconds, depending on the DNS server of the machine."""
    real_lookup = socket.getaddrinfo

    def lookup(host: Any, *args: Any, **kwargs: Any) -> Any:
        if host == UNKNOWN_HOST:
            raise socket.gaierror(socket.EAI_NONAME, "Name or service not known")
        return real_lookup(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    yield Target(UNKNOWN_HOST, 6379)


@asynccontextmanager
async def _wrong_password(_: pytest.MonkeyPatch) -> AsyncIterator[Target]:
    """The real server, which does not accept PASSWORD, as when .env changed and only one container was
    recreated."""
    server = RedisServer.from_environment()
    assert server is not None
    yield Target(server.host, server.port)


@asynccontextmanager
async def _local_server(
    handle: Callable[[asyncio.StreamReader, asyncio.StreamWriter], Awaitable[None]],
) -> AsyncIterator[Target]:
    server = await asyncio.start_server(handle, LOCALHOST, 0)
    try:
        yield Target(LOCALHOST, server.sockets[0].getsockname()[1])
    finally:
        server.close()
        server.close_clients()


every_failure = pytest.mark.parametrize(
    "open_failure",
    [
        pytest.param(_refused, id="refused"),
        pytest.param(_dropped, id="dropped"),
        pytest.param(_unknown_host, id="unknown_host"),
        pytest.param(_wrong_password, id="wrong_password", marks=pytest.mark.redis),
    ],
)

CacheCall = Callable[["RedisRecommendationCache"], Awaitable[object]]
every_call = pytest.mark.parametrize(
    "call",
    [
        pytest.param(lambda cache: cache.get_result(KEY), id="get_result"),
        pytest.param(lambda cache: cache.put_result(KEY, RESULT), id="put_result"),
        pytest.param(lambda cache: cache.get_embedding(MODEL_ID, TEXT), id="get_embedding"),
        pytest.param(lambda cache: cache.put_embedding(MODEL_ID, TEXT, VECTOR), id="put_embedding"),
    ],
)


def _count_connections(monkeypatch: pytest.MonkeyPatch, target: Target) -> list[float]:
    """The list it returns gets one entry per attempt to connect to the target, whether it succeeds or not."""
    attempts: list[float] = []
    real_connect = asyncio.BaseEventLoop.create_connection

    async def connect(loop: Any, factory: Any, host: Any = None, port: Any = None, **kwargs: Any) -> Any:
        if (host, port) == (target.host, target.port):
            attempts.append(time.monotonic())
        return await real_connect(loop, factory, host, port, **kwargs)

    monkeypatch.setattr(asyncio.BaseEventLoop, "create_connection", connect)
    return attempts


@asynccontextmanager
async def _cache_of(target: Target) -> AsyncIterator["RedisRecommendationCache"]:
    from recommendation.infrastructure.redis_cache import RedisRecommendationCache

    cache = RedisRecommendationCache(target.url)
    try:
        yield cache
    finally:
        await cache.aclose()


@every_failure
@every_call
async def test_failure_raises_cache_unavailable_without_retries(
    monkeypatch: pytest.MonkeyPatch, open_failure: FailureOpener, call: CacheCall
) -> None:
    """Req Recommendations work without the cache - Scenario: Cache stopped, at adapter level: any call
    reports the failure as CacheUnavailable, after a single attempt to connect (CS-02, CS-04)."""
    async with open_failure(monkeypatch) as target, _cache_of(target) as cache:
        attempts = _count_connections(monkeypatch, target)
        started = time.monotonic()
        with pytest.raises(CacheUnavailable):
            await call(cache)

        assert len(attempts) == 1
        assert time.monotonic() - started < QUICK


@every_failure
async def test_failure_shows_neither_the_password_nor_the_url(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, open_failure: FailureOpener
) -> None:
    """Design, STRIDE (Information disclosure): neither the error, with its causes, nor the repr of the cache,
    nor a log line of any level holds the password or the URL."""
    caplog.set_level("DEBUG")
    async with open_failure(monkeypatch) as target, _cache_of(target) as cache:
        with pytest.raises(CacheUnavailable) as raised:
            await cache.get_result(KEY)

        error = raised.value
        shown = [str(error), repr(error), *traceback.format_exception(error), str(cache), repr(cache)]
        text = "\n".join([*shown, caplog.text])
        assert PASSWORD not in text
        assert target.url not in text


@pytest.mark.parametrize("separator", ["/", "#", "?"])
def test_invalid_url_is_rejected_without_showing_the_password(separator: str) -> None:
    """Design, STRIDE (Information disclosure): a password with a character that a URL does not allow breaks
    REDIS_URL. The service names the variable and shows no part of the password, although the error of the
    client does."""
    from recommendation.infrastructure.redis_cache import RedisRecommendationCache

    with pytest.raises(ValueError, match="REDIS_URL") as raised:
        RedisRecommendationCache(f"redis://:s3cr3t{separator}password@redis:6379/0")

    text = "".join(traceback.format_exception(raised.value, limit=0))
    assert "s3cr3t" not in text


@every_call
async def test_server_that_never_answers_reaches_the_limit(
    monkeypatch: pytest.MonkeyPatch, call: CacheCall
) -> None:
    """Req Recommendations work without the cache - Scenario: Cache hung, at adapter level: the limit of the
    use case ends the call at once, and nothing tries to connect again (CS-03, CS-04)."""

    async def never_answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        while await reader.read(1024):
            pass

    async with _local_server(never_answer) as target, _cache_of(target) as cache:
        attempts = _count_connections(monkeypatch, target)
        started = time.monotonic()
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(0.2):
                await call(cache)

        assert len(attempts) == 1
        assert time.monotonic() - started < QUICK


class HoldingProxy:
    """A proxy in front of Redis. After `hold`, the answers of the connections open at that moment wait until
    `release`; a connection opened later works as usual."""

    def __init__(self, server: RedisServer) -> None:
        self._redis = server
        self._gates: list[asyncio.Event] = []
        self._listener: asyncio.Server | None = None

    async def __aenter__(self) -> Self:
        self._listener = await asyncio.start_server(self._serve, LOCALHOST, 0)
        return self

    async def __aexit__(self, *_: object) -> None:
        assert self._listener is not None
        self._listener.close()
        self._listener.close_clients()

    @property
    def server(self) -> RedisServer:
        assert self._listener is not None
        return replace(self._redis, host=LOCALHOST, port=self._listener.sockets[0].getsockname()[1])

    def hold(self) -> None:
        for gate in self._gates:
            gate.clear()

    def release(self) -> None:
        for gate in self._gates:
            gate.set()

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        always_open, gate = asyncio.Event(), asyncio.Event()
        always_open.set()
        gate.set()
        self._gates.append(gate)
        redis_reader, redis_writer = await asyncio.open_connection(self._redis.host, self._redis.port)
        pumps = {
            asyncio.create_task(self._pump(reader, redis_writer, always_open)),
            asyncio.create_task(self._pump(redis_reader, writer, gate)),
        }
        try:
            await asyncio.wait(pumps, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for pump in pumps:
                pump.cancel()
            writer.close()
            redis_writer.close()

    @staticmethod
    async def _pump(source: asyncio.StreamReader, target: asyncio.StreamWriter, gate: asyncio.Event) -> None:
        with suppress(ConnectionError):
            while data := await source.read(65536):
                await gate.wait()
                target.write(data)
                await target.drain()


@pytest.mark.redis
async def test_call_after_a_cancelled_one_gets_its_own_answer(space: RedisSpace) -> None:
    """Design, STRIDE (Information disclosure) and Req Repeated requests reuse the cached result - Scenario:
    Two CLIENTs at the same time: the late answer of a cancelled call never reaches the next one, from another
    CLIENT. That answer arrives only after the next call was sent, the worst moment."""
    other_key = replace(KEY, sub="usr-2")
    other_result = replace(RESULT, basis=Basis.PREFERENCES)
    direct = space.open_cache()
    await direct.put_result(KEY, RESULT)
    await direct.put_result(other_key, other_result)

    async with HoldingProxy(space.server) as proxy:
        cache = space.open_cache(proxy.server)
        assert await cache.get_result(KEY) == RESULT
        proxy.hold()
        with pytest.raises(TimeoutError):
            async with asyncio.timeout(0.1):
                await cache.get_result(KEY)

        next_call = asyncio.create_task(cache.get_result(other_key))
        await asyncio.wait({next_call}, timeout=0.5)
        proxy.release()

        assert await next_call == other_result
