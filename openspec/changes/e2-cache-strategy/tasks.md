# Tasks

> **Owner:** Integrante A implements every task; Integrante B and Integrante C review. **Start:** the implementation can
> start from the planning branch, before the planning pull request is merged; its own pull request is merged after it.
> The team approved D-44 on 2026-12-15. One implementation branch, `feature/e2-cache-strategy-redis`, and one pull
> request with `Closes #71`.
>
> **Commits:** each red test task is committed as `test(...)` before the `feat(...)` that makes it pass (RB-12). Each
> scenario gets its own test, with the requirement and scenario in its docstring (PLAN 3.4). Every command runs in a
> container (D-12).
>
> **API tests:** the public API does not change, so there are no new Bruno requests or contract changes; task 1.8 runs
> the existing ones.
>
> Notation: `Req` = requirement of `specs/recommendation/event-recommendations`, unless another spec is named;
> `CS` = decision in `design.md`.

## 1. Cache of recommendation in Redis (A)

- [x] 1.1 Add the `redis` service and the `cache` network to `docker-compose.yml`, as in design, Platform Changes; give
  `recommendation` its `REDIS_URL`, the `cache` network and `depends_on` with `service_started` (CS-07). Add
  `REDIS_PASSWORD` to `.env.example` and the `redis` package, pinned, to `pyproject.toml` and `uv.lock`. Verify:
  `docker compose config` names `REDIS_PASSWORD` when it is missing; the system starts healthy; the healthcheck fails
  with a wrong password; `redis` runs as `999:1000`, publishes no port and shares a network only with `recommendation`;
  with a healthcheck forced to fail in a temporary override file, every other container becomes healthy (Req
  platform/local-environment: Containers wait for their dependencies to be healthy - Scenario: The cache never becomes
  healthy).
- [x] 1.2 Write the failing unit tests of the asynchronous port, the new key and the degraded mode (CS-02, CS-03,
  CS-05). Move the current cache tests to the asynchronous methods, which keeps the four existing scenarios of Req
  Repeated requests reuse the cached result, and add its Scenario: Embedding model changed. Add Req Recommendations
  work without the cache - Scenarios: Cache stopped; Cache hung, checking one failed call per request, a failed write,
  and that the next request uses the cache again. The test of a failed write sends a preference text and checks that
  the basis does not change: today a timeout while writing the embedding would discard a valid vector (review of
  #72). Start the contract suite in `tests/contract/` with the in-memory adapter. Verify: the new tests fail for the
  expected reason.
- [x] 1.3 Implement the asynchronous port with `CacheUnavailable`, `embedding_model_id` in `ResultKey`, the 0.2-second
  limit and the degraded mode in `RecommendEvents`, and the asynchronous in-memory adapter. Write the embedding
  outside the `try` that catches `TimeoutError` and `ModelUnavailable` of `embed_text`, so a failed write never
  discards a valid vector (review of #72). Verify: the tests of 1.2 pass, with `bin/lint` and `mypy`.
- [x] 1.4 Write the failing tests of the Redis adapter, with the `redis` marker and the rules of design, Test Strategy.
  Run the contract suite against it, and check: both TTLs; an unreadable value counts as a miss; a stopped server and
  one that never answers raise `CacheUnavailable` or reach the limit, without retries (CS-04); a wrong password and a
  host name that does not resolve, which is how a stopped container looks in Docker, raise `CacheUnavailable` without
  retries too; after a cancelled call, the next one gets its own answer; errors, `repr` and logs show neither the
  password nor the URL. Add Req Cached results survive a restart of the
  service - Scenario: Service restarted between two equal requests, and Req The cache stores no credentials or plain
  preference text - Scenario: Content of the cache after a request. Test the composition with and without `REDIS_URL`
  (CS-08). Verify: the new tests fail for the expected reason.
- [x] 1.5 Implement the Redis adapter in `infrastructure/` (CS-04, CS-06) and choose it in `api/main.py` when
  `REDIS_URL` is set. Set the client to make no retries, and close its connections when the service stops, in
  `api/app.py`. Add `redis` to the modules that the domain must not import, in `.importlinter`. Give the container the
  alias `redis.internal` in `docker-compose.yml`, use it in `REDIS_URL` and add it to design, Platform Changes: with
  `redis` stopped, its name without a dot takes 4 s to fail and delays other lookups. Correct the comment of the
  `Dockerfile`: only the index belongs to a single process. Verify: the tests of 1.4 pass, with `bin/lint` and `mypy`;
  with `redis` stopped and 40 simultaneous requests, an unrelated lookup no longer waits.
- [x] 1.6 Add one check to `tests/smoke/recommendation-checks.sh`: a repeated request of the `CLIENT` test user raises
  `keyspace_hits` of `redis` (Req Repeated requests reuse the cached result - Scenario: Cache hit). The requests send
  no preference text, so the only possible hit is the cached result and not an embedding (review of #72), and the
  counter is read just before and just after the second one. It runs after the index refresh check, so a new index
  version does not cause a miss, and never prints the password. Verify: it passes with the system running, and fails
  with `redis` stopped.
- [x] 1.7 Write ADR-0013 in `docs/adr/` with the `create-architectural-decision-record` skill (CS-01, CS-03, CS-07) and
  add it to the index. It says that NEG-002 of ADR-0012 now applies only to the index, and NEG-002 gets a link to
  ADR-0013, with no other change in ADR-0012 (review of #72). Update `README.md`: the diagram, the number of containers
  and ADRs, `REDIS_PASSWORD`, the cache and the status of the change. Update `CONTRIBUTE.md`: adding `REDIS_PASSWORD` to
  an existing `.env`, the steps for deleting the index, which now recreate `redis` too, the tests that need Redis, which
  no longer run with `--no-deps`, and what happens when the cache fails. Verify: the commands of `CONTRIBUTE.md` work as
  written.
- [ ] 1.8 Check the whole change on a running system. Run every test of `recommendation` with coverage of at least 80 %
  (D-18), the smoke test, the isolation test, and `tests/api/run.sh seed` and `recommendation`. Repeat a request after
  restarting `recommendation`, with `redis` stopped and with it paused. Measure the p95 with
  `measure-recommendation-latency.sh` (Req Cached recommendations are answered quickly: at most 500 ms; 61 ms before
  this change) and the memory of `redis` (at most 64 MiB). Write the team log entry in `docs/bitacora/`, with the
  measurements and the AI use. Verify: `openspec validate e2-cache-strategy --strict` passes, and the results are in
  the log and in the pull request.

## Workflow follow-up

- Archive this change only after `project-bootstrap` and `e2-semantic-recommendations`, because it modifies two of their
  requirements; run `openspec validate --all --strict` first.
