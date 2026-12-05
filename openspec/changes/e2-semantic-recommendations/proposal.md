# Proposal

> Issue: #62. Scope agreed by the team in D-40 to D-43. Target date: 2026-12-12. Delivery: 2026-12-14.

## Why

A `CLIENT` can only browse the catalog by type and date; nothing suggests events that match what they like. DF-05
asks for recommendations based on history and preferences, and DT-04 for a justified cache. Both belong to Stage II,
which the team limits to this feature (D-40) to deliver it complete by 2026-12-14.

## What Changes

- **New microservice `recommendation`**, under `/api/recommendation/`, with the reference skeleton (D-33), the request
  log and the token-claims contract of the other services.
- **Semantic index:** the service reads published events from the public catalog API, turns them into embeddings and
  stores them in an embedded Chroma database. It refreshes the index without messaging.
- **Recommendations with RAG:** an authenticated `CLIENT` gets upcoming events similar to those they bought and to an
  optional preference text of at most 200 characters. The index retrieves the events, and the chat model only explains
  why each fits.
- **No orders and no preference text:** the service returns the next upcoming events by date, without calling the chat
  model.
- **Order history in `sales`:** a read-only endpoint lists the orders of the token's user. It is the only change to
  the Stage I core (D-41).
- **Gemini behind ports** (D-42): the free tier serves chat and embeddings. Fake adapters replace it in CI and when no
  key is set, so `docker compose up` works without one.
- **Cache inside the service:** it avoids repeated Gemini calls. The design defines what is cached, where, its
  invalidation and its TTL (DT-04).
- **Seed data:** published events, their `sales` inventory and sample orders, loaded through the existing APIs.
- **Health:** `GET /health` keeps the fields `status`, `service` and `database`. Here `database` reports the embedded
  index: `ok` when it can be read, even if it is empty, and `unavailable` with `503` when it cannot. Gemini and
  `catalog` do not affect it. The status page shows the new service.
- **ADR-0012**, a single record for three decisions: the embedded vector store instead of a PostgreSQL database, the
  external model provider, and feeding the index by reading the public catalog API instead of domain events, which
  deviates from the course's reference design.

## Capabilities

### New Capabilities

- `recommendation/event-recommendations`: personalized recommendations, their explanations, cache and degraded mode.
- `recommendation/event-indexing`: building and refreshing the semantic index of published events.
- `recommendation/service-access`: the token-claims contract of `e1-identity-access`, applied to `recommendation`.
- `sales/order-history`: a user lists their own orders.

### Modified Capabilities

- `platform/database-isolation`: a service that stores only a rebuildable index needs no logical PostgreSQL database.
- `platform/service-health`: `database` can report an embedded index, and the status page also shows `recommendation`.

## Non-goals

- Conversational agent: each request is independent and keeps no dialogue.
- Reranking and hybrid search.
- Redis, RabbitMQ and Ollama.
- A Grafana panel for this service.
- React screens. The existing status page only gets one more entry.
- Payments, and the closing tasks of `project-bootstrap`: they stay pending (D-40).
- Prices and seat availability in the recommendations: they stay in `sales`.

## Impact

| Bounded context | Change | Responsible (D-43) |
|---|---|---|
| `recommendation` (supporting, new) | Service skeleton, ADR and final integration | Integrante A |
| `recommendation` | Catalog reader, embeddings and Chroma index | Integrante B |
| `recommendation` | Recommendation use case and cache | Integrante C |
| `sales` (core) | Order history endpoint | Integrante C |
| `catalog` (supporting) | None in its code; seed data only | Integrante B |
| Platform | Gateway route, Compose, CI and status page entry | Integrante A |

- **APIs:** one new OpenAPI contract (`recommendation`) and one new operation in `services/sales/openapi.yaml`. The
  `sales` database needs no migration: `orders` is already indexed by customer.
- **Dependencies:** Chroma and the Gemini API, the first external service the system calls at run time.
- **Configuration:** an optional Gemini key in `.env`, with an empty placeholder in `.env.example`.
- **CI:** `platform/continuous-integration` requires the smoke test to cover every backend service, so it must cover
  `recommendation`.
- **Archiving:** this change cannot be archived before `project-bootstrap`, which defines the two modified capabilities
  and whose closing is out of scope for Stage II (D-40).

## Risks and Rollback

- **Short schedule (8 days to the target date):** the contracts and ports are agreed first, so the three members work
  in parallel against fakes. 2026-12-13 is the only buffer day.
- **Gemini is down or its quota runs out:** the preference text cannot be embedded unless its embedding is cached,
  so the service falls back to history-based results from the stored vectors, without explanations. A `CLIENT` with no
  orders gets the next upcoming events by date.
- **Personal data reaches Gemini:** the free tier lets Google use the content it receives. The service sends event texts
  and the preference text, never user ids, orders or tokens.
- **Prompt injection through event descriptions or preferences:** the model cannot add events to the result, because
  only retrieved events are returned, and its output is treated as plain text.
- **One user sees another's history:** `sales` filters only by the token's `sub` and accepts no user parameter.
- **Stale index:** a new event appears only after the next refresh. The design sets the interval.
- **Incompatible embeddings:** vectors from the fake and the Gemini adapters cannot be mixed, so each model has its own
  collection.
- **Chroma makes the image and memory use grow:** A measures both before the rest builds on it. CI must stay under 15
  minutes, and some machines have about 3 GiB for WSL (#24).
- **Rollback:** revert the pull requests and delete the service's volume. No other service depends on `recommendation`,
  its index can be rebuilt, and the `sales` endpoint is read-only.
