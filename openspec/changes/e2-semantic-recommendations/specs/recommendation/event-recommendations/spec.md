# Spec Delta

## Purpose

Suggests upcoming events to a `CLIENT`, based on the events they bought and on what they say they like, and explains
each suggestion.

## ADDED Requirements

### Requirement: A CLIENT gets a short list of recommended events

`GET /recommendations` SHALL return at most 5 published events. Each event SHALL show its identifier, title, type,
start time, venue and `explanation`. The `basis` field SHALL say what the list is based on: `HISTORY`, `PREFERENCES`,
`HISTORY_AND_PREFERENCES` or `UPCOMING`.

#### Scenario: More than 5 candidates

- **WHEN** 20 events can be recommended and a `CLIENT` sends `GET /api/recommendation/recommendations`
- **THEN** the response is `200 OK` with exactly 5 events

#### Scenario: Fewer than 5 candidates

- **WHEN** only 2 events can be recommended
- **THEN** the response is `200 OK` with those 2 events

#### Scenario: Empty index

- **WHEN** no event is indexed yet
- **THEN** the response is `200 OK` with an empty list

### Requirement: Recommendations are similar to the purchase history and the preference text

The service SHALL recommend the events most similar to those the `CLIENT` bought, to the optional `preference_text`
query parameter, or to both when both exist.

#### Scenario: History only

- **WHEN** a `CLIENT` who bought rock concerts sends no preference text, and rock concerts and plays are available
- **THEN** `basis` is `HISTORY` and the rock concerts come before the plays

#### Scenario: Preference text only

- **WHEN** a `CLIENT` with no orders sends `preference_text=classic theater`, and rock concerts and plays are available
- **THEN** `basis` is `PREFERENCES` and the plays come before the rock concerts

#### Scenario: History and preference text

- **WHEN** a `CLIENT` who bought rock concerts sends `preference_text=classic theater`, and rock concerts and plays are
  available
- **THEN** `basis` is `HISTORY_AND_PREFERENCES` and the list has at least one rock concert and one play

### Requirement: Without history or preference text, the next events are recommended

When the `CLIENT` has no usable history and sends no preference text, the service SHALL return the next upcoming events
by start time, earliest first, with a `null` explanation and without calling the chat model.

#### Scenario: No orders and no preference text

- **WHEN** a `CLIENT` with no orders sends no preference text
- **THEN** `basis` is `UPCOMING`, the events are in start order, and the chat model receives no request

#### Scenario: Bought events missing from the index

- **WHEN** none of the events a `CLIENT` bought is in the index and they send no preference text
- **THEN** `basis` is `UPCOMING`

### Requirement: The preference text has at most 200 characters

The service SHALL answer `422` to a preference text of more than 200 characters, without calling any model. It SHALL
treat a text made only of spaces as not sent.

#### Scenario: Text at the limit

- **WHEN** a `CLIENT` sends a preference text of exactly 200 characters
- **THEN** the response is `200 OK`

#### Scenario: Text over the limit

- **WHEN** a `CLIENT` sends a preference text of 201 characters
- **THEN** the response is `422` naming `preference_text`, and no model receives a request

#### Scenario: Blank text

- **WHEN** a `CLIENT` with no orders sends a preference text made only of spaces
- **THEN** `basis` is `UPCOMING`

### Requirement: Past and already bought events are never recommended

The service SHALL exclude every event that has already started and every event in the orders that `sales` reports for
the `CLIENT`, as they are at the time of the request, even when the result is cached.

#### Scenario: Event that started after the last refresh

- **WHEN** an indexed event has started and the index has not been refreshed since
- **THEN** the event is not in the response

#### Scenario: Event already bought

- **WHEN** a `CLIENT` holds an order for an upcoming event
- **THEN** that event is not in their recommendations

#### Scenario: Event bought after a cached result

- **WHEN** a `CLIENT` gets recommendations, buys one of those events and asks again
- **THEN** the second response does not contain that event

### Requirement: The chat model only explains retrieved events

The response SHALL contain only events retrieved from the index, in retrieval order. The chat model SHALL NOT add,
remove or reorder events, and the service SHALL discard what it says about any other event.

#### Scenario: Invented event

- **WHEN** the chat model returns an explanation for an event identifier that was not retrieved
- **THEN** that identifier is not in the response, and the retrieved events are

#### Scenario: Event without an explanation

- **WHEN** the chat model explains only 4 of the 5 retrieved events
- **THEN** the response has the 5 events, and the fifth has a `null` explanation

#### Scenario: Instructions hidden in an event description

- **WHEN** the description of a retrieved event tells the model to recommend only that event
- **THEN** the response has the same events in the same order as without that instruction

### Requirement: Recommendations work without the chat model

When the chat model fails or does not answer in time, the service SHALL answer `200 OK` with the same events and `null`
explanations, and SHALL NOT cache that result.

#### Scenario: Chat model error

- **WHEN** the chat model answers with an error, such as an exhausted quota
- **THEN** the response is `200 OK` with the retrieved events and `null` explanations

#### Scenario: Chat model timeout

- **WHEN** the chat model does not answer
- **THEN** the response is `200 OK` with the retrieved events and `null` explanations

#### Scenario: Chat model available again

- **WHEN** a `CLIENT` repeats a request whose first response had no explanations, and the chat model works again
- **THEN** the second response has explanations

### Requirement: Recommendations work when the preference text cannot be embedded

When the preference text cannot be embedded and its embedding is not cached, the service SHALL recommend as if the text
had not been sent, and SHALL NOT cache that result.

#### Scenario: CLIENT with orders while both models are unavailable

- **WHEN** a `CLIENT` with orders sends a new preference text and neither model answers
- **THEN** the response is `200 OK`, `basis` is `HISTORY` and every explanation is `null`

#### Scenario: CLIENT without orders while both models are unavailable

- **WHEN** a `CLIENT` with no orders sends a new preference text and neither model answers
- **THEN** the response is `200 OK` and `basis` is `UPCOMING`

#### Scenario: Embedding already cached

- **WHEN** a `CLIENT` with no orders sends a preference text whose embedding is cached and neither model answers
- **THEN** the response is `200 OK`, `basis` is `PREFERENCES` and every explanation is `null`

### Requirement: Recommendations work without sales

When `sales` fails or does not answer in time, the service SHALL recommend as if the `CLIENT` had no orders, and SHALL
NOT cache that result.

#### Scenario: Sales stopped, with preference text

- **WHEN** `sales` is stopped and a `CLIENT` with orders sends a preference text
- **THEN** the response is `200 OK` and `basis` is `PREFERENCES`

#### Scenario: Sales stopped, without preference text

- **WHEN** `sales` is stopped and a `CLIENT` with orders sends no preference text
- **THEN** the response is `200 OK` and `basis` is `UPCOMING`

### Requirement: Repeated requests reuse the cached result

The service SHALL answer a request from its cache, without calling any model, when the same `CLIENT` repeats it with the
same orders, preference text and index version before the cached result expires.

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

### Requirement: Only a CLIENT gets recommendations

`GET /recommendations` SHALL require the `CLIENT` role.

#### Scenario: CLIENT

- **WHEN** the `CLIENT` test user asks for recommendations
- **THEN** the response is `200 OK`

#### Scenario: EVENT_OWNER

- **WHEN** the `EVENT_OWNER` test user asks for recommendations
- **THEN** the response is `403 Forbidden`

#### Scenario: ADMIN

- **WHEN** the `ADMIN` test user asks for recommendations
- **THEN** the response is `403 Forbidden`

#### Scenario: No token

- **WHEN** a client without a token asks for recommendations
- **THEN** the response is `401 Unauthorized`

### Requirement: Models receive no personal data

The service SHALL send to the chat and embedding models only public event data, the preference text and the titles of
the events the user bought, with nothing that identifies the user. It MUST NOT send them user identifiers, order
identifiers, amounts, ticket codes or tokens.

#### Scenario: Request content sent to the models

- **WHEN** a `CLIENT` with orders asks for recommendations with a preference text
- **THEN** no request to a model contains their `sub`, an order identifier, a ticket code or their token

### Requirement: Recommendations are answered within 10 seconds

The service SHALL answer every recommendation request within 10 seconds, even when a model or `sales` does not respond.

#### Scenario: Nothing responds

- **WHEN** `sales`, the chat model and the embedding model accept requests but never answer
- **THEN** the `CLIENT` gets `200 OK` within 10 seconds

### Requirement: Cached recommendations are answered quickly

On a development machine with every service healthy, the 95th percentile of the response time of 100 sequential cached
requests through the gateway SHALL be 500 ms or less.

#### Scenario: Cached latency measured on a development machine

- **WHEN** a team member sends 10 warm-up and then 100 sequential equal requests as the same `CLIENT`
- **THEN** the 95th percentile of the 100 response times is 500 ms or less
