# Spec Delta

## MODIFIED Requirements

### Requirement: Each service has its own logical database

The database container SHALL hold one logical database for each service that stores data: `catalog`, `sales`,
`payments` and the identity service. It SHALL hold none for a service that stores only an index it can rebuild from the
APIs of other services, such as `recommendation`.

#### Scenario: Databases after the first start

- **WHEN** the system starts for the first time
- **THEN** the database container holds one logical database for `catalog`, `sales`, `payments` and the
  identity service

#### Scenario: Service that stores only a rebuildable index

- **WHEN** the system starts for the first time
- **THEN** the database container holds no logical database and no role for `recommendation`
