# Spec Delta

## MODIFIED Requirements

### Requirement: Repeated requests reuse the cached result

The service SHALL answer a request from its cache, without calling any model, when the same `CLIENT` repeats it with the
same orders, preference text, embedding model and index version before the cached result expires.

#### Scenario: Cache hit

- **WHEN** a `CLIENT` sends the same request twice and nothing changed in between
- **THEN** both responses are equal, and no model receives a request for the second one

#### Scenario: New index version

- **WHEN** the index version changes between two equal requests of a `CLIENT`
- **THEN** the second response is computed again from the new index

#### Scenario: Expired result

- **WHEN** a `CLIENT` repeats a request after its cached result expired
- **THEN** the response is computed again

#### Scenario: Two CLIENTs at the same time

- **WHEN** two `CLIENT` users with different orders send the same preference text at the same time
- **THEN** each one gets recommendations based on their own orders

#### Scenario: Embedding model changed

- **WHEN** the embedding model changes between two equal requests of a `CLIENT`, and the index of the new model has the
  same version number as that of the previous one
- **THEN** the second response is computed again with the new model

## ADDED Requirements

### Requirement: Recommendations work without the cache

When the cache fails or does not answer in time, the service SHALL answer `200 OK` with the same recommendations as if
nothing were cached, and within the same 10 seconds as any other request.

#### Scenario: Cache stopped

- **WHEN** the cache is stopped and a `CLIENT` asks for recommendations
- **THEN** the response is `200 OK` with the events and explanations computed for that request

#### Scenario: Cache hung

- **WHEN** the cache accepts connections but never answers, and neither `sales` nor the models answer
- **THEN** the `CLIENT` gets `200 OK` within 10 seconds

### Requirement: Cached results survive a restart of the service

The service SHALL reuse, after it restarts, a result that it cached before, under the same conditions as without a
restart.

#### Scenario: Service restarted between two equal requests

- **WHEN** a `CLIENT` gets recommendations, the `recommendation` service restarts, and the `CLIENT` repeats the request
  before the cached result expires
- **THEN** both responses are equal, and no model receives a request for the second one

### Requirement: The cache stores no credentials or plain preference text

The service MUST NOT store in the cache, in a key or in a value, a token, an order, an amount, a ticket code or the
preference text that the `CLIENT` sent. An explanation is stored as the `CLIENT` received it, even when the chat model
mentions their preferences in it.

#### Scenario: Content of the cache after a request

- **WHEN** a `CLIENT` with orders gets recommendations with a preference text that no explanation mentions
- **THEN** no key or value in the cache contains their token, an order identifier, an amount, a ticket code or that text
