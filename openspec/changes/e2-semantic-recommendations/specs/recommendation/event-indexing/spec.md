# Spec Delta

## Purpose

Keeps a semantic index of the published events up to date from the public catalog, so recommendations can find events
by meaning.

## ADDED Requirements

### Requirement: The index is built at startup

At startup, the service SHALL index every event that the public catalog lists. With 100 listed events, it SHALL finish
within 2 minutes of becoming healthy, while `catalog` and the embedding model are available.

#### Scenario: First start

- **WHEN** the service starts with an empty index and the catalog lists 100 events
- **THEN** the 100 events are indexed within 2 minutes of the service becoming healthy

#### Scenario: Catalog with several pages

- **WHEN** the catalog lists 150 events, more than fit in one page
- **THEN** the 150 events are indexed

#### Scenario: Index deleted

- **WHEN** the stored index is deleted and the service starts again
- **THEN** the events that the catalog lists are indexed again

### Requirement: Only public events are indexed

The service SHALL read events only from the public catalog API, without a token.

#### Scenario: Draft

- **WHEN** an `EVENT_OWNER` has a draft and the index is refreshed
- **THEN** the draft is not in the index

### Requirement: The index is refreshed periodically

The service SHALL apply every change in the public catalog to the index within 5 minutes, while `catalog` and the
embedding model are available.

#### Scenario: New event

- **WHEN** an `EVENT_OWNER` publishes an event
- **THEN** the event can be recommended within 5 minutes

#### Scenario: Changed event

- **WHEN** the catalog lists an indexed event with different data
- **THEN** recommendations use the new data within 5 minutes

#### Scenario: Unchanged events

- **WHEN** the index is refreshed and no event changed
- **THEN** the embedding model receives no request

### Requirement: Events no longer listed remain only as history

When an indexed event is no longer listed by the catalog, the service SHALL stop recommending it and SHALL keep using it
as history for the `CLIENT` users who bought it.

#### Scenario: Event no longer listed

- **WHEN** an indexed event is no longer listed and the index is refreshed
- **THEN** the event is not recommended to anyone

#### Scenario: Past event in the history

- **WHEN** a `CLIENT` bought only a concert that has already taken place and the index has been refreshed since
- **THEN** their recommendations have `basis` `HISTORY` and do not contain that concert

### Requirement: A failed refresh keeps the previous index

When `catalog` cannot be read completely, the service SHALL keep the previous index unchanged and try again at the next
refresh.

#### Scenario: Catalog unavailable

- **WHEN** `catalog` is stopped during a refresh
- **THEN** recommendations keep using the previous index

#### Scenario: Catalog fails halfway

- **WHEN** `catalog` answers the first page of events and fails on the second one
- **THEN** the index does not change, and no event is treated as no longer listed

#### Scenario: Catalog unavailable at the first start

- **WHEN** the service starts with an empty index while `catalog` is stopped, and `catalog` starts later
- **THEN** the service starts healthy, and the events are indexed within 5 minutes of `catalog` becoming healthy

### Requirement: Events that cannot be embedded are retried

When the embedding model fails for an event, the service SHALL keep the previous entry of that event, if any, and try
again at the next refresh.

#### Scenario: Embedding model quota exhausted

- **WHEN** the embedding model fails after 60 of 100 new events
- **THEN** the 60 events can be recommended, and the other 40 are tried again at the next refresh

### Requirement: The index has a version

The index SHALL have a version that changes when a refresh adds, changes or stops listing an event, and that stays the
same otherwise. Cached recommendations depend on it.

#### Scenario: Refresh with changes

- **WHEN** a refresh adds an event to the index
- **THEN** the index version changes

#### Scenario: Refresh without changes

- **WHEN** a refresh finds no change in the catalog
- **THEN** the index version stays the same

### Requirement: A refresh does not interrupt recommendations

The service SHALL keep answering recommendation requests while it refreshes the index.

#### Scenario: Requests during a refresh

- **WHEN** 20 `CLIENT` users ask for recommendations while the index is being refreshed
- **THEN** the 20 responses are `200 OK`

### Requirement: Embeddings of different models are never mixed

When the embedding model changes, the service SHALL index the listed events again with the new model, and SHALL compare
only embeddings of the same model.

#### Scenario: Model key added to a development environment

- **WHEN** a team member adds a model key to an environment that ran without one, and restarts the service
- **THEN** the listed events are indexed again, and recommendations use only the new embeddings
