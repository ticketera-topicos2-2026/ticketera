# Spec Delta

## MODIFIED Requirements

### Requirement: The health endpoint reports a healthy service

Each backend service SHALL answer `GET /health` with `200 OK` and a JSON body containing `status` set to `ok`,
`service` set to its name and `database` set to `ok` when it can reach its database, within 1 second.
In a service that stores only an embedded index, `database` SHALL report that index, even when it is empty.

#### Scenario: Healthy catalog service

- **WHEN** a client sends `GET /api/catalog/health` to the gateway while the `catalog` service can reach its
  database
- **THEN** the response is `200 OK` within 1 second with `status` `ok`, `service` `catalog` and `database` `ok`

#### Scenario: Healthy recommendation service with an empty index

- **WHEN** a client sends `GET /api/recommendation/health` to the gateway while the embedded index can be read and is
  empty
- **THEN** the response is `200 OK` within 1 second with `status` `ok`, `service` `recommendation` and `database` `ok`

#### Scenario: Other services and models unavailable

- **WHEN** the database container, `catalog` and `sales` are stopped, the chat and embedding models are unavailable, and
  a client sends `GET /api/recommendation/health` to the gateway
- **THEN** the response is `200 OK` with `database` `ok`

### Requirement: The health endpoint reports an unreachable database

When a backend service cannot reach its database, or cannot read its embedded index, it SHALL answer
`GET /health` with `503 Service Unavailable` and a JSON body containing `status` set to `unavailable` and
`database` set to `unavailable`, within 3 seconds.

#### Scenario: Database stopped

- **WHEN** the database container is stopped and a client sends `GET /api/sales/health` to the gateway
- **THEN** the response is `503 Service Unavailable` within 3 seconds with `status` `unavailable`, `service`
  `sales` and `database` `unavailable`

#### Scenario: Database available again

- **WHEN** the database container starts again after being stopped
- **THEN** the next `GET /health` of each backend service answers `200 OK` with `database` `ok`, without
  restarting the service

#### Scenario: Embedded index unreadable

- **WHEN** the embedded index of `recommendation` cannot be read and a client sends `GET /api/recommendation/health` to
  the gateway
- **THEN** the response is `503 Service Unavailable` within 3 seconds with `status` `unavailable`, `service`
  `recommendation` and `database` `unavailable`

### Requirement: The status page shows the health of every backend service

The frontend status page SHALL show each backend service (`catalog`, `sales`, `payments`, `recommendation`) as healthy
or unhealthy, based on its health response through the gateway.

#### Scenario: All services healthy

- **WHEN** a team member opens the status page and every backend service answers `200 OK`
- **THEN** the page shows `catalog`, `sales`, `payments` and `recommendation` as healthy

#### Scenario: One service unhealthy

- **WHEN** a team member opens the status page and the `sales` service answers `503 Service Unavailable`
- **THEN** the page shows `sales` as unhealthy and `catalog`, `payments` and `recommendation` as healthy

#### Scenario: One service stopped

- **WHEN** the `payments` service is stopped and the gateway answers `502 Bad Gateway` for its route
- **THEN** the page shows `payments` as unhealthy and `catalog`, `sales` and `recommendation` as healthy
