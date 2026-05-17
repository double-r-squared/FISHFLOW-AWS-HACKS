#!/usr/bin/env bash
# End-to-end paid smoke against the deployed HttpApi.
#
# Drives the full user-facing flow:
#   POST /requests  → request_id + presigned PUTs
#   PUT input.json (must precede sketch.stl per the trigger-order contract)
#   PUT sketch.stl  (triggers Router Lambda → ECS Fargate task)
#   GET /requests/<id>/result (poll every 10s until 200)
#   GET presigned URLs for report.pdf + assess.json
#
# Cost: ~$0.18 (Sonnet × 2: translate + assess). Fargate compute pennies.
# Total wall-clock: ~3-5 min (cold-pull-warm + pipeline + result-poll lag).
#
# Idempotent re-runs are fine; each call generates a fresh request_id.
set -euo pipefail

API="${FISHFLOW_API:-https://8o98116mze.execute-api.us-west-2.amazonaws.com/dev}"
FIXTURE_INPUT="${FISHFLOW_FIXTURE_INPUT:-dev/examples/byom_sketch_input.json}"
FIXTURE_STL="${FISHFLOW_FIXTURE_STL:-dev/meshes/vertical_slot_chamfered_pair_pool_by_hand/sketch-2.stl}"

for f in "$FIXTURE_INPUT" "$FIXTURE_STL"; do
  [[ -f "$f" ]] || { echo "ERROR: fixture missing: $f" >&2; exit 1; }
done

mkdir -p /tmp/e2e_smoke
RESERVE_BODY=/tmp/e2e_smoke/reserve.json
RESULT_BODY=/tmp/e2e_smoke/result.json
REPORT_PDF=/tmp/e2e_smoke/report.pdf
ASSESS_JSON=/tmp/e2e_smoke/assess.json
POLL_BODY=/tmp/e2e_smoke/poll.json

echo "→ POST $API/requests"
curl -fsS -X POST "$API/requests" \
  -H 'content-type: application/json' \
  -d '{"species":"chinook","life_stage":"adult"}' \
  -o "$RESERVE_BODY"
jq . "$RESERVE_BODY"

request_id=$(jq -r .request_id "$RESERVE_BODY")
stl_url=$(jq -r .stl_upload_url "$RESERVE_BODY")
json_url=$(jq -r .input_json_upload_url "$RESERVE_BODY")
[[ -n "$request_id" && "$request_id" != "null" ]] || { echo "no request_id" >&2; exit 1; }

echo "→ PUT input.json (must precede sketch.stl per trigger-order contract)"
# upload_url.py signs the presigned PUT URLs with
# `ContentType=application/octet-stream`, so the client MUST send a
# matching Content-Type or S3 returns 403 SignatureDoesNotMatch.
# (Earlier signed-WITHOUT-ContentType behavior required the inverse:
#  `-H 'content-type:'` to suppress. Whichever pattern is current,
#  the request Content-Type must match what was signed.)
curl -fsS -X PUT --data-binary @"$FIXTURE_INPUT" \
  -H 'content-type: application/octet-stream' "$json_url"

echo "→ PUT sketch.stl (triggers Router → Fargate)"
curl -fsS -X PUT --data-binary @"$FIXTURE_STL" \
  -H 'content-type: application/octet-stream' "$stl_url"

echo "→ Poll /requests/$request_id/result"
started=$(date +%s)
while true; do
  now=$(date +%s); elapsed=$((now - started))
  # cross-platform: write body to file, capture only http_code on stdout.
  code=$(curl -sS -o "$POLL_BODY" -w '%{http_code}' \
    "$API/requests/$request_id/result" || echo "000")
  echo "$(date '+%H:%M:%S') elapsed=${elapsed}s HTTP $code"
  case "$code" in
    200) cp "$POLL_BODY" "$RESULT_BODY"; break ;;
    409) ;;  # still running
    404) echo "404 unexpected this early: $(cat "$POLL_BODY")"; exit 1 ;;
    500) echo "PIPELINE FAILED: $(cat "$POLL_BODY")"; exit 1 ;;
    *)   echo "UNEXPECTED STATUS $code: $(cat "$POLL_BODY")"; exit 2 ;;
  esac
  [[ $elapsed -gt 480 ]] && { echo "TIMEOUT (8 min)" >&2; exit 3; }
  sleep 10
done

echo "→ Verdict summary + flag preservation"
jq '{verdict, confidence, scaffold_state,
     drivers_count: (.drivers | length),
     provisional_drivers: [.drivers[] | select(._provisional == true) | .rule]}' \
  "$RESULT_BODY"

echo "→ Download report.pdf + assess.json via presigned URLs"
report_url=$(jq -r .report_url "$RESULT_BODY")
assess_url=$(jq -r .assess_url "$RESULT_BODY")
curl -fsS "$report_url" -o "$REPORT_PDF"
curl -fsS "$assess_url" -o "$ASSESS_JSON"
ls -la "$REPORT_PDF" "$ASSESS_JSON"
file "$REPORT_PDF"

echo ""
echo "✓ End-to-end smoke green: request_id=$request_id"
echo "  artifacts: $REPORT_PDF $ASSESS_JSON $RESULT_BODY"
