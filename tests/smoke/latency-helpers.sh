# shellcheck shell=bash
# Helpers of the latency measurements that need a token (change e2-semantic-recommendations, tasks 5.6 and 5.7).
#
# Sourced by measure-recommendation-latency.sh and measure-sales-orders-latency.sh, which run from the repository root
# with the system started. This file defines only constants and functions, plus the variables that hold the tokens.
#
# Test tokens (e1-identity-access, IA-11, IA-18): real access tokens from the ticketera-api-tests client, with the
# password grant. A password comes from the environment of the identity service in "docker compose config" and reaches
# curl on its standard input; a token reaches curl in a header file, so neither is on a command line. A token lasts
# 60 s, so a new one is requested when less than 15 s are left. No message holds a password or a token.

readonly WARM_UP=10
readonly MEASURED=100
readonly TOKEN_MARGIN_SECONDS=15
readonly PYTHON_IMAGE="python:3.13-alpine@sha256:1e1f6334529d1fb26a2ef619d7cffb30a7c7d7cc1cc7338ebee283a58d1aeaca"

declare -A password_variables=([test-client]=TEST_USER_CLIENT_PASSWORD [test-admin]=TEST_USER_ADMIN_PASSWORD)
declare -A tokens=()
declare -A tokens_renew_at=()

# Prints the address of the gateway on the local machine, from GATEWAY_PORT or from the running container; fails when
# the gateway is not running.
gateway_url() {
  local port=${GATEWAY_PORT:-}
  [[ -n $port ]] || port=$(docker compose port gateway 8080 2> /dev/null | sed -n 's/.*:\([0-9]*\)$/\1/p')
  [[ $port =~ ^[0-9]+$ ]] && printf 'http://localhost:%s\n' "$port"
}

stop_without_gateway() {
  echo "the gateway is not running: start the system with docker compose up -d --wait" >&2
  exit 2
}

# Prints the value of an environment variable of the identity service in the Compose configuration, read in the pinned
# Python container; fails when it is not set.
identity_environment_value() {
  docker compose config --format json 2> /dev/null | docker run --rm -i --network none "$PYTHON_IMAGE" python -I -c '
import json, sys
try:
    services = json.load(sys.stdin).get("services", {})
except ValueError:
    sys.exit(1)
value = ((services.get("identity") or {}).get("environment") or {}).get(sys.argv[1])
if not value:
    sys.exit(1)
print(value)' "$1"
}

stop_without_token() {
  echo "no access token for $1: $2" >&2
  exit 1
}

# Makes sure there is a token of a test user with at least TOKEN_MARGIN_SECONDS left. Run it in the main shell, before
# curl_as: a token requested inside a command substitution would be lost.
# Usage: ensure_token <base url> <username>
ensure_token() {
  local base=$1 username=$2 variable=${password_variables[$2]} password response expires_in
  (($(date +%s) < ${tokens_renew_at[$username]:-0})) && return
  password=$(identity_environment_value "$variable") ||
    stop_without_token "$username" "$variable is not set for the identity service in docker compose config"
  response=$(printf '%s' "$password" | curl -sf --data-urlencode grant_type=password \
    --data-urlencode client_id=ticketera-api-tests --data-urlencode "username=$username" \
    --data-urlencode password@- --data-urlencode scope=openid \
    "$base/auth/realms/ticketera/protocol/openid-connect/token") ||
    stop_without_token "$username" "the token request failed"
  tokens[$username]=$(sed -n 's/.*"access_token":"\([^"]*\)".*/\1/p' <<< "$response")
  expires_in=$(sed -n 's/.*"expires_in":\([0-9]*\).*/\1/p' <<< "$response")
  [[ -n ${tokens[$username]} && -n $expires_in ]] ||
    stop_without_token "$username" "the token response has no access token"
  tokens_renew_at[$username]=$(($(date +%s) + expires_in - TOKEN_MARGIN_SECONDS))
}

# Sends a request with the token of a test user. The other arguments go to curl. Call ensure_token first.
# Usage: curl_as <username> <curl arguments...>
curl_as() {
  local username=$1
  shift
  curl --header @<(printf 'Authorization: Bearer %s\n' "${tokens[$username]}") "$@"
}

# Sends WARM_UP and then MEASURED sequential equal requests as a test user and prints the 50th and 95th percentiles and
# the slowest time of the measured ones. Every response must be 200 and equal to the last one of the warm-up: a
# different one means that the data changed during the measurement. The times include a new connection per request.
# Leaves that response in <folder>/expected. Returns 0 when the 95th percentile is within the limit, 1 when it is not or
# a response is not the expected one.
# Usage: measure_latency <base url> <username> <path> <limit in ms> <folder for the responses>
measure_latency() {
  local base=$1 username=$2 path=$3 limit_ms=$4 folder=$5 n status seconds
  local -a times=()
  for ((n = 1 - WARM_UP; n <= MEASURED; n++)); do
    ensure_token "$base" "$username"
    read -r status seconds < <(curl_as "$username" -s -o "$folder/response" \
      -w '%{http_code} %{time_total}\n' "$base$path")
    if [[ $status != 200 ]]; then
      echo "request $n of $path answered $status" >&2
      return 1
    fi
    if ((n <= 0)); then
      mv "$folder/response" "$folder/expected"
    elif ! cmp -s "$folder/response" "$folder/expected"; then
      echo "request $n of $path got a different response: the data changed, so measure again" >&2
      return 1
    else
      times+=("$seconds")
    fi
  done
  printf '%s\n' "${times[@]}" | LC_ALL=C sort -n | LC_ALL=C awk -v path="$path" -v limit="$limit_ms" '
    { value[NR] = $1 * 1000 }
    END {
      p95 = value[int(NR * 0.95 + 0.5)]
      printf "GET %s, %d requests: p50 %.1f ms, p95 %.1f ms, max %.1f ms (p95 limit %d ms)\n",
        path, NR, value[int(NR * 0.50 + 0.5)], p95, value[NR], limit
      exit (p95 > limit)
    }'
}
