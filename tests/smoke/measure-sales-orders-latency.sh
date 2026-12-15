#!/usr/bin/env bash
# Measures the response time of the order list through the gateway (change e2-semantic-recommendations, task 5.7; Req
# sales/order-history: The order list is answered quickly).
#
# Usage: tests/smoke/measure-sales-orders-latency.sh       (with the system running: docker compose up -d --wait)
#
# Gives the CLIENT test user 100 orders, then sends 10 warm-up and 100 measured sequential requests of
# GET /api/sales/orders?limit=100 and prints the 50th and 95th percentiles. The spec asks for a p95 of 300 ms or less on
# a development machine; the result goes to the team log. Not a CI gate: shared runners are noisy.
#
# The orders are for one seat each of ev-latency-orders, an event that exists only in sales, whose inventory the ADMIN
# test user creates. Their idempotency keys are fixed, so a second run gets the same 100 orders and creates none.
# Nothing deletes them: from then on the CLIENT test user has more than 100 orders, and recommendation reads them in two
# pages.
#
# Exit status: 0 when the p95 is within the limit, 1 when it is not or a request fails, 2 when the gateway is stopped.
set -uo pipefail

readonly LIMIT_MS=300
readonly ORDERS=100
readonly EVENT_ID=ev-latency-orders

cd "$(dirname "${BASH_SOURCE[0]}")/../.." || exit 2
# shellcheck source=tests/smoke/latency-helpers.sh
source tests/smoke/latency-helpers.sh
base=$(gateway_url) || stop_without_gateway
folder=$(mktemp -d) || exit 2
trap 'rm -rf "$folder"' EXIT

# Prints the status of a POST request with a JSON body. Call ensure_token first.
# Usage: post_status <username> <path> <body> [curl arguments...]
post_status() {
  local username=$1 path=$2 body=$3
  shift 3
  curl_as "$username" -s -o /dev/null -w '%{http_code}' -X POST "$base$path" -H 'Content-Type: application/json' \
    -d "$body" "$@"
}

echo "Giving test-client $ORDERS orders..."
seats=""
for ((n = 1; n <= ORDERS; n++)); do
  seats+="${seats:+,}{\"seat_id\":\"SEAT-$n\",\"category\":\"GENERAL\",\"price_centavos\":100000}"
done
ensure_token "$base" test-admin
status=$(post_status test-admin "/api/sales/events/$EVENT_ID/inventory" "{\"seats\":[$seats]}")
# 409: a previous run created the inventory.
if [[ $status != 201 && $status != 409 ]]; then
  echo "the inventory of $EVENT_ID answered $status" >&2
  exit 1
fi
for ((n = 1; n <= ORDERS; n++)); do
  ensure_token "$base" test-client
  status=$(post_status test-client "/api/sales/events/$EVENT_ID/orders" "{\"seat_ids\":[\"SEAT-$n\"]}" \
    -H "Idempotency-Key: $(printf '5eed0000-0000-4000-a000-%012d' "$n")")
  if [[ $status != 201 ]]; then
    echo "order $n answered $status" >&2
    exit 1
  fi
done

measure_latency "$base" test-client "/api/sales/orders?limit=100" "$LIMIT_MS" "$folder"
result=$?
[[ -f $folder/expected ]] || exit 1
listed=$(grep -o '"order_id":' "$folder/expected" | wc -l)
if ((listed != ORDERS)); then
  echo "the list has $listed orders, expected $ORDERS" >&2
  exit 1
fi
exit "$result"
