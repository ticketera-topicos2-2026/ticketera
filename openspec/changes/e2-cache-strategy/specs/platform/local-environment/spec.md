# Spec Delta

## MODIFIED Requirements

### Requirement: Containers wait for their dependencies to be healthy

A container SHALL start only after every container it depends on reports a healthy status. The only exception is a
cache that its service can work without: the service SHALL wait only for the cache container to start.

#### Scenario: Database not yet healthy

- **WHEN** the system starts and the database container is not yet healthy
- **THEN** the backend services and the identity service wait and start only after the database is healthy

#### Scenario: A dependency never becomes healthy

- **WHEN** a team member runs `docker compose up --wait` and the database never reaches a healthy state
- **THEN** the command fails and reports the database container as unhealthy

#### Scenario: The cache never becomes healthy

- **WHEN** a team member runs `docker compose up` and the `redis` container starts but never reaches a healthy state
- **THEN** every other container of the system starts and reaches a healthy state
