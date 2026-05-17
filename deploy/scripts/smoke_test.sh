#!/usr/bin/env bash
# Cognito-authenticated smoke against the deployed HttpApi.
#
# Subtask 20 gate: confirm the API is closed to anonymous requests and
# open to bearer-authenticated ones. Does NOT run the full pipeline
# (that's e2e_smoke.sh — ~$0.18); this script only validates the auth
# perimeter (~$0.00, just a free initiate-auth + two curls).
#
# Flow:
#   1. Idempotent admin-create-user (no-op if user already exists)
#   2. Idempotent admin-set-user-password (CONFIRMED, --permanent)
#   3. initiate-auth (USER_PASSWORD_AUTH) → fetch id_token
#   4. Anonymous POST /requests → expect 401
#   5. Authed POST /requests → expect 200 with request_id
#
# Required env:
#   FISHFLOW_SMOKE_USER  e.g. smoke+auth@fishflow.dev
#   FISHFLOW_SMOKE_PASS  e.g. SmokeTest123  (must satisfy pool policy:
#                        min 8 chars, upper + lower + digit)
#
# Stack-output env (resolved from `aws cloudformation describe-stacks`
# if not set explicitly):
#   FISHFLOW_USER_POOL_ID
#   FISHFLOW_USER_POOL_CLIENT_ID
#   FISHFLOW_API
#
# Region defaults to us-west-2.
set -euo pipefail

REGION="${AWS_REGION:-us-west-2}"
STACK="${FISHFLOW_STACK_NAME:-fishflow-dev}"

: "${FISHFLOW_SMOKE_USER:?set FISHFLOW_SMOKE_USER (e.g. smoke+auth@fishflow.dev)}"
: "${FISHFLOW_SMOKE_PASS:?set FISHFLOW_SMOKE_PASS (>=8 chars, upper+lower+digit)}"

_resolve_output() {
  local key="$1"
  aws cloudformation describe-stacks \
    --stack-name "$STACK" --region "$REGION" \
    --query "Stacks[0].Outputs[?OutputKey=='${key}'].OutputValue" \
    --output text
}

UPID="${FISHFLOW_USER_POOL_ID:-$(_resolve_output UserPoolId)}"
CLIENT_ID="${FISHFLOW_USER_POOL_CLIENT_ID:-$(_resolve_output UserPoolClientId)}"
API="${FISHFLOW_API:-$(_resolve_output HttpApiEndpoint)}"

echo "→ Resolved stack outputs:"
echo "    UserPoolId       = $UPID"
echo "    UserPoolClientId = $CLIENT_ID"
echo "    API              = $API"

# Idempotent user provisioning. admin-create-user returns a UsernameExistsException
# on a repeat call; suppress it so reruns are clean. The password set is
# always issued so a re-run normalizes the user back to a known state.
echo "→ Provisioning smoke user $FISHFLOW_SMOKE_USER (idempotent)"
if ! aws cognito-idp admin-create-user \
      --user-pool-id "$UPID" --region "$REGION" \
      --username "$FISHFLOW_SMOKE_USER" \
      --user-attributes "Name=email,Value=$FISHFLOW_SMOKE_USER" "Name=email_verified,Value=true" \
      --message-action SUPPRESS 2>/tmp/smoke_create_user.err; then
  if grep -q UsernameExistsException /tmp/smoke_create_user.err; then
    echo "    user exists, continuing"
  else
    cat /tmp/smoke_create_user.err >&2
    exit 1
  fi
fi

aws cognito-idp admin-set-user-password \
  --user-pool-id "$UPID" --region "$REGION" \
  --username "$FISHFLOW_SMOKE_USER" \
  --password "$FISHFLOW_SMOKE_PASS" --permanent >/dev/null

echo "→ initiate-auth USER_PASSWORD_AUTH"
auth_json=$(aws cognito-idp initiate-auth \
  --region "$REGION" \
  --client-id "$CLIENT_ID" \
  --auth-flow USER_PASSWORD_AUTH \
  --auth-parameters "USERNAME=$FISHFLOW_SMOKE_USER,PASSWORD=$FISHFLOW_SMOKE_PASS")
ID_TOKEN=$(echo "$auth_json" | jq -r .AuthenticationResult.IdToken)
[[ -n "$ID_TOKEN" && "$ID_TOKEN" != "null" ]] || {
  echo "initiate-auth returned no IdToken:" >&2
  echo "$auth_json" >&2
  exit 1
}
echo "    id_token obtained (length=${#ID_TOKEN})"

echo "→ Anonymous POST /requests (expect 401)"
anon_code=$(curl -sS -o /tmp/smoke_anon.json -w '%{http_code}' \
  -X POST "$API/requests" \
  -H 'content-type: application/json' \
  -d '{"species":"chinook","life_stage":"adult"}' || true)
echo "    HTTP $anon_code"
if [[ "$anon_code" != "401" ]]; then
  echo "FAIL: expected 401 for anonymous request, got $anon_code" >&2
  cat /tmp/smoke_anon.json >&2
  exit 2
fi

echo "→ Authed POST /requests (expect 202)"
# POST /requests returns 202 Accepted per deploy/api/contract.yaml:
# the handler reserves a request_id + issues presigned PUT URLs but the
# pipeline hasn't run yet, so 202 (not 200) is the correct status.
auth_code=$(curl -sS -o /tmp/smoke_authed.json -w '%{http_code}' \
  -X POST "$API/requests" \
  -H "authorization: Bearer $ID_TOKEN" \
  -H 'content-type: application/json' \
  -d '{"species":"chinook","life_stage":"adult"}' || true)
echo "    HTTP $auth_code"
if [[ "$auth_code" != "202" ]]; then
  echo "FAIL: expected 202 for authed request, got $auth_code" >&2
  cat /tmp/smoke_authed.json >&2
  exit 3
fi
jq . /tmp/smoke_authed.json

echo ""
echo "OK: Cognito auth perimeter green."
echo "   anonymous → 401"
echo "   authed    → 202 (request_id=$(jq -r .request_id /tmp/smoke_authed.json))"
