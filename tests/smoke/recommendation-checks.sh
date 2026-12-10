# shellcheck shell=bash
# Checks of the recommendation service through the gateway (change e2-semantic-recommendations, task 1.16).
#
# Sourced by tests/smoke/smoke-test.sh after tests/smoke/identity-checks.sh, whose helpers it uses (pass, fail,
# http_get, http_headers, last_response, run_python, api_test_token, get_with_token, expect_bearer_challenge); main
# calls check_recommendation. This file defines only constants and functions.
#
# The health check of every backend service, the request log of recommendation and its route with log collection
# stopped are checked with the other services, in smoke-test.sh, request-log-checks.sh and log-collection-checks.sh.
# The CLIENT check asserts only the status: the body depends on the events in the index, which the indexer of task
# group 3 fills.

readonly RECOMMENDATION_HEALTH_PATH="/api/recommendation/health"
readonly RECOMMENDATIONS_PATH="/api/recommendation/recommendations"
# Reads the health document on standard input; exits with the reason when it is not the one of a healthy
# recommendation service, and prints nothing when it is (see run_python).
readonly RECOMMENDATION_HEALTH_PROGRAM='
import json, sys

expected = {"status": "ok", "service": "recommendation", "database": "ok"}
try:
    document = json.load(sys.stdin)
except ValueError:
    sys.exit("it is not JSON")
if not isinstance(document, dict):
    sys.exit("it is not a JSON object")
wrong = [f"{name} is {document.get(name)!r}, expected {value!r}" for name, value in expected.items()
         if document.get(name) != value]
if wrong:
    sys.exit("; ".join(wrong))
'

# Req platform/service-health: The health endpoint reports a healthy service - Scenario: Healthy recommendation
# service with an empty index (through the gateway; the 1-second limit is not checked, as for the other services)
check_recommendation_health() {
  local check="recommendation: GET $RECOMMENDATION_HEALTH_PATH answers 200 with status ok, service recommendation and database ok"
  local problem
  http_get "http://localhost:${gateway_port}${RECOMMENDATION_HEALTH_PATH}"
  if [[ $STATUS != 200 ]]; then
    fail "$check" "expected 200 from $RECOMMENDATION_HEALTH_PATH, $(last_response)"
  elif ! problem=$(run_python "$RECOMMENDATION_HEALTH_PROGRAM" <<< "$BODY"); then
    fail "$check" "the body of $RECOMMENDATION_HEALTH_PATH is not the expected one: $problem"
  else
    pass "$check"
  fi
}

# Req recommendation/event-recommendations: Only a CLIENT gets recommendations - Scenario: No token (through the
# gateway, whose access check answers it)
check_recommendations_without_token() {
  local check="recommendation: GET $RECOMMENDATIONS_PATH without a token answers 401 with a Bearer challenge"
  http_headers GET "http://localhost:${gateway_port}${RECOMMENDATIONS_PATH}"
  expect_bearer_challenge "$check" "GET $RECOMMENDATIONS_PATH without a token"
}

# Req recommendation/event-recommendations: Only a CLIENT gets recommendations - Scenario: CLIENT (through the
# gateway). The token reaches curl on its standard input (get_with_token).
check_recommendations_for_client() {
  local check="recommendation: GET $RECOMMENDATIONS_PATH with the CLIENT test token answers 200" token
  if ! token=$(api_test_token CLIENT); then
    fail "$check" "no access token of the CLIENT test user: $token"
    return
  fi
  get_with_token "http://localhost:${gateway_port}${RECOMMENDATIONS_PATH}" "$token"
  if [[ $STATUS == 200 ]]; then
    pass "$check"
  else
    fail "$check" "expected 200 from $RECOMMENDATIONS_PATH, $(last_response)"
  fi
}

check_recommendation() {
  local check
  if [[ -n $gateway_port_problem ]]; then
    for check in "recommendation: health through the gateway" "recommendation: recommendations without a token" \
      "recommendation: recommendations with the CLIENT test token"; do
      fail "$check" "$gateway_port_problem"
    done
    return
  fi
  check_recommendation_health
  check_recommendations_without_token
  check_recommendations_for_client
}
