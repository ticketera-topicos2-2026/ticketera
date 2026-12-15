# shellcheck shell=bash
# Checks of the recommendation service through the gateway (change e2-semantic-recommendations, tasks 1.16 and 5.4;
# change e2-cache-strategy, task 1.6).
#
# Sourced by tests/smoke/smoke-test.sh after tests/smoke/request-log-checks.sh and tests/smoke/identity-checks.sh,
# whose helpers it uses (pass, fail, http_get, http_headers, last_response, run_python, api_test_token,
# get_with_token, expect_bearer_challenge, last_correlation_id, compose_log_lines_with, check_against_schema); main
# calls check_recommendation. This file defines only constants and functions.
#
# The health check of every backend service, the request log of recommendation and its route with log collection
# stopped are checked with the other services, in smoke-test.sh, request-log-checks.sh and log-collection-checks.sh.
# The CLIENT check asserts only the status: the body depends on the events in the index, which the indexer of task
# group 3 fills.
#
# The correlation checks read the log lines of the services. They print counts, correlation ids and log lines, which
# never hold a token (e1-request-log, RL-08).

readonly RECOMMENDATION_HEALTH_PATH="/api/recommendation/health"
readonly RECOMMENDATIONS_PATH="/api/recommendation/recommendations"
# How long the index refresh check waits for the catalog line of a refresh. The first refresh fails when catalog is
# still starting, and the next one comes 60 seconds later (design, Index Refresh).
readonly INDEX_REFRESH_WAIT_SECONDS=75
readonly FOLLOWED_INTO_SALES_CHECK="recommendation: the gateway, recommendation and sales lines of a CLIENT request share the correlation id"
readonly REFRESH_NULL_CHECK="recommendation: catalog logs the index refresh with a null correlation id"
readonly REFRESH_IDS_CHECK="recommendation: the index refresh sends no correlation id of its own"
readonly CACHE_HIT_CHECK="recommendation: a repeated request of the CLIENT test user is answered from redis"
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

# Checks the log lines of a service for one request: how many there are, that each one matches the schema and that
# each one records the status 200 and, for a service, the route. Prints the reason when they are not the expected
# ones, and nothing when they are.
# Usage: log_lines_problem <service> <correlation id> <schema path> <one|some> [route]
log_lines_problem() {
  local service=$1 id=$2 schema=$3 expected_count=$4 route=${5:-} lines count report line
  if ! lines=$(compose_log_lines_with "$service" "\"correlation_id\":\"$id\""); then
    printf 'no %s log line carries the correlation id %s within %s s' "$service" "$id" "$LOG_WAIT_SECONDS"
    return
  fi
  count=$(grep -c . <<< "$lines")
  if [[ $expected_count == one ]] && ((count != 1)); then
    printf '%s %s log lines carry the correlation id %s, expected 1' "$count" "$service" "$id"
    return
  fi
  if ! report=$(check_against_schema "$schema" <<< "$lines"); then
    printf 'a %s line does not match %s: %s' "$service" "$schema" "$report"
    return
  fi
  while IFS= read -r line; do
    if [[ $line != *'"status":200,'* || ( -n $route && $line != *"\"route\":\"$route\""* ) ]]; then
      printf 'a %s line does not record%s status 200: %s' "$service" "${route:+ route $route and}" "$line"
      return
    fi
  done <<< "$lines"
}

# Req recommendation/service-access: Calls to other services carry the correlation id - Scenario: Request followed
# into sales. The order history is read on every request, also when the result is cached, so sales always has a line;
# it has more than one when the CLIENT has more than 100 orders, because recommendation reads them in pages.
check_request_followed_into_sales() {
  local check="$FOLLOWED_INTO_SALES_CHECK" token id problem
  if ! token=$(api_test_token CLIENT); then
    fail "$check" "no access token of the CLIENT test user: $token"
    return
  fi
  http_headers GET "http://localhost:${gateway_port}${RECOMMENDATIONS_PATH}" --header @- \
    < <(printf 'Authorization: Bearer %s\n' "$token")
  id=$(last_correlation_id)
  if [[ $STATUS != 200 || ! $id =~ $CORRELATION_ID_PATTERN ]]; then
    fail "$check" "expected 200 with a correlation id from $RECOMMENDATIONS_PATH, $(last_response)"
    return
  fi
  problem=$(log_lines_problem gateway "$id" "$GATEWAY_LOG_SCHEMA" one)
  [[ -z $problem ]] && problem=$(log_lines_problem recommendation "$id" "$SERVICE_LOG_SCHEMA" one /recommendations)
  [[ -z $problem ]] && problem=$(log_lines_problem sales "$id" "$SERVICE_LOG_SCHEMA" some /orders)
  if [[ -z $problem ]]; then
    pass "$check"
  else
    fail "$check" "$problem"
  fi
}

# Prints the catalog lines of GET /events written since a moment, or nothing when there is none.
# Usage: catalog_event_list_lines <RFC 3339 timestamp>
catalog_event_list_lines() {
  docker compose logs --no-color --no-log-prefix --since "$1" catalog 2> /dev/null |
    grep --fixed-strings -- '"method":"GET","route":"/events",'
}

# Prints the different correlation ids of the log lines on standard input, sorted; a null one is not printed.
correlation_ids() {
  grep --only-matching --extended-regexp -- '"correlation_id":"[0-9a-f]{32}"' | cut -d '"' -f 4 | sort -u
}

# Req recommendation/service-access: Calls to other services carry the correlation id - Scenario: Index refresh. The
# refresh is the only caller that reaches catalog without the gateway, so a line of GET /events with an id that the
# gateway did not log is a refresh that sent an id of its own. Only the lines since the gateway container was created
# count: a container that is created again loses its older log, and its ids could not be compared.
check_index_refresh_correlation() {
  local check_null="$REFRESH_NULL_CHECK" check_ids="$REFRESH_IDS_CHECK"
  local gateway_id since="" attempt lines="" refresh_lines="" unknown_ids report
  gateway_id=$(docker compose ps --quiet gateway 2> /dev/null)
  [[ -n $gateway_id ]] && since=$(docker inspect --format '{{.Created}}' "$gateway_id" 2> /dev/null)
  if [[ -z $since ]]; then
    fail "$check_null" "the gateway container is not running"
    fail "$check_ids" "the gateway container is not running"
    return
  fi

  for ((attempt = 0; attempt <= INDEX_REFRESH_WAIT_SECONDS; attempt++)); do
    lines=$(catalog_event_list_lines "$since")
    refresh_lines=$(grep --fixed-strings -- '"correlation_id":null' <<< "$lines" | grep --fixed-strings -- '"status":200,')
    [[ -n $refresh_lines ]] && break
    ((attempt < INDEX_REFRESH_WAIT_SECONDS)) && sleep 1
  done
  if [[ -z $refresh_lines ]]; then
    fail "$check_null" "no catalog line of GET /events has status 200 and a null correlation id within $INDEX_REFRESH_WAIT_SECONDS s"
  elif ! report=$(check_against_schema "$SERVICE_LOG_SCHEMA" <<< "$refresh_lines"); then
    fail "$check_null" "a catalog line does not match $SERVICE_LOG_SCHEMA: $report"
  else
    pass "$check_null"
  fi

  if [[ -z $lines ]]; then
    fail "$check_ids" "catalog has no line of GET /events to compare with the gateway"
    return
  fi
  # The catalog lines were read first, and the gateway writes its line when the answer ends, so it gets the usual
  # wait for the last ones.
  for ((attempt = 0; attempt <= LOG_WAIT_SECONDS; attempt++)); do
    unknown_ids=$(comm -23 <(correlation_ids <<< "$lines") \
      <(docker compose logs --no-color --no-log-prefix gateway 2> /dev/null | correlation_ids))
    [[ -z $unknown_ids ]] && break
    ((attempt < LOG_WAIT_SECONDS)) && sleep 1
  done
  if [[ -z $unknown_ids ]]; then
    pass "$check_ids"
  else
    fail "$check_ids" "$(grep -c . <<< "$unknown_ids") ids of catalog lines of GET /events are in no gateway line, such as $(head -n 1 <<< "$unknown_ids")"
  fi
}

# Prints how many reads found their key since redis started, or the reason when the counter cannot be read. The shell
# inside the container expands the password, so it never reaches the host. redis-cli exits with 0 even when redis
# rejects the password, so the counter itself is checked.
redis_keyspace_hits() {
  local output hits
  output=$(docker compose exec -T redis sh -c 'REDISCLI_AUTH="$REDIS_PASSWORD" redis-cli INFO stats' < /dev/null 2>&1)
  hits=$(tr -d '\r' <<< "$output" | sed -n 's/^keyspace_hits://p')
  if [[ ! $hits =~ ^[0-9]+$ ]]; then
    printf 'keyspace_hits of redis could not be read: %s\n' "$(head -n 1 <<< "$output")"
    return 1
  fi
  printf '%s\n' "$hits"
}

# Req recommendation/event-recommendations: Repeated requests reuse the cached result - Scenario: Cache hit. Without a
# preference text a request reads only the result from the cache, so a hit cannot be an embedding. The first request
# makes sure that the result is cached, and only the second one is between the two readings of the counter, so a result
# cached by an earlier check does not count. It runs after the index refresh check, because a new index version between
# the two requests is a miss.
check_repeated_request_hits_the_cache() {
  local check="$CACHE_HIT_CHECK" url="http://localhost:${gateway_port}${RECOMMENDATIONS_PATH}"
  local token first_body hits_before hits_after
  if ! token=$(api_test_token CLIENT); then
    fail "$check" "no access token of the CLIENT test user: $token"
    return
  fi
  get_with_token "$url" "$token"
  if [[ $STATUS != 200 ]]; then
    fail "$check" "expected 200 from the first request to $RECOMMENDATIONS_PATH, $(last_response)"
    return
  fi
  first_body=$BODY
  if ! hits_before=$(redis_keyspace_hits); then
    fail "$check" "$hits_before"
    return
  fi
  get_with_token "$url" "$token"
  if ! hits_after=$(redis_keyspace_hits); then
    fail "$check" "$hits_after"
  elif [[ $STATUS != 200 ]]; then
    fail "$check" "expected 200 from the second request to $RECOMMENDATIONS_PATH, $(last_response)"
  elif [[ $BODY != "$first_body" ]]; then
    fail "$check" "the two responses of $RECOMMENDATIONS_PATH are different"
  elif ((hits_after <= hits_before)); then
    fail "$check" "keyspace_hits of redis stayed at $hits_before after the second request"
  else
    pass "$check"
  fi
}

check_recommendation() {
  local check
  if [[ -n $gateway_port_problem ]]; then
    for check in "recommendation: health through the gateway" "recommendation: recommendations without a token" \
      "recommendation: recommendations with the CLIENT test token" "$FOLLOWED_INTO_SALES_CHECK" "$REFRESH_NULL_CHECK" \
      "$REFRESH_IDS_CHECK" "$CACHE_HIT_CHECK"; do
      fail "$check" "$gateway_port_problem"
    done
    return
  fi
  check_recommendation_health
  check_recommendations_without_token
  check_recommendations_for_client
  check_request_followed_into_sales
  check_index_refresh_correlation
  check_repeated_request_hits_the_cache
}
