# Design

## Context

See `proposal.md` for motivation and scope. Current state that shapes the approach:

- `RecommendationCache` has four synchronous methods and one adapter, in process memory. `RecommendEvents` calls it at
  most four times per request: read result, read embedding, write embedding, write result.
- The use case applies the time limits of every other port (SR-07). They add up to 8.5 of the 10 seconds allowed.
- Each embedding model numbers its index versions on its own, starting from 1, and a result's key holds the version but
  not the model. A restart hides this today, because it empties the cache.

SR-xx decisions belong to `e2-semantic-recommendations`. This change replaces SR-12 and extends SR-07 to the cache.

## Goals / Non-Goals

**Goals:**

- Change only what sits behind the cache port; `sales`, `catalog`, the gateway and the public API stay as they are.
- A cache failure costs a request at most one failed call.
- Test the same contract against both adapters.

**Non-Goals:**

- More replicas. The Chroma index still belongs to one process (NEG-002 of [ADR-0012][adr-0012]).
- Protection against two equal requests computing the same result at once; as today, it is harmless.

## What Is Cached and What Is Not (DT-04)

| Data | Cached? | Why |
| --- | --- | --- |
| Recommendation results | Redis, 30 minutes | The slowest response, and each one spends Gemini quota |
| Embeddings of preference texts | Redis, 24 hours | Each one spends Gemini quota, and the vector of a text never changes |
| Order history | No | Read on every request, so a purchase takes effect at once |
| Public event list and event detail | Not now | The list has a p95 of 15 ms, so a cache would add invalidation for little gain. To be revisited with the Stage III stress test |
| Seat availability | Never to sell | PostgreSQL is the only arbiter of a sale (D-30, [ADR-0008][adr-0008]); an old value would show taken seats as free |

Slide 39 of class 7 also puts recommendations in Redis and never caches availability to sell. This change differs from
it in three points. The slide caches the event detail in Redis and the public list in the gateway or a CDN; both wait
for the Stage III stress test. It keeps recommendations for hours; here they stay 30 minutes, because a result with
missing explanations is cached too (#69). It recomputes them on the `TicketVendido` event; here the orders are read on
every request and are part of the key, so a purchase changes the key without messaging (D-40).

**Invalidation:** there are no deletions. A new order, index version or embedding model changes the key, and the old
entry expires. A cached result with an event that has started is discarded, as today.

## Decisions

| # | Decision | Alternatives considered (reason rejected) |
| --- | --- | --- |
| CS-01 | Redis 8.12, used only as a cache ([ADR-0013][adr-0013]) | Keeping process memory and explaining it in an ADR (a restart still empties it); Redis in Stage III (DT-04 belongs to Stage II); a PostgreSQL table (`recommendation` has no database, and expiry would need a cleanup task); Memcached (meets this need, but the course and D-30 already point to Redis) |
| CS-02 | The four methods of the port become asynchronous and raise `CacheUnavailable` | A synchronous client (a hung cache would block the event loop, and `/health` with it) |
| CS-03 | The use case limits each call to 0.2 s, treats a failure as a miss and stops using the cache in that request | One limit for the whole request (a slow first call would leave no time to write); a circuit breaker between requests (more state to save 0.2 s) |
| CS-04 | The Redis client makes no retries | The defaults of redis-py (3.2 s per call with Redis stopped) |
| CS-05 | A result's key includes the embedding model id | Emptying the cache when the model changes (a manual step that is easy to forget) |
| CS-06 | JSON for results and little-endian float32 for vectors | `pickle` (reading a tampered value runs code); JSON for vectors (several times larger) |
| CS-07 | `recommendation` waits for `redis` with `service_started` | `service_healthy` (a broken cache would stop `recommendation` and the gateway from starting) |
| CS-08 | The in-memory adapter stays, for unit tests and when `REDIS_URL` is not set | Removing it (every unit test would need Redis) |

[adr-0008]: /docs/adr/adr-0008-concurrencia-e-idempotencia-postgresql.md
[adr-0012]: /docs/adr/adr-0012-recomendaciones-semanticas.md
[adr-0013]: /docs/adr/adr-0013-cache-de-recomendaciones-en-redis.md

ADR-0013 is written as a task of this change and records CS-01, CS-03 and CS-07.

## Port, Keys and Values

The domain model, the OpenAPI contract and the integration events do not change. In `application/ports.py`,
`ResultKey` gets `embedding_model_id`, `CacheUnavailable` joins the other exceptions and the port becomes:

```python
class RecommendationCache(Protocol):  # every method may raise CacheUnavailable
    async def get_result(self, key: ResultKey) -> RecommendationList | None: ...
    async def put_result(self, key: ResultKey, result: RecommendationList) -> None: ...
    async def get_embedding(self, model_id: str, text: PreferenceText) -> Vector | None: ...
    async def put_embedding(self, model_id: str, text: PreferenceText, vector: Vector) -> None: ...
```

| | Results | Embeddings |
| --- | --- | --- |
| **Key** | `recommendation:v1:result:<SHA-256>` | `recommendation:v1:embedding:<SHA-256>` |
| **Hashed fields** | `sub`, sorted bought event ids, normalized text, embedding model id, index version | Embedding model id, normalized text |
| **Value** | JSON: basis, public event data and explanations | float32, about 3 KB for 768 dimensions |
| **TTL** | 30 minutes | 24 hours |

- The hash is taken over a JSON array of the fields, so two different sets of fields never produce the same input.
- `v1` is the version of the format. A change to the key or to a value must raise it.
- A value that cannot be read counts as a miss and is overwritten by the next write.
- The limits of 1000 and 500 entries stay only in the in-memory adapter. Redis evicts the least recently used key when
  it reaches 32 MB.

## Degraded Mode

```mermaid
sequenceDiagram
    participant U as CLIENT
    participant R as recommendation
    participant S as sales
    participant C as redis
    participant M as Gemini
    U->>R: GET /recommendations?preference_text=...
    R->>S: GET /orders
    S-->>R: 200 own orders
    R->>C: read result (limit 0.2 s)
    alt hit
        C-->>R: value
        R-->>U: 200 cached result
    else miss
        C-->>R: nothing
        R->>M: embed and explain
        R->>C: write embedding and result (0.2 s each)
        R-->>U: 200
    else failure or timeout
        C--xR: no answer
        R->>M: embed and explain
        Note over R,C: no more cache calls in this request
        R-->>U: 200, same content as a miss
    end
```

- A failed write never changes the response. The next request tries the cache again, so it recovers without a restart.
- **Time budget:** a failed cache adds at most 0.2 s to the 8.5 s of external calls. The worst case is four slow calls
  that still succeed: 0.8 s, for a total of 9.3 s. That leaves 0.7 s for the gateway, the index and the response.
- `/health` does not check the cache, because the service works without it.

## Platform Changes

| Part | Change |
| --- | --- |
| Image | `redis:8.12-alpine@sha256:7c001f908c1ff6b7cb87fabf75dce17abea4de0f4a4a1e26d94a43a7c2a4ddb2` |
| Process | `redis-server` started directly, because the image's entrypoint loads modules that are not used. User `999:1000`, `cap_drop: ALL`, `no-new-privileges` |
| Data | No persistence (no snapshots, no append-only file) and no volume |
| Memory | `maxmemory 32mb` with `allkeys-lru`, and `mem_limit: 64m` |
| Password | `REDIS_PASSWORD`, required in `.env`, with a placeholder in `.env.example`. The container reads it from its environment |
| Healthcheck | Compares the answer of `redis-cli ping` with `PONG`, because `redis-cli` exits with 0 even when authentication fails |
| Network | `cache`, which joins only `redis` and `recommendation`. No published port |
| Host name | The alias `redis.internal`, used in `REDIS_URL`. With the container stopped, looking up `redis` took 4 s in Docker Desktop, and the 0.2 s limit does not stop a lookup: it keeps a thread of the process busy, so under load the calls to `sales` wait too. A name with a dot fails in less than 0.1 s |
| `recommendation` | `REDIS_URL` with the password, like the `DATABASE_URL` of the other services; also joins `cache`; `depends_on` with `service_started` |

If `redis` is unhealthy, `docker compose up --wait` still fails and names it, but every other container runs. That
makes CI catch a broken cache without stopping a member's system.

## Security Threat Analysis (STRIDE)

| Threat | Example | Mitigation |
| --- | --- | --- |
| Spoofing, Tampering | Another container writes false recommendations | Own network, password and no published port; only public event data is shown |
| Tampering | A crafted value runs code in the service | No `pickle`; every value is validated when read |
| Information disclosure | A late answer of one request reaches the next one, from another `CLIENT` | The client closes a connection whose call was cancelled; a test checks it |
| Information disclosure | Someone reads the content of the cache | Keys are hashes, and values hold no `sub`, token, order, amount or ticket code. **Residual risk:** an explanation can mention the preferences or the title of a bought event. It expires after 30 minutes and is never written to disk |
| Information disclosure | The password or the preference text reaches a log | The adapter's errors and `repr` contain neither, nor the URL |
| Denial of service | Many different texts fill the cache | 32 MB with eviction; 200 characters per text |

Repudiation and Elevation of privilege do not change: the request log stays the same, and Redis holds no permissions.

## Test Strategy

| Where | What |
| --- | --- |
| `tests/unit/` | The use case with the in-memory adapter and with caches that fail or never answer; the composition with and without `REDIS_URL` |
| `tests/contract/` | One suite for both adapters: miss, hit, key fields, text normalization |
| `tests/integration/` | Redis only: TTLs, stored content, unreadable values, a second adapter as after a restart, a server that never answers, a cancelled call |
| `tests/smoke/recommendation-checks.sh` | A repeated request raises `keyspace_hits` |

Tests that need Redis carry the `redis` marker. They use a random key prefix, delete only their own keys and never flush
the server. Without `REDIS_URL` they are skipped. With it, they wait up to 5 seconds for Redis to answer, because
`service_started` does not guarantee that it is ready, and then fail.

The public API does not change, so this change adds no Bruno requests and the contract test stays as it is.

## Risks / Trade-offs

- [**Known limitation:** after the index volume is deleted, versions start again from 1, so an old result can be served
  for up to 30 minutes] → The steps in `CONTRIBUTE.md` recreate `redis` together with the index.
- [A change to the prompt or to the chat model is not part of the key, and a restart no longer hides it] → Raise `v1` in
  that change, or recreate `redis` during development. It affects the work on #69.
- [A broken cache is not visible in `/health`] → `docker compose ps` shows it, and the smoke check fails.
- [The password travels without TLS] → Only inside a network with two containers.
- [float32 vectors lose precision] → Chroma already stores the index as float32.

## Migration Plan

1. Every member adds `REDIS_PASSWORD` to `.env` from `.env.example` and runs `docker compose up -d --build --wait`.
2. The first requests find an empty cache. No data is migrated.
3. Rollback: revert the pull request and run `docker compose up -d --build --remove-orphans`.
