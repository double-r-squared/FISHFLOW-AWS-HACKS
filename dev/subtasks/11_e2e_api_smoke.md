# Subtask 11 — End-to-end paid smoke via the deployed API

- **Role:** AWS agent
- **Estimated cost:** $0.20 cap (one full pipeline ~$0.15-0.20 with Sonnet on both ends + ~$0.005 Fargate compute + negligible Lambda/S3).
- **Estimated effort:** 30-45 min (script + paid run + audit).

## Goal

Drive the complete pipeline end-to-end through the deployed HttpApi —
exactly the path a real user (or the frontend from subtask 09) will take.
This is the **closing-the-loop** subtask: every prior layer (container,
ECR + Fargate, S3 → Router, API handlers) has been individually validated;
this subtask proves they compose. Acceptance: a single
`POST /requests` + two presigned PUTs + polling sequence produces the
same `not_fish_friendly` verdict in `outputs/smoke-e2e-api-01/` that
subtasks 05+06+07 produced via lower-layer triggers.

After this subtask lands, **the demo is fully deliverable from the API
alone** — frontend or curl, no SSH, no `aws s3 cp` shortcuts.

## Hard constraints (DO NOT VIOLATE)

- **Strictly `deploy/`.** No `dev/` edits, no `frontend/` edits.
- **Paid budget cap $0.20.** One full pipeline = ~$0.15-0.20. STOP and
  surface if a retry would exceed.
- **Use `smoke-e2e-api-01` as the request_id** (driven by `POST /requests`
  generating it via UUID — so you don't pick this directly; the API does).
  Just use the request_id the API returns. Keeps the test trail distinct
  from smoke-01/smoke-fargate-01/smoke-router-01.
- **Honor the contract** at `deploy/api/contract.yaml` end-to-end. Each
  step in the curl sequence must match a documented response shape; flag
  any drift before proceeding.
- **Preserve `_provisional` + `scaffold_state`** end-to-end through the
  result-endpoint's response. Verify the 3 expected provisional-marked
  drivers (pocket_count_minimum, outlet_attraction, tke_tolerable_max)
  surface in the final API response.
- **No infrastructure changes.** SAM stack stays unchanged unless a real
  config gap surfaces (in which case STOP and document like subtask 06+07
  did with their env-var + IAM fixes).

## STOP-and-ask triggers

- **`POST /requests` succeeds but a presigned PUT fails** (CORS, signature
  mismatch, S3 permission gap). Surface the specific failure — these are
  config bugs, not retry candidates.
- **`/result` returns 200 but the response shape doesn't match `contract.yaml`**.
  Don't paper over drift; surface for review.
- **Router or Fargate fails for a NEW reason not surfaced in subtasks 07
  (Router) or 06 (Fargate).** New errors mean a deployment-driven semantic
  difference — STOP and surface.
- **Polling exceeds 8 minutes total wall-clock** without reaching 200 or
  500. This would indicate a stuck task; check ECS console + CloudWatch
  logs and surface what you find.

## Files to read before starting

- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/HANDOFF.md` — esp. §3, §9
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/knowledge/agents/aws/aws.md` — your role primer
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/api/contract.yaml` — the contract you exercise
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/subtasks/_audit_note_subtask08_api_handlers.md` — esp. §7 (API conformance check) and §8 (live-API verify commands)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/subtasks/_audit_note_subtask07_router_lambda_and_s3_event_wiring.md` — esp. §7 (Router-triggered flow comparison)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/subtasks/_audit_note_subtask05_migration_sweep_and_green_smoke.md` — §7 (the verdict shape this e2e run should reproduce)

Verify each path. STOP on any miss.

## Concrete deliverables

### Group A — Driver script

1. **Write `deploy/scripts/e2e_smoke.sh`** — driver script for the full flow:
   ```bash
   #!/usr/bin/env bash
   # End-to-end smoke against the deployed HttpApi. Costs ~$0.18 (Sonnet
   # translate + Sonnet assess). Hard-codes the canonical fixture pair.
   set -euo pipefail

   API="${FISHFLOW_API:-https://8o98116mze.execute-api.us-west-2.amazonaws.com/dev}"
   FIXTURE_INPUT="dev/examples/byom_sketch_input.json"
   FIXTURE_STL="dev/meshes/vertical_slot_chamfered_pair_pool_by_hand/sketch-2.stl"

   echo "→ POST $API/requests"
   reserve=$(curl -fsS -X POST "$API/requests" \
     -H 'content-type: application/json' \
     -d '{"species":"chinook","life_stage":"adult"}')
   echo "$reserve" | jq .

   request_id=$(jq -r .request_id <<<"$reserve")
   stl_url=$(jq -r .stl_upload_url <<<"$reserve")
   json_url=$(jq -r .input_json_upload_url <<<"$reserve")

   echo "→ PUT input.json (must precede stl)"
   curl -fsS -X PUT --data-binary @"$FIXTURE_INPUT" \
     -H 'content-type: application/json' "$json_url"

   echo "→ PUT sketch.stl (triggers Router → Fargate)"
   curl -fsS -X PUT --data-binary @"$FIXTURE_STL" "$stl_url"

   echo "→ Poll /requests/$request_id/result"
   started=$(date +%s)
   while true; do
     now=$(date +%s); elapsed=$((now - started))
     resp=$(curl -fsS -w '\n%{http_code}' "$API/requests/$request_id/result" || true)
     code=$(tail -1 <<<"$resp")
     body=$(head -n -1 <<<"$resp")
     echo "$(date '+%H:%M:%S') elapsed=${elapsed}s HTTP $code"
     case "$code" in
       200) echo "$body" > /tmp/e2e_result.json; break ;;
       409) ;;  # still running
       500) echo "PIPELINE FAILED: $body"; exit 1 ;;
       *)   echo "UNEXPECTED STATUS $code: $body"; exit 2 ;;
     esac
     [[ $elapsed -gt 480 ]] && { echo "TIMEOUT (8 min)"; exit 3; }
     sleep 10
   done

   echo "→ Verdict + drivers + flag preservation"
   jq '{verdict: .verdict, confidence: .confidence, scaffold_state: .scaffold_state,
        drivers_count: (.drivers | length),
        provisional_drivers: [.drivers[] | select(._provisional == true) | .rule]}' \
     /tmp/e2e_result.json

   echo "→ Download report.pdf + assess.json via presigned URLs"
   report_url=$(jq -r .report_url /tmp/e2e_result.json)
   assess_url=$(jq -r .assess_url /tmp/e2e_result.json)
   curl -fsS "$report_url" -o /tmp/e2e_report.pdf
   curl -fsS "$assess_url" -o /tmp/e2e_assess.json
   ls -la /tmp/e2e_report.pdf /tmp/e2e_assess.json
   file /tmp/e2e_report.pdf

   echo "✓ End-to-end smoke green: request_id=$request_id"
   ```
   Mark executable: `chmod +x deploy/scripts/e2e_smoke.sh`.

### Group B — Run the smoke

2. **Execute the script** with the live deployed API. Capture stdout for the
   audit's §7 evidence section.

3. **Verify verdict matches subtasks 05/06/07** byte-for-byte structurally
   (same fixtures + same deterministic verdict engine + same container
   image). Any drift here means a cloud-vs-cloud delivery-path semantic
   difference — surface, don't dismiss.

### Group C — Sanity checks

4. **Verify the request_id ended up in S3 prefixes:**
   ```bash
   aws s3 ls s3://fishflow-dev-inputs-226996537797/inputs/$REQUEST_ID/ --region us-west-2
   # expected: _meta.json (Router-written), input.json, sketch.stl
   aws s3 ls s3://fishflow-dev-outputs-226996537797/outputs/$REQUEST_ID/ --region us-west-2
   # expected: report.pdf, assess.json, _run_meta.json
   ```

5. **Verify no orphaned `_failed` marker:**
   ```bash
   aws s3 ls s3://fishflow-dev-outputs-226996537797/outputs/$REQUEST_ID/_failed --region us-west-2 \
     2>&1 | grep -q 'NoSuchKey\|nothing to list' && echo '✓ no _failed marker'
   ```
   This validates subtask 10's clear_failure_marker fix on the success path.

6. **Verify `provisional_drivers_count` in `_run_meta.json` is non-zero:**
   ```bash
   aws s3 cp s3://fishflow-dev-outputs-226996537797/outputs/$REQUEST_ID/_run_meta.json - --region us-west-2 \
     | jq .verdict_summary.provisional_drivers_count
   # expected: 3 (was 0 before subtask 10's fix; this is the first run
   #           after the fix landed)
   ```

7. **Verify CloudWatch logs** show Router invocation + Fargate task lifecycle:
   ```bash
   ROUTER=$(aws cloudformation describe-stack-resource --stack-name fishflow-dev \
     --logical-resource-id RouterFunction --region us-west-2 \
     --query 'StackResourceDetail.PhysicalResourceId' --output text)
   aws logs describe-log-streams --log-group-name "/aws/lambda/$ROUTER" \
     --order-by LastEventTime --descending --max-items 1 --region us-west-2 \
     --query 'logStreams[0].logStreamName' --output text
   # (then get-log-events on that stream — confirm ecs.run_task succeeded line)
   ```

## Tests

No new unit tests. This subtask IS the integration test.

## Acceptance gate

```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS

# 1. Script exists + executable
[[ -x deploy/scripts/e2e_smoke.sh ]] && echo "OK"

# 2. End-to-end smoke runs green
deploy/scripts/e2e_smoke.sh
# expected: ✓ End-to-end smoke green: request_id=<uuid>
# expected: report.pdf + assess.json downloaded to /tmp/

# 3. Verdict matches subtask 05/06/07 structurally
jq '.verdict.verdict, .verdict.confidence, (.verdict.drivers | length)' /tmp/e2e_assess.json
# expected: "not_fish_friendly", 0.3, 8

# 4. 3 provisional-marked drivers via location_hint asterisk
jq '[.verdict.drivers[] | select(.location_hint | test("provisional"; "i"))] | length' /tmp/e2e_assess.json
# expected: 3

# 5. _run_meta.json's provisional counter now reports 3 (subtask 10's fix)
aws s3 cp s3://fishflow-dev-outputs-226996537797/outputs/<request_id>/_run_meta.json - --region us-west-2 \
  | jq .verdict_summary.provisional_drivers_count
# expected: 3

# 6. PDF is a real PDF
file /tmp/e2e_report.pdf
# expected: "PDF document, version 1.7"

# 7. deploy unit tests still pass
python3 -m pytest deploy/tests/ -q
# expected: 72 passing (no regressions)
```

## Out of scope (next subtasks)

- **S3 + CloudFront frontend hosting** — subtask 12 (parallel to this one)
- **Real ElectricityMap HTTP client** — post-MVP
- **CORS tightening to FE domain** — post-MVP, paired with subtask 12's FE-domain rollout
- **Auth, rate limiting, API keys** — post-MVP
- **PlatformVersion pinning for Fargate** — post-MVP (subtask 06 §5 carry-forward)
- **CloudWatch alarms on Router/API errors** — post-MVP (subtask 07 §5 carry-forward)

## Closing report

Write audit note at `dev/subtasks/_audit_note_subtask11_e2e_api_smoke.md`.

Required sections:

1. **Headline** — e2e green status, request_id captured, total wall-clock,
   verdict label.
2. **Per-deliverable summary** — table.
3. **Files touched** — paths + LOC delta. Expected: `deploy/scripts/e2e_smoke.sh`
   only; no other code changes.
4. **Deviations from scope** — anything outside the spec (esp. any AWS-config
   gaps surfaced + fixed).
5. **Open questions / follow-ups** — concretely named.
6. **Paid-run accounting** — actual $ spent vs $0.20 cap. Cumulative session
   running total (subtasks 03 + 04 + 05 + 06 + 07 + 11).
7. **Verdict + flow comparison** — table comparing this e2e run vs subtasks
   05/06/07. Structural fields should match exactly. Wall-clock breakdown
   (API → Router → Fargate cold-pull → pipeline → output upload → result-poll
   200) at second-level granularity.
8. **How to verify** — acceptance-gate block with observed output.

Final line of run: print
`Audit note: dev/subtasks/_audit_note_subtask11_e2e_api_smoke.md`.
