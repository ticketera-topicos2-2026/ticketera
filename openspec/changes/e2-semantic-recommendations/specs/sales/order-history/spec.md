# Spec Delta

## Purpose

Lets a `CLIENT` list their own orders, so they and the services acting for them know which events they bought.

## ADDED Requirements

### Requirement: A CLIENT lists their own orders

`GET /orders` SHALL return the orders whose customer is the token's `sub`, most recent first. Each order SHALL show its
identifier, event identifier, status, total amount and currency, and SHALL NOT show its tickets.

#### Scenario: CLIENT with orders

- **WHEN** a `CLIENT` with 2 orders sends `GET /api/sales/orders`
- **THEN** the response is `200 OK` with those 2 orders, most recent first, and no ticket code

#### Scenario: CLIENT without orders

- **WHEN** a `CLIENT` with no orders sends `GET /api/sales/orders`
- **THEN** the response is `200 OK` with an empty list

#### Scenario: Order just created

- **WHEN** a `CLIENT` buys a ticket and lists their orders after the purchase is confirmed
- **THEN** the new order is in the list

### Requirement: The order list accepts no user parameter

`GET /orders` SHALL take the user only from the token and SHALL ignore any user sent in the query string, a header or
the body.

#### Scenario: Another user in the query string

- **WHEN** the `CLIENT` with `sub` `usr-10` sends `GET /api/sales/orders?customer_id=usr-20`
- **THEN** the response contains only orders of `usr-10`

#### Scenario: Two CLIENTs at the same time

- **WHEN** two `CLIENT` users list their orders at the same time
- **THEN** each one gets only their own orders

### Requirement: The order list is paginated

`GET /orders` SHALL accept `limit` (default 20, maximum 100) and `offset`, SHALL return the total number of orders, and
SHALL answer `422` to an invalid value.

#### Scenario: Second page

- **WHEN** a `CLIENT` with 25 orders lists them with `limit=20&offset=20`
- **THEN** the response contains the 5 oldest orders and a total of 25

#### Scenario: Limit over the maximum

- **WHEN** a `CLIENT` lists their orders with `limit=101`
- **THEN** the response is `422` naming `limit`

### Requirement: Only a CLIENT lists orders

`GET /orders` SHALL require the `CLIENT` role.

#### Scenario: EVENT_OWNER

- **WHEN** the `EVENT_OWNER` test user sends `GET /api/sales/orders`
- **THEN** the response is `403 Forbidden`

#### Scenario: ADMIN

- **WHEN** the `ADMIN` test user sends `GET /api/sales/orders`
- **THEN** the response is `403 Forbidden`

#### Scenario: No token

- **WHEN** a client without a token sends `GET /api/sales/orders`
- **THEN** the response is `401 Unauthorized`

### Requirement: The order list is answered quickly

On a development machine with every service healthy, the 95th percentile of the response time of 100 sequential
`GET /api/sales/orders?limit=100` requests through the gateway SHALL be 300 ms or less.

#### Scenario: Latency measured on a development machine

- **WHEN** a team member sends 10 warm-up and then 100 sequential requests as a `CLIENT` with 100 orders
- **THEN** the 95th percentile of the 100 response times is 300 ms or less
