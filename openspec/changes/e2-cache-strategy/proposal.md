# Proposal

> Issue: #71. Decision: D-44, approved by the team on 2026-12-15. The first pull request of this change is the planning
> and the second one, the implementation.

## Why

DT-04 asks for a justified cache strategy: what, where, invalidation and TTL. Today the cache of `recommendation` lives
in the memory of its process, so every restart empties it and the next requests spend the limited Gemini quota again.
Moving it to Redis keeps the results across restarts. It must not add a new way for the service to fail.

## What Changes

- **New container `redis`**, used only as a cache: no persistence, no published port, and a network shared only with
  `recommendation`.
- **The cache of `recommendation` moves to Redis**, with the same content and the same TTLs: 30 minutes for results and
  24 hours for embeddings of preference texts.
- **Degraded mode:** when the cache is stopped or does not answer, the service recommends as if nothing were cached.
- **The embedding model becomes part of a result's key.** Without it, adding a Gemini key would return the cached
  explanations of the fake models, now that results survive a restart.
- **New required variable** `REDIS_PASSWORD` in `.env`.
- **ADR-0013**, written in the implementation.

The public API, `/health` and the response of a recommendation request do not change.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `recommendation/event-recommendations`: a change of embedding model invalidates a cached result; recommendations work
  without the cache; cached results survive a restart of the service; the cache stores no credentials or plain
  preference text.
- `platform/local-environment`: "Containers wait for their dependencies to be healthy" becomes false, because
  `recommendation` waits only for `redis` to start. The requirement gets an exception for a cache.

## Non-goals

- Caching the catalog or the seat availability.
- Redis users with their own permissions (ACLs), and TLS between the service and Redis.
- More than one replica of `recommendation`: the embedded Chroma index still belongs to one process (NEG-002 of
  [ADR-0012](/docs/adr/adr-0012-recomendaciones-semanticas.md)).
- The problems of the explanations in issue #69.

## Impact

| Bounded context | Change | Responsible |
|---|---|---|
| `recommendation` (supporting) | Cache port, use case, Redis adapter and wiring | Integrante A |
| Platform | Compose, `.env.example` and one smoke check | Integrante A |
| `sales`, `catalog`, `payments`, `identity` | None | — |

- **Reviewers:** Integrante B and Integrante C.
- **Dependencies:** the official Redis image and the `redis` Python package.
- **Configuration:** every member adds `REDIS_PASSWORD` to their `.env`; without it, Compose stops and names it.
- **CI:** no workflow change. `docker compose run` starts `redis` as a dependency of `recommendation`.
- **Archiving:** after `project-bootstrap` and `e2-semantic-recommendations`, which define the modified capabilities.

## Risks and Rollback

| Risk | Mitigation |
|---|---|
| Redis stops or hangs, and recommendations fail or exceed 10 seconds | 0.2 seconds per cache call, no retries, and no more cache calls in that request after a failure |
| One more container on machines with little memory (#24) | 64 MiB limit, measured before the merge |
| A cached result reaches another `CLIENT` | The `sub` is part of the key, and a connection with a pending answer is never reused |
| Results now survive a restart, so an old one can be served for up to 30 minutes after the index volume is deleted | `CONTRIBUTE.md` recreates Redis in the same steps |

**Rollback:** revert the implementation pull request and run `docker compose up -d --build --remove-orphans`. Nothing is
lost, because the cache holds only data that can be computed again.
