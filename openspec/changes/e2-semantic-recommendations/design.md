# Design

## Context

See `proposal.md` for motivation and scope, and the six specs under `specs/` for the required behavior. This document
explains how `recommendation`, `sales` and the platform implement them.

Current state that shapes the approach:

- The gateway validates every token, and services decode it without checking its signature (ADR-0010). `sales` therefore
  trusts any token that reaches it over the internal network.
- The gateway generates a new correlation id for every request it receives (RL-01). No service calls another one yet.
- `GET /events` of `catalog` lists only published events that have not started, in pages of up to 100.
- `sales` has no endpoint that lists orders. Its `orders` table has `created_at` and an index by `customer_id`.
- `backend` is a normal Docker network, so its containers can reach the Internet.
- Chroma is thread-safe, but several processes must not write to the same path.

## Goals / Non-Goals

**Goals:**

- Let B (indexing) and C (recommending) work in parallel from the first day, against the same ports and fakes.
- Test every spec scenario without Gemini, a key or Internet access.
- Answer within 10 seconds whatever fails, and never let a failure of `recommendation` affect a purchase.

**Non-Goals:**

- Running more than one replica of `recommendation`: the index and the cache belong to a single process.
- Rate limits per user, and checking token signatures inside the services.

## Decisions

SR-xx numbers are local to this change. DS-xx, IA-xx, EC-xx and RL-xx belong to `project-bootstrap`,
`e1-identity-access`, `e1-event-catalog` and `e1-request-log`.

| # | Decision | Trace | Alternatives considered (reason rejected) |
| --- | --- | --- | --- |
| SR-01 | `recommendation` calls `http://sales:8000` and `http://catalog:8000` directly over the `backend` network, and forwards the correlation id it received | RL-01, [ADR-0011][adr-0011] | Through the gateway (it replaces the correlation id, so the trace breaks, and it validates the token twice) |
| SR-02 | The user's bearer token goes to `sales` unchanged, and to no other destination | [ADR-0010][adr-0010] | A service account (`sales` would need a user parameter, against its spec); an `X-User-Id` header (forbidden by the token-claims contract) |
| SR-03 | Embedded Chroma in a named volume, with one server process and no PostgreSQL database | D-06, [ADR-0012][adr-0012] | pgvector (another database image and extension for data that can be rebuilt); a Chroma server (one more container) |
| SR-04 | The index polls the public catalog API every 60 seconds | [ADR-0012][adr-0012] | The `EventPublished` event of EC-13 (needs RabbitMQ, a non-goal) |
| SR-05 | Every index version is a new collection, and each request reads a single version | — | Updating in place (a request could read half a refresh) |
| SR-06 | Ports split by owner, with fakes for all of them in the first pull request | D-17, [ADR-0005][adr-0005] | One repository port (B and C would edit the same code) |
| SR-07 | Asynchronous ports; the use case applies the time limits | — | Synchronous calls (slow models would use up the thread pool that also answers `/health`); HTTP client timeouts (they limit each phase, not the whole call) |
| SR-08 | Gemini over its REST API with `httpx`: `gemini-3.5-flash-lite` for chat and `gemini-embedding-2` with 768 dimensions | D-42, [ADR-0012][adr-0012] | The Google SDK (more dependencies for two requests); LangChain, which the course notebooks use (more dependencies and an abstraction layer for two HTTP calls); `gemini-embedding-001` (older and needs manual normalization) |
| SR-09 | Without `GEMINI_API_KEY`, the service runs with deterministic fakes | D-42 | Recorded responses (they break with every new text) |
| SR-10 | History is the average vector of the last 10 bought events; with a preference text, the results of two searches alternate | — | One blended vector (its results can match neither the history nor the text) |
| SR-11 | The chat model receives the retrieved events, the preference text and the titles of up to 3 bought events, with nothing that identifies the user | Spec: Models receive no personal data | No bought titles (it could not explain a recommendation based on history) |
| SR-12 | Two caches in process memory | DT-04 | Redis (a non-goal); caching the order history (a bought event could be recommended) |
| SR-13 | `GET /recommendations` with the text in the query string, which no log records | RL-08 | `POST` (it reads data, and a retried `POST` needs an idempotency key) |
| SR-14 | `GET /orders` in `sales` returns summaries without tickets, only to a `CLIENT` | D-41 | The full order (it would expose ticket codes to a service that needs only event ids) |
| SR-15 | The index opens on first use, so a damaged one answers `503` in `/health` instead of stopping the process | DS-12 | Opening it at startup (the container would restart forever) |
| SR-16 | Seed data is a Bruno collection, `tests/api/seed/`, run with `tests/api/run.sh seed` | D-24, [ADR-0009][adr-0009] | SQL inserts (they break D-06 and skip the domain rules) |

[adr-0003]: /docs/adr/adr-0003-api-gateway-nginx.md
[adr-0004]: /docs/adr/adr-0004-contenedor-y-base-logica-por-servicio.md
[adr-0005]: /docs/adr/adr-0005-arquitectura-hexagonal.md
[adr-0009]: /docs/adr/adr-0009-pruebas-api-y-contrato-bruno.md
[adr-0010]: /docs/adr/adr-0010-validacion-de-tokens-en-el-gateway.md
[adr-0011]: /docs/adr/adr-0011-bitacora-http-y-observabilidad.md
[adr-0012]: /docs/adr/adr-0012-recomendaciones-semanticas.md

ADR-0012 is written as a task of this change. It records SR-03, SR-04 and SR-08, and is an exception to
[ADR-0004][adr-0004] (one logical database per service).

## Domain Model

`recommendation` reads data of other contexts and owns only its index.

- **`EventIndex`** (aggregate root): a version, the embedding model and its entries. An entry is a `CatalogEvent`, its
  vector and whether the catalog still lists it. Invariants:
  - every vector comes from the same model;
  - the version changes only when an entry is added, changed or no longer listed;
  - an entry that is no longer listed is never recommended, but counts as history.
- **`RecommendationList`** (value object): a `basis` and up to 5 recommendations. Invariants:
  - it contains only retrieved events, once each and in retrieval order;
  - no event has started or was bought by the user;
  - an explanation of an event outside the list is discarded.
- **Value objects:** `CatalogEvent`, `PreferenceText` (1 to 200 characters), `Recommendation` (an event and an optional
  explanation) and `Basis`.
- **Domain events:** none. This change neither publishes nor consumes integration events (SR-04).

## Ports and Parallel Work

`application/ports.py` is the contract between B and C. The skeleton pull request (A) contains it, with a fake of every
port.

```python
class CatalogReader(Protocol):
    async def list_events(self) -> list[CatalogEvent]: ...  # complete, or CatalogUnavailable

class EmbeddingModel(Protocol):
    @property
    def model_id(self) -> str: ...
    async def embed_events(self, events: Sequence[CatalogEvent]) -> list[Vector]: ...  # or ModelUnavailable
    async def embed_text(self, text: PreferenceText) -> Vector: ...  # or ModelUnavailable

class IndexSnapshot(Protocol):  # one version, never changes
    @property
    def version(self) -> int: ...
    async def entries(self) -> list[IndexEntry]: ...
    async def find(self, event_ids: Sequence[EventId]) -> list[IndexEntry]: ...
    async def most_similar(self, vector: Vector, criteria: SearchCriteria) -> list[CatalogEvent]: ...
    async def next_upcoming(self, criteria: SearchCriteria) -> list[CatalogEvent]: ...

class EventIndexStore(Protocol):
    async def current(self) -> IndexSnapshot: ...  # or IndexUnavailable
    async def publish(self, entries: Sequence[IndexEntry]) -> IndexSnapshot: ...

class OrderHistory(Protocol):
    # newest first, or OrderHistoryUnavailable
    async def bought_event_ids(self, caller: Caller) -> list[EventId]: ...

class ChatModel(Protocol):
    async def explain(self, request: ExplanationRequest) -> dict[EventId, str]: ...  # or ModelUnavailable

class RecommendationCache(Protocol):
    def get_result(self, key: ResultKey) -> RecommendationList | None: ...
    def put_result(self, key: ResultKey, result: RecommendationList) -> None: ...
    def get_embedding(self, model_id: str, text: PreferenceText) -> Vector | None: ...
    def put_embedding(self, model_id: str, text: PreferenceText, vector: Vector) -> None: ...
```

`SearchCriteria` holds the limit, the current time and the excluded event ids. `Caller` holds the `sub`, the
`Authorization` header and the correlation id, and its `repr` hides the header.

| Port | Real adapter | Fake | Owner | Used by |
| --- | --- | --- | --- | --- |
| `CatalogReader` | `catalog` over HTTP | Fixed list, can fail on any page | B | B |
| `EmbeddingModel` | Gemini | `KeywordEmbeddingModel` | B | B, C |
| `EventIndexStore`, `IndexSnapshot` | Chroma | In memory | B | B writes, C reads |
| `OrderHistory` | `sales` over HTTP | Orders per `sub`, can fail | C | C |
| `ChatModel` | Gemini | `FakeChatModel` | C | C |
| `RecommendationCache` | Process memory | The same adapter with a test clock | C | C |

B owns the `RefreshIndex` use case and C owns `RecommendEvents`. The same tests run against the in-memory index and
Chroma, so replacing one with the other does not surprise C.

**`KeywordEmbeddingModel`** gives each text one dimension per concept, with keywords in Spanish and English:

| Concept | Example keywords |
| --- | --- |
| Music | concert, concierto, rock, jazz, banda |
| Theater | theater, teatro, play, obra, drama |
| Comedy | comedy, comedia, humor, stand-up |
| Sports | sports, deporte, fútbol, partido |
| Technology | conference, conferencia, software, datos |
| Family | family, familia, niños, circo |

It ignores case and accents, counts whole words and normalizes the vector. A small constant dimension keeps the vector
of a text without keywords valid. An event's text includes its type, so a `CONCERT` always counts as music.

**`FakeChatModel`** takes its behavior in the constructor: explain every event (the one used without a key), invent an
event id, explain only some events, raise an error, or never answer.

## Request Flow and Time Limits

```mermaid
sequenceDiagram
    participant U as CLIENT
    participant G as Gateway
    participant R as recommendation
    participant S as sales
    participant M as Gemini
    U->>G: GET /api/recommendation/recommendations?preference_text=...
    G->>G: validate token, generate correlation id
    G->>R: GET /recommendations (Authorization, X-Correlation-ID)
    R->>S: GET /orders (same Authorization and X-Correlation-ID)
    S-->>R: 200 own orders
    R->>R: take the current index version, look in the cache
    alt cached
        R-->>U: 200 cached result
    else not cached
        R->>M: embed the preference text (unless cached)
        M-->>R: vector
        R->>R: search, excluding past and bought events
        R->>M: explain the retrieved events
        M-->>R: explanations by event id
        R->>R: discard unknown ids, store in the cache
        R-->>U: 200 recommendations
    end
```

The use case wraps each step in `asyncio.timeout` and never retries within a request:

| Step | Limit | When it fails or expires |
| --- | --- | --- |
| Order history, all pages | 2.0 s | Continue as if there were no orders |
| Embedding of the preference text | 2.0 s | Continue as if no text had been sent |
| Explanations | 4.5 s | `null` explanations |
| **Total of external calls** | **8.5 s** | |
| Gateway, index and response | 1.5 s | Reserve up to the 10-second limit |

The chat model is asked for JSON that maps event ids to one sentence in Spanish. The service discards an explanation of
more than 300 characters.

## Index Refresh

A background task starts with the service and runs every 60 seconds, so a change arrives well within the 5 minutes of
the spec. It does not delay startup or `/health`.

```mermaid
sequenceDiagram
    participant T as Refresh task
    participant C as catalog
    participant M as Gemini
    participant I as Chroma
    participant Q as Requests
    T->>C: GET /events (all pages, no token)
    C-->>T: upcoming events
    T->>T: compare with the current version
    opt something changed
        T->>M: embed new and changed events, in batches of 20
        M-->>T: vectors
        T->>I: write a new collection and mark it ready
        T->>T: point to the new version
        Q->>I: new requests read the new version
        T->>I: delete versions older than the previous one
    end
```

- **Complete read:** the read counts only if the number of distinct events equals `total` and `total` did not change
  between pages. Otherwise, an event that starts during the read could shift the pages and hide another one.
- **Swap:** changing one reference in memory activates the new version. Requests in progress finish with the previous
  one, which is kept until the next swap.
- **Restart:** the service uses the newest collection marked ready for its embedding model, and deletes unfinished ones.
- **Failed batch:** its events keep their previous entry, if any, and are tried again 60 seconds later.
- **One writer:** Uvicorn runs a single worker, and `--reload` stops the old process before it starts the next one.
  Tests use a temporary folder, never the volume.

## Cache (DT-04)

| | Results | Preference text embeddings |
| --- | --- | --- |
| **What** | The final list with its explanations | The vector of a text |
| **Where** | Memory of the `recommendation` process | The same |
| **Key** | `sub`, bought event ids, normalized text, index version | Embedding model, normalized text |
| **TTL** | 30 minutes | 24 hours |
| **Invalidation** | A new index version or a new order changes the key; a result with an event that has started is discarded | A new embedding model changes the key |
| **Maximum size** | 1000 entries; the least recently used leaves first | 500 entries, the same way |
| **Never stored** | Results without explanations because of a failure, or computed without `sales` or without the embedding | Failed embeddings |

The order history is read on every request, so a purchase takes effect at once. Two equal requests at the same time can
both call the models, which is harmless. A restart empties both caches.

## API Contracts

Both contracts are written before the code and checked by the contract test of D-24.

`services/recommendation/openapi.yaml` (the gateway adds `/api/recommendation`), besides `GET` and `HEAD /health`:

```yaml
/recommendations:
  get:
    operationId: get_recommendations
    security: [{ bearerAuth: [] }]
    parameters:
      - name: preference_text
        in: query
        required: false
        schema: { type: string, maxLength: 200 }
    responses:
      "200":
        content:
          application/json:
            schema: { $ref: "#/components/schemas/RecommendationList" }
      "401": { description: No valid bearer token. }
      "403": { description: The user is not a CLIENT. }
      "422": { description: The preference text is too long. }
      "503": { description: The index cannot be read. }
```

```yaml
RecommendationList:
  type: object
  required: [basis, items]
  properties:
    basis: { type: string, enum: [HISTORY, PREFERENCES, HISTORY_AND_PREFERENCES, UPCOMING] }
    items:
      type: array
      maxItems: 5
      items: { $ref: "#/components/schemas/Recommendation" }
Recommendation:
  type: object
  required: [event_id, title, type, starts_at, venue, explanation]
  properties:
    event_id: { type: string }
    title: { type: string }
    type: { type: string }
    starts_at: { type: string, format: date-time }
    venue:
      type: object
      required: [name, city]
      properties: { name: { type: string }, city: { type: string } }
    explanation: { type: [string, "null"] }
```

New operation in `services/sales/openapi.yaml` (the gateway adds `/api/sales`):

```yaml
/orders:
  get:
    operationId: list_own_orders
    security: [{ bearerAuth: [] }]
    parameters:
      - { name: limit, in: query, schema: { type: integer, minimum: 1, maximum: 100, default: 20 } }
      - { name: offset, in: query, schema: { type: integer, minimum: 0, default: 0 } }
    responses:
      "200":
        content:
          application/json:
            schema: { $ref: "#/components/schemas/OrderSummaryPage" }
      "401": { description: No valid bearer token. }
      "403": { description: The user is not a CLIENT. }
      "422": { description: Invalid limit or offset. }
```

`OrderSummaryPage` has `items`, `limit`, `offset` and `total`. Each item has `order_id`, `event_id`, `status`,
`total_amount_centavos` and `currency`.

**Concurrency and idempotency:** `GET /orders` only reads committed orders, newest first, without locks. It cannot block
a purchase and needs no idempotency key or migration. `recommendation` changes no data of another service.

## Platform Changes

| Part | Change |
| --- | --- |
| Compose | Service `recommendation` with the `ticketera.*` labels, the hardening options and the healthcheck of `sales`. `GEMINI_API_KEY: ${GEMINI_API_KEY:-}` is optional. Volume `ticketera-recommendation-index`, owned by the non-root user. No `depends_on`, because it starts without `catalog` or `sales` |
| Gateway | `infra/gateway/routes/recommendation.conf`, like that of `sales` ([ADR-0003][adr-0003]), and `recommendation` in the gateway's `depends_on` (DS-07). Its `/health` is already public |
| Networks | Only `backend`, which reaches `sales`, `catalog`, the gateway and the Internet. No published port |
| `.env.example` | `GEMINI_API_KEY=` empty, so CI uses the fakes |
| CI `quality` | No change: it takes the services from Compose |
| CI `smoke-test` | The health check comes from the `ticketera.health-path` label. The service is added to `REQUEST_LOG_SERVICES` in `request-log-checks.sh`, to the list in `log-collection-checks.sh` and to the `service` values of `request-log.schema.json` and its test |
| Database isolation test | Checks that there is no `recommendation` database or role |
| Status page | One entry in `BACKEND_SERVICES` and one in `SERVICE_DESCRIPTIONS`, with their tests |

## Security Threat Analysis (STRIDE)

| Threat | Example | Mitigation |
| --- | --- | --- |
| Spoofing | `recommendation` asks `sales` for another user's orders | The token is forwarded unchanged and `sales` takes the user only from it (SR-02) |
| Elevation of privilege | An attacker who controls the `recommendation` container forges an `ADMIN` token, which `sales` and `catalog` accept without checking its signature | Non-root container with no capabilities, published port or database credentials; dependencies only from the lockfile. **Residual risk**, shared by every container in `backend`: checking signatures in the services is future work |
| Information disclosure | The token reaches Google, the catalog or a log | Only the `sales` adapter sends it. The HTTP clients use fixed addresses, follow no redirects and ignore proxy variables; `Caller` hides it |
| Information disclosure | Personal data reaches Google, whose free tier forbids sending it and lets Google read the content | Only titles of bought events, with nothing that identifies the user; no user identifiers, order identifiers, amounts, ticket codes or tokens (SR-11). A `CLIENT` can still write personal data in the preference text: the demo uses only test users |
| Information disclosure | The Gemini key leaks | Only in `.env`; sent in a header, never in a URL |
| Information disclosure | A cached result reaches another user | The `sub` is part of the key |
| Tampering | An event description or preference text gives orders to the chat model | It only writes explanations; unknown ids are discarded and the text is returned as plain text |
| Tampering | A client sends its own correlation id | The gateway replaces it; the service forwards only a well-formed one |
| Repudiation | Who asked for recommendations | The gateway, `recommendation` and `sales` log the same correlation id, and both services log the `sub` |
| Denial of service | Many different texts use up the free quota | Cache and 200-character limit. Without quota, the service still answers from the index |
| Denial of service | Slow models block the service | Asynchronous calls with time limits (SR-07) |

## Test Strategy

| Spec | Where | What |
| --- | --- | --- |
| `event-recommendations` | `services/recommendation/tests/unit/` | Every basis, exclusion, fallback and cache scenario, with fakes, a test clock and short time limits |
| `event-indexing` | `tests/unit/`, `tests/integration/` | Refresh scenarios with fakes; the index tests against the in-memory index and Chroma in a temporary folder; requests during a swap |
| `service-access` | `tests/acceptance/` | Token-claims contract, roles, request log and the headers sent to `sales` |
| Gemini adapters | `tests/unit/` | Request and response format with a simulated HTTP transport. A manual check with a real key goes to the team log |
| `order-history` | `services/sales/tests/` | Use case, PostgreSQL query and API |
| Contracts | `test_openapi_contract.py` of both services | Committed contract against the generated one |
| Through the gateway | `tests/api/recommendation/`, `tests/api/sales/` (Bruno) | `200`, `401`, `403` and `422`, and a purchase that removes an event from the recommendations |
| `service-health`, `database-isolation` | Smoke and isolation tests, Vitest | Platform changes of the previous section |
| Response times | A local script like `measure-catalog-latency.sh` | 95th percentiles, recorded in the team log; not a CI gate |

## Risks / Trade-offs

- [**Known limitation:** bought events that have already ended are lost from the history if the index is deleted or the
  embedding model changes, because the catalog no longer lists them] → The service falls back to the remaining history,
  the preference text or the next events. Future fix: read them from the catalog's event detail endpoint, which still
  returns them.
- [**Known limitation:** when `sales` fails or does not answer within its 2 seconds, an event that the `CLIENT` already
  bought can be recommended] → Accepted by the spec `event-recommendations`. Without `sales`, the service recommends as
  if the `CLIENT` had no orders (Req Recommendations work without sales - Scenario: Sales stopped, with preference
  text), and only the events in the orders that `sales` reports are excluded (Req Past and already bought events are
  never recommended - Scenario: Event already bought). The result is not cached, so the next request with `sales`
  working excludes the event again. Observed in task 5.9.
- [Chroma installs large packages it does not need here, such as `onnxruntime` and `kubernetes`] → A measures image
  size, memory and CI time in the skeleton pull request, before B and C build on it.
- [The gateway waits for `recommendation` to be healthy, so a broken image stops the whole system from starting] → The
  smoke test catches it before the merge, and the service starts without the index, Gemini, `catalog` or `sales`.
- [The fakes do not measure real quality] → A manual check with Gemini and the seed data before the delivery.
- [Google changes or withdraws a model] → Model names are constants of the adapters, and the service keeps answering
  without explanations.

## Migration Plan

1. Skeleton, ports, fakes, contracts and platform changes (A). The `sales` endpoint (C) does not depend on them.
2. Indexing (B) and recommending (C) in parallel, against the fakes.
3. Real adapters, seed data and final integration.
4. Existing environments only need `docker compose up --build`. The PostgreSQL volume does not change.
5. Rollback: revert the pull requests and delete the volume `ticketera-recommendation-index`.

Seed data uses fixed idempotency keys and fixed dates in 2027, so running it twice creates nothing new.

## Open Questions

None. The one this section had, whether the free-tier limits of Gemini change the batch size or the refresh interval,
was closed on 2026-12-14: both stay, at 20 events and 60 seconds (tasks 5.8 and 5.9).

Google does not publish the limits, so the team read them in AI Studio:

| Model | Requests per minute | Tokens per minute | Requests per day |
| --- | --- | --- | --- |
| `gemini-embedding-2` | 100 | 30,000 | 1,000 |
| `gemini-3.5-flash-lite` | 15 | 250,000 | 500 |

- Every text counts as one request, also inside a batch, so the limit that matters is 100 texts per minute, not the
  batch size. One refresh embeds up to 100 new events, and up to about 200 fit in the 2 minutes of the spec.
- Measured with 112 events and an empty index: the first refresh embedded 100, the next one the other 12, and the index
  was complete 68.3 seconds after the service became healthy.
- Not measured, but it follows from the limit: any other text in the same minute, such as a preference text, makes the
  fifth batch exceed it. The whole batch waits for the next refresh, so the first one embeds only 80 events.
- Indexing those 112 events again uses about 11 % of the daily requests, and every preference text that is not cached
  uses one more.
