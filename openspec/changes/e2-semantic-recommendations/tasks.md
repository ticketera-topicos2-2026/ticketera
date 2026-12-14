# Tasks

> **Pull requests and owners (D-43):** five branches, one pull request each. A pull request merges as soon as it is
> approved and the groups in its "Needs merged" column are merged, so group 2 can merge first. Every pull request
> carries `Refs #62`; the integration pull request, merged last, also carries `Closes #62` (D-37). Each one needs the
> approval of a member other than its author; A also reviews every change to the gateway and Compose (CODEOWNERS).
> Only A edits `CONTRIBUTE.md` (task 5.10), so parallel branches do not conflict on it: B and C write their part in the
> description of their pull request. Target date 2026-12-12, buffer 2026-12-13, delivery 2026-12-14.
>
> | Group | Owner | Branch (`feature/e2-semantic-recommendations-` + suffix) | Dates | Needs merged |
> |---|---|---|---|---|
> | 1. Skeleton | A | `skeleton` | Mon 2026-12-07 to Tue 2026-12-08 | — |
> | 2. Sales order history | C | `order-history` | Mon 2026-12-07 to Wed 2026-12-09 | — |
> | 3. Indexing | B | `indexing` | Mon 2026-12-07 to Wed 2026-12-09 | 1, except `[early]` tasks |
> | 4. Recommending | C | `recommending` | Wed 2026-12-09 to Thu 2026-12-10 | 1, except `[early]` tasks |
> | 5. Integration | A | `integration` | Fri 2026-12-11 | 1 to 4 |
>
> **Starting before the skeleton is merged:** `[early]` marks a task of B or C that needs only the domain types, the
> ports and the fakes of tasks 1.2 to 1.7, not the app, Compose or the gateway. Tasks 1.1 to 1.7 come first, and A
> pushes them on Mon 2026-12-07; B and C branch from the skeleton branch and never push to it (D-35). A port that has to
> change goes back to A in the skeleton pull request, never silently into another branch (PLAN 3.1). Group 2 and task
> 3.1 need nothing from group 1. The Chroma tasks of group 3 wait for the measurements of task 1.19.
>
> **Moving onto `main` after the skeleton is merged:** `main` gets the skeleton as one squashed commit (D-13), so a
> plain rebase would replay A's original commits. Each of B and C writes down the last skeleton commit their branch
> contains (`S`) when they branch, and again whenever they take newer skeleton commits; GitHub deletes the skeleton
> branch on merge (D-35), so `S` cannot be looked up later. For B (C does the same with `-recommending`):
>
> ```bash
> git fetch origin
> git switch -c feature/e2-semantic-recommendations-indexing origin/feature/e2-semantic-recommendations-skeleton
> git rev-parse HEAD    # S: write it down
> # ... after the skeleton pull request is merged:
> git fetch origin
> git rebase --onto origin/main S feature/e2-semantic-recommendations-indexing
> git push --force-with-lease origin feature/e2-semantic-recommendations-indexing
> ```
>
> The rebase replays only the commits after `S`; a conflict means A changed a file after `S` in review.
>
> **Contingency:** if group 2 is not merged by Thu 2026-12-10, `recommendation` runs as specified for `sales`
> unavailable, as if the `CLIENT` had no orders (Req Recommendations work without sales), and the checks that need
> `GET /orders` (the `HISTORY` check of 4.16, the `sales` line of 5.4, the purchase of 5.5) wait for it. A takes over
> the tasks of group 3 that are not done by Wed 2026-12-09 at night.
>
> **Test levels:** `[unit]` = pytest with fakes, FastAPI's `TestClient` or a simulated `httpx` transport, or Vitest;
> `[integration]` = real infrastructure: PostgreSQL, Chroma in a temporary folder, or the running system in the smoke
> and isolation tests of CI; `[bruno]` = a Bruno collection through the gateway, run with `tests/api/run.sh`;
> `[manual]` = a measurement or check by a member, recorded in the team log. A test task names every scenario it
> covers; each scenario gets its own test, named after it, with the requirement and scenario in its docstring
> (PLAN 3.4). `[bruno]` and `[manual]` tasks check through the running system scenarios that a `[unit]` or
> `[integration]` test already drove, so they come after the implementation.
>
> **Commits:** each red test task is committed as `test(...)` before the `feat(...)` or `fix(...)` that makes it pass
> (RB-12). Every command runs in a container, for example `docker compose run --rm recommendation pytest` (D-12).
> Notation: `Req` = requirement of the spec named after it (`specs/recommendation/<capability>`,
> `specs/sales/order-history` or `specs/platform/<capability>`); `SR` = decision in `design.md`.

## 1. Skeleton, ports, fakes and platform (A, Mon 2026-12-07 to Tue 2026-12-08)

- [x] 1.1 Create `services/recommendation/` with the reference structure of `sales` (D-33): the packages `domain`,
  `application`, `infrastructure` and `api`; `pyproject.toml` with FastAPI, Pydantic, `httpx`, Chroma and Uvicorn,
  the development tools of `sales`, `fail_under = 80` and the `import-linter` layer contracts; `uv.lock` generated in
  a container; `bin/lint`; a `Dockerfile` on the base image digest of `sales`, non-root, with `uv sync --frozen` and
  one Uvicorn worker with `--no-access-log` (DS-25, RL-10, SR-03). Add the Compose service with the `ticketera.*`
  labels, the hardening options and the healthcheck of `sales`, `GEMINI_API_KEY: ${GEMINI_API_KEY:-}`, the volume
  `ticketera-recommendation-index` owned by the non-root user, only the `backend` network, no published port and no
  `depends_on`; add `GEMINI_API_KEY=` empty to `.env.example` (design, Platform Changes). Verify:
  `docker compose run --rm recommendation bin/lint` and `mypy` pass on the empty packages, and `docker compose config`
  passes without `GEMINI_API_KEY`.
- [x] 1.2 [unit] Write the domain tests (red): `PreferenceText` accepts 1 to 200 characters after trimming, and a text
  made only of spaces is no preference text; `RecommendationList` holds a `basis` (`HISTORY`, `PREFERENCES`,
  `HISTORY_AND_PREFERENCES`, `UPCOMING`) and at most 5 recommendations, each event once; a `Recommendation` has an
  event and an optional explanation; `CatalogEvent` builds its embedding text with its type (design, Domain Model).
  Verify: the tests fail with `pytest tests/unit/test_domain.py`.
- [x] 1.3 Implement the value objects of 1.2 in `domain/`, with no framework import. Verify: the tests of 1.2 pass;
  `bin/lint` (with `lint-imports`) and `mypy` pass.
- [x] 1.4 [unit] Write the tests of the ports' types and of the fakes (red): `Caller`'s `repr` never contains the
  `Authorization` header (Req Services never expose or accept tokens outside the Authorization header - Scenario:
  Request with a token is logged, at type level); `KeywordEmbeddingModel` gives one dimension per concept of the
  design's table, with Spanish and English keywords, ignores case and accents, counts whole words, normalizes the
  vector, keeps a text without keywords valid with its constant dimension, counts a `CONCERT` as music, and has its
  own `model_id`; `FakeChatModel` in each mode (explain every event, invent an event id, explain only some, raise
  `ModelUnavailable`, never answer); the fixed `CatalogReader` that can fail on a chosen page; the `OrderHistory` of
  orders per `sub` that can fail or never answer. Every fake records what it receives, so tests can assert that a model
  got no request and inspect its content (SR-06, SR-09). `RecommendationCache` gets no fake: its test double is C's
  adapter with a test clock (design, Ports and Parallel Work). Verify: the tests fail.
- [x] 1.5 Implement `application/ports.py` exactly as in the design: the protocols, `SearchCriteria`, `Caller`,
  `IndexEntry`, `ExplanationRequest`, `ResultKey` and the exceptions `CatalogUnavailable`, `ModelUnavailable`,
  `IndexUnavailable` and `OrderHistoryUnavailable`; and the fakes of 1.4 in `infrastructure/fakes/`. Verify: the tests
  of 1.4 pass; `mypy` passes.
- [x] 1.6 [unit] Write the shared index store suite `tests/contract/test_event_index_store.py` (red), parametrized by a
  store factory so group 3 adds Chroma: the first `current` is an empty snapshot; `publish` returns a snapshot with a
  higher version and leaves the earlier snapshot unchanged (SR-05); `most_similar` and `next_upcoming` skip entries no
  longer listed, events started at the criteria's time and excluded ids, honor the limit and order by similarity or by
  start time; `find` also returns entries no longer listed; a store set to fail raises `IndexUnavailable` (design,
  Domain Model: `EventIndex`; Req Events no longer listed remain only as history - Scenario: Event no longer listed,
  at store level). Verify: the suite fails.
- [x] 1.7 Implement the in-memory `EventIndexStore` and `IndexSnapshot` in `infrastructure/fakes/`, then push the
  branch on Mon 2026-12-07 so B and C can start their `[early]` tasks. Verify: the suite of 1.6 passes; the branch is
  on GitHub.
- [x] 1.8 [unit] Write `tests/acceptance/test_service_access.py` (red), the token-claims tests of `sales` applied to
  `recommendation`, with a route that requires `ADMIN` defined only in the test module, on the app under test, and
  never in the application's router (Req Services take roles only from the platform roles
  in realm_access.roles - Scenarios: Default roles of the identity service; Role in another claim; Token without realm
  roles. Req Services identify the user only from the token - Scenarios: Forged identity header; Forged role in the
  body. Req Services authorize by role - Scenarios: CLIENT calls an ADMIN-only endpoint; EVENT_OWNER calls an
  ADMIN-only endpoint; ADMIN calls an ADMIN-only endpoint; Protected endpoint reached without a token. Req Services
  trust the token validated by the gateway - Scenarios: Valid token forwarded by the gateway; Payload that cannot be
  decoded. Req Services never expose or accept tokens outside the Authorization header - Scenarios: Request with a
  token is logged; Token in the query string). Verify: the tests fail.
- [x] 1.9 Implement `api/auth.py` from that of `sales`: it stores the accepted `sub` in `request.state.user_id`
  (RL-06) and builds the `Caller` with the `Authorization` header and the correlation id only when it is well formed
  (RL-03). Verify: the tests of 1.8 pass.
- [x] 1.10 [unit] Write `tests/unit/test_request_log.py`, a copy of that of `sales` with
  `service_name="recommendation"`, and an acceptance test (red): one line per request with exactly the fixed fields,
  and a request with a preference text writes one line that does not contain the text (Req Recommendation requests are
  logged like those of the other services - Scenario: Request with a preference text; RL-08). Verify: the tests fail.
- [x] 1.11 Copy `api/request_log.py` and add the middleware to the app. Verify: the tests of 1.10 pass.
- [x] 1.12 [unit] Write `tests/test_health_api.py` (red): with an empty in-memory index, `GET` and `HEAD /health`
  answer `200` with `status` `ok`, `service` `recommendation` and `database` `ok` within 1 second (Req The health
  endpoint reports a healthy service - Scenario: Healthy recommendation service with an empty index); with the
  catalog, order history and both model fakes failing or never answering, the answer is still `200` with `database`
  `ok` (Scenario: Other services and models unavailable); with a store that raises `IndexUnavailable`, `503` with
  `status` and `database` `unavailable` within 3 seconds (Req The health endpoint reports an unreachable database -
  Scenario: Embedded index unreadable, with the fake; task 3.14 repeats it with Chroma). The other scenarios of both
  requirements (Healthy catalog service; Database stopped; Database available again) keep the health tests of
  `catalog`, `sales` and `payments`; for `recommendation` the database container plays no part, as Scenario: Other
  services and models unavailable shows. Verify: the tests fail.
- [x] 1.13 Implement `application/health.py` and `api/health.py`; the index opens on first use, never at startup
  (SR-15). Verify: the tests of 1.12 pass.
- [x] 1.14 [unit] Write `services/recommendation/openapi.yaml` exactly as in the design (`/recommendations`,
  `RecommendationList`, `Recommendation`, `GET` and `HEAD /health`), `tests/test_openapi_contract.py` like that of
  `sales` (D-24), and `tests/acceptance/test_recommendations_api.py` with the app wired to fakes (red): an empty index
  gives `200` with an empty list (Req A CLIENT gets a short list of recommended events - Scenario: Empty index); the
  `CLIENT`, `EVENT_OWNER`, `ADMIN` and no-token cases give `200`, `403`, `403` and `401` (Req Only a CLIENT gets
  recommendations - Scenarios: CLIENT; EVENT_OWNER; ADMIN; No token); 200 characters gives `200`, and 201 gives `422`
  naming `preference_text` while no model fake receives a request (Req The preference text has at most 200
  characters - Scenarios: Text at the limit; Text over the limit). Verify: the tests fail.
- [x] 1.15 Implement the route `GET /recommendations` with the design's schemas, a `RecommendEvents` that returns the
  next upcoming events of the current snapshot (the minimum for 1.14; C completes it in group 4) and the composition
  root that wires the fakes. Verify: the tests of 1.14 and the contract test pass; coverage of the service is at least
  80 %.
- [x] 1.16 [integration] Write the platform checks (red): an example line with `service` `recommendation` passes the
  `unittest` of `tests/platform/request-log.schema.json`; `recommendation` joins `REQUEST_LOG_SERVICES` in
  `tests/smoke/request-log-checks.sh` and the service list of `log-collection-checks.sh`; a new
  `tests/smoke/recommendation-checks.sh`, sourced by `smoke-test.sh`, checks that `GET /api/recommendation/health`
  answers `200` with `database` `ok` (Req The health endpoint reports a healthy service - Scenario: Healthy
  recommendation service with an empty index, through the gateway) and that `GET /api/recommendation/recommendations`
  answers `401` without a token and `200` with the `CLIENT` test token (Req Only a CLIENT gets recommendations -
  Scenarios: No token; CLIENT, through the gateway). Verify: the checks fail.
- [x] 1.17 Add `recommendation` to the `service` values of `request-log.schema.json`, write
  `infra/gateway/routes/recommendation.conf` like that of `sales` (ADR-0003) and add `recommendation` to the gateway's
  `depends_on` (DS-07). Verify: `python -I -B -m unittest discover -s tests/platform` and
  `COMPOSE_FILE=docker-compose.yml:tests/smoke/compose.echo.yml tests/smoke/smoke-test.sh --require-echo` pass.
- [x] 1.18 [integration] Add to `tests/platform/database-isolation.sh` the check that the database container holds no
  database and no role named `recommendation` (Req Each service has its own logical database - Scenario: Service that
  stores only a rebuildable index); the check of the other databases stays as it is (Scenario: Databases after the
  first start). Nothing creates them, so the new check passes at once: show that it works by creating the role by hand,
  seeing it fail, and dropping the role. Verify: the isolation test passes after `docker compose up --wait`.
- [x] 1.19 [manual] Measure the image size of `recommendation`, the memory of its idle container after
  `docker compose up --wait`, and the duration of the `quality` and `smoke-test` jobs of this pull request against the
  last run on `main`; write the numbers in the pull request description, for the team log of 5.12. If they put the
  15-minute CI limit or the machines with about 3 GiB for WSL (#24) at risk, stop and raise it with the team before B
  starts on Chroma (proposal, Risks; PLAN 3.1). Verify: the numbers are in the pull request description.

## 2. Sales order history (C, Mon 2026-12-07 to Wed 2026-12-09)

- [x] 2.1 [unit] Add the operation `GET /orders` and the schemas `OrderSummaryPage` and `OrderSummary` of the design
  to `services/sales/openapi.yaml` (SR-14). The operation is committed here, not in group 1, because the contract test
  of `sales` would fail on `main` until the route exists. Verify: `docker compose run --rm sales pytest
  tests/test_openapi_contract.py` fails.
- [x] 2.2 [unit] Write the use case tests in `tests/unit/test_application.py` with `fake_uow.py` (red) (Req A CLIENT
  lists their own orders - Scenarios: CLIENT with orders; CLIENT without orders. Req The order list is paginated -
  Scenario: Second page). Verify: the tests fail.
- [x] 2.3 Implement the use case that lists a customer's orders, newest first, as summaries without tickets and with
  their total, and the repository port method it needs. Verify: the tests of 2.2 pass.
- [x] 2.4 [integration] Write the PostgreSQL repository tests in `tests/integration/test_postgres_repositories.py`
  (red): only the given customer's orders, newest first, with `limit`, `offset` and `total`; two sessions listing for
  two customers at the same time each get only their own (Req The order list accepts no user parameter - Scenario: Two
  CLIENTs at the same time, at repository level); the list answers while a purchase transaction holds its locks
  (design, Concurrency and idempotency). Verify: the tests fail.
- [x] 2.5 Implement the query in `infrastructure/repositories.py` on the existing index by customer, with no migration.
  Verify: the tests of 2.4 pass; `tests/test_migrations.py` passes unchanged.
- [x] 2.6 [unit] Write the API tests in `tests/unit/test_api_endpoints.py` (red): `200` with the summary fields and no
  ticket code (Req A CLIENT lists their own orders - Scenarios: CLIENT with orders; CLIENT without orders; Order just
  created); `customer_id=usr-20` in the query string and an `X-User-Id` header are ignored (Req The order list accepts
  no user parameter - Scenario: Another user in the query string); two `CLIENT` users in parallel threads get their
  own orders (Scenario: Two CLIENTs at the same time); `limit=101` gives `422` naming `limit`, and `limit=0` and
  `offset=-1` give `422` (Req The order list is paginated - Scenario: Limit over the maximum); `EVENT_OWNER`, `ADMIN`
  and no token give `403`, `403` and `401` (Req Only a CLIENT lists orders - Scenarios: EVENT_OWNER; ADMIN; No token).
  Verify: the tests fail.
- [x] 2.7 Implement the route and its schemas in `api/`. Verify: the tests of 2.1 and 2.6 pass; `pytest --cov` keeps
  80 % or more; `bin/lint` and `mypy` pass.
- [x] 2.8 [bruno] Add to `tests/api/sales/` the requests `06_list_own_orders` (the order of `03_purchase_tickets` is
  first, with no ticket code), `07_customer_id_is_ignored`, `08_limit_over_the_maximum`, `09_event_owner_forbidden`,
  `10_admin_forbidden` and `11_orders_need_a_token` (Req A CLIENT lists their own orders - Scenario: Order just
  created; Req The order list accepts no user parameter - Scenario: Another user in the query string; Req The order
  list is paginated - Scenario: Limit over the maximum; Req Only a CLIENT lists orders - all scenarios). Verify:
  `tests/api/run.sh sales` passes.

## 3. Indexing (B, Mon 2026-12-07 to Wed 2026-12-09)

- [x] 3.1 [early] [bruno] Write the seed collection `tests/api/seed/` (SR-16): published events of every concept of
  the `KeywordEmbeddingModel` table, including rock concerts, jazz concerts and classic plays, with fixed dates in 2027;
  their `sales` inventory; and orders of the `CLIENT` test user for some rock concerts, all with fixed idempotency
  keys. Each request asserts its result, accepting the replay answer on a second run. Verify: `tests/api/run.sh seed`
  passes twice in a row, and the second run creates no event, inventory or order.
- [x] 3.2 [early] [unit] Write `tests/unit/test_refresh_index.py` with the fakes (red): one refresh indexes 100 listed
  events (Req The index is built at startup - Scenario: First start); a reader that lists 150 events gives 150 entries
  (Scenario: Catalog with several pages, at use case level); a new event is indexed and a changed one embedded again
  with its new data (Req The index is refreshed periodically - Scenarios: New event; Changed event); a refresh without
  changes sends the embedding model no request (Scenario: Unchanged events); the version changes when an event is added
  and stays the same without changes (Req The index has a version - Scenarios: Refresh with changes; Refresh without
  changes); only new and changed events are embedded, in batches of 20. Verify: the tests fail.
- [x] 3.3 [early] Implement `RefreshIndex` in `application/` and the invariants of `EventIndex` in `domain/` (one
  embedding model; the version changes only when an entry is added, changed or no longer listed). Verify: the tests of
  3.2 pass.
- [x] 3.4 [early] [unit] Write the failure tests of `RefreshIndex` (red): with the reader failing, the current snapshot
  and version stay the same (Req A failed refresh keeps the previous index - Scenario: Catalog unavailable); with the
  reader failing on the second page, nothing changes and no event is marked as no longer listed (Scenario: Catalog
  fails halfway); with the embedding model failing after 60 of 100 new events, the 60 can be found and the next refresh
  embeds only the other 40 (Req Events that cannot be embedded are retried - Scenario: Embedding model quota
  exhausted); a changed event whose batch fails keeps its previous entry; an event the reader no longer lists is kept,
  marked, skipped by `most_similar` and `next_upcoming` and returned by `find` (Req Events no longer listed remain only
  as history - Scenario: Event no longer listed). Verify: the tests fail.
- [x] 3.5 [early] Implement the failure handling of 3.4 in `RefreshIndex`. Verify: the tests of 3.4 pass.
- [x] 3.6 [early] [unit] Write the catalog reader tests with a simulated `httpx` transport (red): it reads
  `GET http://catalog:8000/events` with `limit=100` page by page until `total`, and 150 events over two pages give 150
  events (Req The index is built at startup - Scenario: Catalog with several pages); a `total` that changes between
  pages, a number of distinct events other than `total`, an error status, a connection error or a timeout raise
  `CatalogUnavailable` (design, Index Refresh: complete read); it sends no `Authorization` header (Req Only public
  events are indexed - Scenario: Draft) and no `X-Correlation-ID` (Req Calls to other services carry the correlation
  id - Scenario: Index refresh, at adapter level); it follows no redirect and ignores proxy variables (design, STRIDE).
  Verify: the tests fail.
- [x] 3.7 [early] Implement the catalog reader in `infrastructure/`. Verify: the tests of 3.6 pass.
- [x] 3.8 [early] [unit] Write the Gemini embedding adapter tests with a simulated transport (red): model
  `gemini-embedding-2` with 768 dimensions, at most 20 events per request, the key only in a header and never in the
  URL, a body with only event texts or the preference text (Req Models receive no personal data - Scenario: Request
  content sent to the models, embedding side), and an error status, a timeout or a malformed body raise
  `ModelUnavailable`; its `model_id` names the model and the dimensions (SR-08). Verify: the tests fail.
- [x] 3.9 [early] Implement the Gemini embedding adapter in `infrastructure/`, with the model name as a constant.
  Verify: the tests of 3.8 pass.
- [x] 3.10 [integration] Add a Chroma factory, on a temporary folder, to the suite of 1.6 (red), with Chroma-only tests:
  each version is a new collection, marked ready only when it is complete; versions older than the previous one are
  deleted after a swap (SR-03, SR-05). Verify: the Chroma cases fail and the in-memory ones still pass.
- [x] 3.11 Implement the Chroma `EventIndexStore` in `infrastructure/`. Verify: the suite of 1.6 passes for both
  stores.
- [x] 3.12 [integration] Write the Chroma restart tests (red): a new store on the same folder uses the newest ready
  collection of its embedding model and deletes unfinished ones; on an emptied folder, a refresh indexes the listed
  events again (Req The index is built at startup - Scenario: Index deleted); a store opened with another `model_id`
  sees none of the first model's entries, and after a refresh searches only the new collection (Req Embeddings of
  different models are never mixed - Scenario: Model key added to a development environment); 20 concurrent readers
  that search the current snapshot while a new version is written all succeed (Req A refresh does not interrupt
  recommendations - Scenario: Requests during a refresh, at store level). Verify: the tests fail.
- [x] 3.13 Implement the restart and model handling of 3.12 in the Chroma store. Verify: the tests of 3.12 pass.
- [x] 3.14 [integration] Write the health tests with Chroma (red), then wire Chroma at the volume path into the
  composition root: an empty index gives `200` with `database` `ok` (Req The health endpoint reports a healthy
  service - Scenario: Healthy recommendation service with an empty index); an unreadable folder gives `503` with
  `database` `unavailable` within 3 seconds and the process keeps running (Req The health endpoint reports an
  unreachable database - Scenario: Embedded index unreadable; SR-15). Verify: the tests fail before the wiring and pass
  after; the smoke test passes.
- [x] 3.15 [unit] Write the refresh task tests with a test clock (red): the task starts with the app without delaying
  startup or `/health`, and runs every 60 seconds; when the reader fails at the first start and recovers, the events
  are indexed at the next run, within 5 minutes (Req A failed refresh keeps the previous index - Scenario: Catalog
  unavailable at the first start); an event added to the reader is indexed at the next run (Req The index is refreshed
  periodically - Scenario: New event); without `GEMINI_API_KEY` the app uses `KeywordEmbeddingModel`, and with it the
  Gemini adapter (SR-09). Verify: the tests fail.
- [x] 3.16 Implement the background refresh task in the app's lifespan and wire the catalog reader and the embedding
  model chosen by the key. Verify: the tests of 3.15 pass; after `docker compose up --wait` and
  `tests/api/run.sh seed`, `GET /api/recommendation/recommendations` as the `CLIENT` test user lists seeded events
  within 2 minutes; coverage stays at 80 % or more.
## 4. Recommending (C, Wed 2026-12-09 to Thu 2026-12-10)

- [x] 4.1 [early] [unit] Write `tests/unit/test_recommend_events.py` with the in-memory index, `KeywordEmbeddingModel`,
  the order history and chat fakes (red) (Req A CLIENT gets a short list of recommended events - Scenarios: More than
  5 candidates; Fewer than 5 candidates. Req Recommendations are similar to the purchase history and the preference
  text - Scenarios: History only; Preference text only; History and preference text. Req Without history or preference
  text, the next events are recommended - Scenarios: No orders and no preference text; Bought events missing from the
  index. Req The preference text has at most 200 characters - Scenario: Blank text. Req Events no longer listed remain
  only as history - Scenario: Past event in the history). History is the average vector of the last 10 bought events
  found in the index, and with a preference text the results of both searches alternate (SR-10). Verify: the tests
  fail.
- [x] 4.2 [early] Implement the basis selection, the searches and the alternation in `RecommendEvents`. Verify: the
  tests of 4.1 pass.
- [x] 4.3 [early] [unit] Write the exclusion tests (red): with the test clock past the start of an indexed event and no
  refresh since, the event is not returned (Req Past and already bought events are never recommended - Scenario: Event
  that started after the last refresh); an event in the `CLIENT`'s orders is not returned (Scenario: Event already
  bought). Verify: the tests fail.
- [x] 4.4 [early] Implement the exclusions through `SearchCriteria`. Verify: the tests of 4.3 pass.
- [x] 4.5 [early] [unit] Write the explanation tests (red) (Req The chat model only explains retrieved events -
  Scenarios: Invented event; Event without an explanation; Instructions hidden in an event description. Req Models
  receive no personal data - Scenario: Request content sent to the models: no request recorded by the chat or the
  embedding fake contains the `sub`, an order identifier, a ticket code or the token). An explanation of more than 300
  characters is discarded, and the chat model receives the retrieved events, the preference text and the titles of at
  most 3 bought events (SR-11). Verify: the tests fail.
- [x] 4.6 [early] Implement the explanation request and the filtering of the answer. Verify: the tests of 4.5 pass.
- [x] 4.7 [early] [unit] Write the degraded mode tests, with short time limits injected (red) (Req Recommendations work
  without the chat model - Scenarios: Chat model error; Chat model timeout. Req Recommendations work when the
  preference text cannot be embedded - Scenarios: CLIENT with orders while both models are unavailable; CLIENT without
  orders while both models are unavailable. Req Recommendations work without sales - Scenarios: Sales stopped, with
  preference text; Sales stopped, without preference text). One more test uses the production limits, with the order
  history and both model fakes never answering, and asserts a result in less than 10 seconds (Req Recommendations are
  answered within 10 seconds - Scenario: Nothing responds). Verify: the tests fail.
- [x] 4.8 [early] Implement the time limits of the design with `asyncio.timeout`, without retries (SR-07). Verify: the
  tests of 4.7 pass.
- [x] 4.9 [early] [unit] Write the cache tests with a test clock (red) (Req Repeated requests reuse the cached result -
  Scenarios: Cache hit; New index version; Expired result; Two CLIENTs at the same time. Req Past and already bought
  events are never recommended - Scenario: Event bought after a cached result. Req Recommendations work without the
  chat model - Scenario: Chat model available again. Req Recommendations work when the preference text cannot be
  embedded - Scenario: Embedding already cached). Also: no result is stored when `sales` or the embedding failed; a
  cached result with an event that has started is discarded; keys, TTLs (30 minutes and 24 hours) and sizes (1000 and
  500 entries, least recently used out first) follow the design's cache table (SR-12). Verify: the tests fail.
- [x] 4.10 [early] Implement the `RecommendationCache` adapter in `infrastructure/` and use it in `RecommendEvents`.
  Verify: the tests of 4.9 pass.
- [x] 4.11 [early] [unit] Write the `sales` order history adapter tests with a simulated transport (red): it reads
  `GET http://sales:8000/orders` with `limit=100` until `total` and returns the event ids newest first; it sends the
  caller's `Authorization` header unchanged and the same `X-Correlation-ID` (Req Calls to other services carry the
  correlation id - Scenario: Request followed into sales, at adapter level; SR-01, SR-02), and no correlation header
  when the request had none; an error status, a connection error or a timeout raise `OrderHistoryUnavailable`; it
  follows no redirect and ignores proxy variables. Verify: the tests fail.
- [x] 4.12 [early] Implement the order history adapter in `infrastructure/`. Verify: the tests of 4.11 pass.
- [x] 4.13 [early] [unit] Write the Gemini chat adapter tests with a simulated transport (red): model
  `gemini-3.5-flash-lite`, asked for JSON that maps event ids to one sentence in Spanish; the key only in a header; a
  body with only event data, the preference text and bought titles (Req Models receive no personal data - Scenario:
  Request content sent to the models, chat side); an error status, a timeout or a malformed answer raise
  `ModelUnavailable`, and values that are not strings are dropped (SR-08). Verify: the tests fail.
- [x] 4.14 [early] Implement the Gemini chat adapter in `infrastructure/`, with the model name as a constant. Verify:
  the tests of 4.13 pass.
- [x] 4.15 [unit] Write the composition tests (red): without `GEMINI_API_KEY` the app uses `FakeChatModel` explaining
  every event, and with it the Gemini chat adapter; the route passes the `Caller` from 1.9 to `RecommendEvents`, which
  uses the `sales` adapter and the cache. Verify: the tests fail.
- [x] 4.16 Wire `RecommendEvents`, the order history adapter, the chat model and the cache into the composition root.
  Verify: the tests of 4.15 pass; after `tests/api/run.sh seed`, the `CLIENT` test user gets `basis` `HISTORY` through
  the gateway; the smoke test passes; coverage stays at 80 % or more.
## 5. Integration (A, Fri 2026-12-11)

- [x] 5.1 Write ADR-0012, `docs/adr/adr-0012-recomendaciones-semanticas.md`, with the
  `create-architectural-decision-record` skill: the embedded vector store as an exception to ADR-0004, the external
  model provider, and the index fed by the public catalog API instead of domain events (SR-03, SR-04, SR-08; D-26,
  D-27); add it to the index in `docs/adr/README.md`. Verify: the links of `design.md` to ADR-0012 resolve, and the ADR
  is in the index.
- [x] 5.2 [unit] Update the Vitest tests of `checkServiceHealth` and `App` (red) so the status page shows four
  services (Req The status page shows the health of every backend service - Scenarios: All services healthy; One
  service unhealthy; One service stopped). Verify: `docker compose run --rm frontend npx vitest run` fails.
- [x] 5.3 Add `recommendation` to `BACKEND_SERVICES` and a Spanish description to `SERVICE_DESCRIPTIONS`. Verify: the
  tests of 5.2 pass; `npx eslint .` and `npx tsc --noEmit` pass.
- [x] 5.4 [integration] Add to `tests/smoke/recommendation-checks.sh`: a `CLIENT` request through the gateway leaves a
  gateway, a `recommendation` and a `sales` line with the same correlation id (Req Calls to other services carry the
  correlation id - Scenario: Request followed into sales); the `catalog` lines of the index refresh have a `null`
  correlation id (Scenario: Index refresh). Verify: the smoke test passes locally and in CI.
- [x] 5.5 [bruno] Write `tests/api/recommendation/`, run after the seed: `CLIENT` gets `200` with at most 5 events and
  every field of the contract; `EVENT_OWNER` and `ADMIN` get `403` and a request without a token `401` (Req Only a
  CLIENT gets recommendations - all scenarios); 200 characters give `200` and 201 give `422` naming `preference_text`
  (Req The preference text has at most 200 characters - Scenarios: Text at the limit; Text over the limit); the
  `CLIENT` buys a recommended event, asks again and no longer gets it (Req Past and already bought events are never
  recommended - Scenario: Event bought after a cached result). Verify: `tests/api/run.sh seed` and
  `tests/api/run.sh recommendation` pass.
- [x] 5.6 [manual] Write `tests/smoke/measure-recommendation-latency.sh`, like `measure-catalog-latency.sh`, and run it:
  10 warm-up and 100 sequential equal requests as the `CLIENT` test user (Req Cached recommendations are answered
  quickly - Scenario: Cached latency measured on a development machine, 95th percentile at most 500 ms). Verify: the
  95th percentile and the machine are recorded in the team log.
- [x] 5.7 [manual] Write `tests/smoke/measure-sales-orders-latency.sh`, which gives a `CLIENT` 100 orders with fixed
  idempotency keys, and run it: 10 warm-up and 100 sequential `GET /api/sales/orders?limit=100` (Req The order list is
  answered quickly - Scenario: Latency measured on a development machine, 95th percentile at most 300 ms). Verify: the
  95th percentile and the machine are recorded in the team log.
- [x] 5.8 [manual] With 100 published events, delete the index volume, start the service and time how long the index
  takes to hold the 100 events after the service becomes healthy, counted inside the container, with the fakes and
  with a real key (Req The index is built at startup - Scenario: First start, within 2 minutes). Verify: both times
  are recorded in the team log.
- [x] 5.9 [manual] With a real `GEMINI_API_KEY` only in `.env`: after a restart the events are indexed again with the
  new model (Req Embeddings of different models are never mixed - Scenario: Model key added to a development
  environment); the `CLIENT` test user gets fitting Spanish explanations for `HISTORY`, `PREFERENCES` and
  `HISTORY_AND_PREFERENCES`; read the free-tier limits in AI Studio and confirm the batch size and the refresh interval
  (design, Open Questions). Verify: the results are recorded in the team log, without the key or any personal data.
  **Outcome (2026-12-14): the explanations did not meet the goal.** Fitting ones: 1 of 5 for `HISTORY` (the other 4 were
  `null`), 2 of 5 for `HISTORY_AND_PREFERENCES` (the other 3 said why the event does not fit) and 0 of 5 for
  `PREFERENCES` (the chat model exceeded its 4.5 s limit). As expected: the basis of every answer, the new index, the
  limits, and no key or personal data in the results. Issue #69 follows up on the explanations.
- [x] 5.10 Update `CONTRIBUTE.md` (Spanish), from A's notes and the parts B and C wrote in the descriptions of their
  pull requests: what `recommendation` does, that it runs with fakes when `GEMINI_API_KEY` is empty, its lint and test
  commands and how to delete its index volume (A); how to load the seed data, how often the index is refreshed, and that
  adding the key and restarting the service indexes every event again (B); what the service sends to Gemini, why the
  preference text must never hold personal data, and how it answers when the quota runs out (C). Verify: a member other
  than A follows it on a running system.
  **Outcome (2026-12-14):** Followed by the author (A), not by another member, because of the delivery deadline.
- [x] 5.11 Update `README.md` (Spanish): the Stage II row of the stage table, the row of `e2-semantic-recommendations`
  in the status table, the number of ADRs and of containers. Verify: reviewed in the pull request.
- [x] 5.12 Write the team log entry `docs/bitacora/2026-12-11-e2-semantic-recommendations.md` (Spanish): what was built,
  the measurements of 1.19 and 5.6 to 5.8, the manual check of 5.9, and who completed each part. Verify: the entry
  exists and follows the template of `docs/bitacora/README.md`.
- [ ] 5.13 Check the whole change: `openspec validate e2-semantic-recommendations --strict` passes, coverage of
  `domain` and `application` is at least 80 % in `recommendation` and `sales` (D-18), and every task above is checked.
  Verify: the command output and the coverage reports are in the pull request description.

## Workflow follow-up

- Archive the change only after `project-bootstrap` is archived, because it modifies two of its capabilities
  (proposal, Impact); run `openspec validate --all --strict` first.
- The archive summary states which member completed each part.
