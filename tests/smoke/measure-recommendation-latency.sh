#!/usr/bin/env bash
# Measures the response time of cached recommendations through the gateway (change e2-semantic-recommendations, task
# 5.6; Req recommendation/event-recommendations: Cached recommendations are answered quickly).
#
# Usage: tests/smoke/measure-recommendation-latency.sh       (with the system running and the seed loaded)
#
# Sends 10 warm-up and 100 measured sequential equal requests of GET /api/recommendation/recommendations as the CLIENT
# test user, without a preference text, and prints the 50th and 95th percentiles. The spec asks for a p95 of 500 ms or
# less on a development machine; the result goes to the team log. Not a CI gate: shared runners are noisy.
#
# The warm-up leaves the result in the cache for 30 minutes. The script cannot see the cache, so it checks that every
# response is equal and that the list is based on the purchase history: the service asks the chat model for that basis,
# and does not cache a result whose explanations failed.
#
# Exit status: 0 when the p95 is within the limit, 1 when it is not or a request fails, 2 when the gateway is stopped.
set -uo pipefail

readonly LIMIT_MS=500

cd "$(dirname "${BASH_SOURCE[0]}")/../.." || exit 2
# shellcheck source=tests/smoke/latency-helpers.sh
source tests/smoke/latency-helpers.sh
base=$(gateway_url) || stop_without_gateway
folder=$(mktemp -d) || exit 2
trap 'rm -rf "$folder"' EXIT

measure_latency "$base" test-client /api/recommendation/recommendations "$LIMIT_MS" "$folder"
result=$?
[[ -f $folder/expected ]] || exit 1
if ! grep -q '"basis":"HISTORY"' "$folder/expected"; then
  echo "the list is not based on the purchase history: run tests/api/run.sh seed, wait 60 s and measure again" >&2
  exit 1
fi
if ! grep -q '"explanation":"' "$folder/expected"; then
  echo "no event has an explanation: the chat model failed, so the result was not cached" >&2
  exit 1
fi
exit "$result"
