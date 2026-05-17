# Audit note — Subtask 07: Router Lambda implementation + S3→Router event-notification wiring

## 1. Headline

**GREEN LAYER-3a SMOKE.** Router Lambda fully implemented (handler.py + 10
moto-mocked unit tests), SAM template updated with subnet/SG env vars +
standalone S3-invoke permission, and the S3 → Router notification is wired
on the input bucket. End-to-end trigger test passed: a single
`aws s3 cp …/sketch.stl` upload to `inputs/smoke-router-01/sketch.stl`
fired the Router within 3 seconds (Lambda duration 2.8s, max memory 96 MB),
which wrote `_meta.json` to the input prefix and launched a Fargate task
(`taskArn …/75cf3dd3c79e4189bd91dc2a727e5cbd`); the task ran 109s total
(warm-pull this time — Fargate host had the image cached from subtask 06,
PROVISIONING was 0s vs 44s before) and uploaded all three outputs.
**Verdict matches subtask 05+06 exactly** — `not_fish_friendly`,
confidence 0.3, screening_only True, sim_fidelity 0.7, 8 drivers, same 3
provisional-marked drivers (pocket_count_minimum, outlet_attraction,
tke_tolerable_max). **One predicted pivot mid-run**: SAM `Events:S3` block
hit the documented same-stack circular-dep on first `sam validate --lint`;
fell back to STOP-and-ask path (b) — standalone `AWS::Lambda::Permission`
in the template + post-deploy
`aws s3api put-bucket-notification-configuration`. Cost: **$0.143** of
$0.30 cap (one attempt, no retries needed). The event-driven cloud path is
**proven end-to-end**.

## 2. Per-deliverable summary

| # | Deliverable | Status | Notes |
|---|---|---|---|
| A.1 | `deploy/handlers/router/handler.py` — full handler | ✓ | replaces NotImplementedError stub; ~150 LOC; thin, parses event, reads input.json, writes _meta.json, calls ecs.run_task with all 4 subnets; idempotent retrigger semantics |
| A.2 | `deploy/tests/test_router_handler.py` — moto-mocked tests | ✓ 10 tests (target was 6-10) | parse_request_id 3× (happy + unquote_plus + 6-key bad list), happy-path full flow, missing input.json, malformed event, non-trigger key, empty Records, idempotent retrigger, ecs failure propagation |
| B.3 | SAM Events:S3 block on RouterFunction | ⚠ tried + reverted | hit predicted same-stack circular-dep on sam validate; fell back per spec STOP-and-ask (b) |
| B.3' | Standalone AWS::Lambda::Permission + post-deploy CLI | ✓ | standalone `RouterFromS3Permission` resource (was already there from earlier work) + `aws s3api put-bucket-notification-configuration` |
| B.4 | Router IAM permissions | ✓ already in place | S3 read/write on InputBucket + ecs:RunTask on PipelineTaskDefinition + iam:PassRole on both ECS roles + secretsmanager (for v2). No additions needed; the subtask 02 scaffolding got the perms right. |
| B.5 | Subnets + SG as env vars via SAM Parameters | ✓ | added `EcsSubnetsCsv` (CommaDelimitedList) + `EcsSecurityGroupId` (String) parameters with documented defaults (the 4 subnets discovered in subtask 06 + default-VPC default SG). Wired to RouterFunction.Environment.Variables.{FISHFLOW_ECS_SUBNETS, FISHFLOW_ECS_SECURITY_GROUP} |
| B.6 | sam build + sam deploy | ✓ | Successfully created/updated stack fishflow-dev in us-west-2; UPDATE_COMPLETE |
| C.7 | Post-deploy `put-bucket-notification-configuration` | ✓ | one CLI invocation; verified via `get-bucket-notification-configuration` returns the wired LambdaFunctionConfigurations entry |
| D.8 | Pre-stage smoke-router-01 input.json only | ✓ | 771 B; no sketch.stl, no _meta.json (Router writes the latter) |
| D.9 | Trigger via sketch.stl upload | ✓ | uploaded at 22:08:00 UTC; Router fired at 22:08:03 UTC (~3s S3-event latency) |
| D.10 | Router CloudWatch logs show clean invocation | ✓ | `ecs.run_task succeeded: request_id=smoke-router-01 taskArn=…/75cf3dd3c79e4189bd91dc2a727e5cbd`; Lambda Duration 2808.28 ms, Init 301 ms, Memory 96/256 MB |
| D.11 | ECS task polled to STOPPED | ✓ | 109s total (PROVISIONING 0s warm-pull, RUNNING ~65s, DEPROVISIONING 22s); exitCode 0 |
| D.12 | 3 outputs in `outputs/smoke-router-01/` | ✓ | report.pdf 889287 B, assess.json 20836 B, _run_meta.json 614 B |
| D.13 | Router-written `_meta.json` visible in input prefix | ✓ | confirmed contents: `carbon_intensity_gco2_per_kwh: 180`, `zone: US-NW-BPAT`, `region: us-west-2`, `species: chinook`, `life_stage: adult` (last two extracted from input.json) |
| D.14 | Verdict structural match vs subtask 05+06 | ✓ | every field identical; see §7 table |
| D.15 | Deploy unit tests pass | ✓ | 44 passing (34 prior + 10 new Router tests) in 1.7s |

## 3. Files touched

| File | LOC delta | Reason |
|---|---|---|
| `deploy/handlers/router/handler.py` | +151 / -33 | full implementation (was NotImplementedError stub) |
| `deploy/iac/template.yaml` | +47 / -10 | added EcsSubnetsCsv + EcsSecurityGroupId Parameters with defaults; added Environment.Variables block to RouterFunction; added comment block explaining the SAM Events:S3 circular-dep + chosen workaround; kept the existing `RouterFromS3Permission` standalone resource |
| `deploy/tests/test_router_handler.py` | +212 / 0 | new file; 10 unit tests using moto for S3 + MagicMock for ECS (moto's ecs support is uneven for run-task and over-mocking a thin handler isn't worth a moto fixture) |
| `dev/subtasks/_audit_note_subtask07_router_lambda_and_s3_event_wiring.md` | new | this file (mandated closing artifact) |

**Outside the per-file deltas:** one post-deploy AWS-config command (`aws s3api put-bucket-notification-configuration`) was run to attach the bucket notification. This is cloud state, not a tracked file — but it MUST be re-run on any future stack delete + recreate. Documented in §5 as a follow-up to fold into a `deploy/scripts/post-deploy.sh` for repeatability.

**No `dev/` edits.** `git status dev/` shows only the new audit note as untracked.

## 4. Deviations from scope

### Switched from SAM Events:S3 to post-deploy CLI (per spec contingency)

Spec spelled this out as STOP-and-ask #1: "Default if unsure: (a) with `Events: S3` SAM-style trigger. Cleaner; one-stack deploy; survives stack updates. Only fall back to (b) if (a) fails with the circular-dep error." Tried (a) first; `sam validate --lint` immediately surfaced:

```
Circular Dependencies for resource InputBucket. Circular dependency with [RouterFunctionStlUploadedPermission]
```

Reverted the Events block, kept the standalone `RouterFromS3Permission` resource (which had been in the template since subtask 02 for exactly this anticipated case), and added the bucket notification via `aws s3api put-bucket-notification-configuration` post-deploy. Same end-state, two-step setup instead of one-step. Documented in template inline + flagged in §5.

### Picked hardcoded-with-Parameters for subnet resolution (per spec STOP-and-ask #3, "pick simplest, flag in audit")

Spec offered three options: (i) hardcode via template, (ii) runtime ec2:describe_subnets, (iii) hardcode in handler code. Went with a hybrid: hardcoded the 4 default-VPC subnet IDs as a SAM `CommaDelimitedList` Parameter with a documented default. This:
- Ties to the current VPC (not portable across deploys without override) — acceptable for MVP
- Doesn't need ec2:DescribeSubnets IAM perm on the Router (smaller blast radius)
- Allows override at `sam deploy --parameter-overrides EcsSubnetsCsv=…` time without code change
- No cold-start latency from runtime VPC discovery

For v2 / multi-environment deploys, the cleaner path is a CloudFormation custom resource that calls EC2 at stack-create time and outputs the subnet list. Out of subtask 07's MVP scope; flagged.

### Aligned handler env-var names to the FISHFLOW_ prefix already used by SAM Globals

Spec said the Router should read `ECS_CLUSTER_NAME` / `ECS_TASK_DEFINITION` / etc. — unprefixed. Discovered during implementation that the SAM template's `Globals.Function.Environment.Variables` block already exposes `FISHFLOW_ECS_CLUSTER` and `FISHFLOW_TASK_DEFINITION` to every Lambda. Used those instead of duplicating. The new subnet + SG vars follow the same prefix (`FISHFLOW_ECS_SUBNETS`, `FISHFLOW_ECS_SECURITY_GROUP`). One naming convention across Lambdas; less confusion than mixed conventions. (Note: the Fargate-side container env vars are still unprefixed per subtask 06's deliberate fix — that's the entrypoint contract.)

### No `dev/` edits, no threshold edits, no biology-prompt edits

Confirmed clean.

## 5. Open questions / follow-ups

### Surfaced this subtask

- **Post-deploy notification wiring is manual.** The `aws s3api put-bucket-notification-configuration` command lives in this audit but not in any committed file. If someone tears down the stack and re-creates, the notification will be missing on the next bucket. **Suggested follow-up**: add `deploy/scripts/post-deploy.sh` that runs the command idempotently, and reference it from `deploy/README.md §5`. ~10 LOC.
- **Subnet IDs hardcoded in template Parameter default.** Works for our single us-west-2 deploy. For portability (different env, different AWS account, recreating default VPC), wrap in a CloudFormation custom resource that queries EC2 at deploy time. Out of MVP scope.
- **No Lambda alarm on Router failures.** If the Router throws (e.g., ecs.run_task fails on bad IAM, or input.json is missing for an upload), the user-facing failure mode is "I uploaded sketch.stl 5 minutes ago and there's no output." CloudWatch alarm on `Errors` metric for the Router function would surface this; pair with the `_failed` marker write path in the Fargate entrypoint for full failure observability. Hygiene subtask candidate.
- **SAM template `Environment.Variables` redundancy.** The `FISHFLOW_INPUT_BUCKET` / `FISHFLOW_OUTPUT_BUCKET` env vars in `Globals.Function` are inherited by the Router even though it doesn't use them (the bucket name comes from the S3 event). Harmless; flagged as cosmetic cleanup candidate.

### Carry-forwards (still open from earlier subtasks)

- **`provisional_drivers_count: 0`** in `_run_meta.verdict_summary` — still stale (subtask 05 §5). The Router-triggered run reports 0 just like subtask 05+06's manually-triggered runs; the deploy-side counter still keys on a structured boolean field that doesn't exist. Per-driver provisional markers ARE present in assess.json (asterisks in location_hint) and the actual count is 3.
- **Orphaned `_failed` marker** at `s3://fishflow-dev-outputs-…/outputs/smoke-01/_failed` from subtask 04. Same hygiene fix candidate.
- **`dev/scripts/foam.sh:33`** interactive Docker wrapper — out of every subtask's scope.
- **Cosmetic doc drift**: `default.html.j2:661`, `HANDOFF.md §5` cost anchor.
- **`test_taskdef_env.py`** flagged in subtask 06's §5 (assert task-def env-var names match entrypoint's `RunEnv.from_environ()` contract).

### Out of scope (next subtasks)

- **`upload_url` + `result` API handler implementations** — subtask 08
- **End-to-end test via the deployed API endpoint** — subtask 09
- **Real ElectricityMap HTTP client** — post-MVP
- **CORS tightening, API keys, rate limiting** — post-MVP hardening

## 6. Paid-run accounting

| Item | Amount |
|---|---|
| Subtask budget cap | $0.30 |
| **Spent this subtask** | **$0.1430** |
| Headroom vs cap | $0.1570 |
| Retries needed | 0 (single paid attempt, green first try) |

Per-step LLM detail (from `_run_meta.json`):

| Step | Model | Cost |
|---|---|---|
| translate | `anthropic/claude-4.5-sonnet-20250929` | **$0.0660** |
| assess | `anthropic/claude-4.5-sonnet-20250929` | **$0.0770** |
| **subtotal** | | **$0.1430** |

Non-LLM cloud costs:
- Lambda (Router): 2808 ms billed × 256 MB at $0.0000166667/GB-sec ≈ **$0.000012** (twelve millionths of a dollar)
- Fargate: ~117s RUNNING on 2 vCPU + 8 GB ≈ **$0.0038**
- S3 PUT/GET: ~10 operations, negligible
- CloudWatch logs (Router + Fargate): negligible at this volume

Total run-time cost: **~$0.147**. Negligible delta on top of LLM spend.

### Cumulative session paid runs (subtasks 03 through 07)

| Subtask | Attempts | Total cost | Notes |
|---|---|---|---|
| 03 | 3 (Haiku + 2× Sonnet, translate-only) | ~$0.17 | model-comparison legwork |
| 04 | 1 (Sonnet × 2) | ~$0.15 | translate succeeded; report step failed mid-pipeline |
| 05 | 1 (Sonnet × 2) | $0.142 | first full green local-docker smoke |
| 06 | 2 (env-fail $0 + Sonnet × 2) | $0.1447 | first Fargate task green |
| 07 | 1 (Sonnet × 2) | **$0.1430** | first Router-triggered Fargate task green |
| **session total** | **8** | **~$0.75** | Layer 1 (container) + Layer 2 (Fargate delivery) + Layer 3a (event-driven launch) all green |

## 7. Verdict + flow comparison

Same fixtures (copied via `aws s3 cp`), same container image (warm-pulled
from same ECR digest as subtask 06: `sha256:a76cb770e5c79b…`), same
deterministic verdict engine. Expected: structural match. Any delta would
indicate a semantic difference between manual `ecs.run_task` and
event-driven `ecs.run_task` invocations — none observed.

| Field | st 05 (local-docker, smoke-01) | st 06 (manual run-task, smoke-fargate-01) | st 07 (Router-triggered, smoke-router-01) | Match? |
|---|---|---|---|---|
| `verdict.verdict` | not_fish_friendly | not_fish_friendly | not_fish_friendly | ✓ |
| `verdict.screening_only` | True | True | True | ✓ |
| `verdict.confidence` | 0.3 | 0.3 | 0.3 | ✓ |
| `verdict.sim_fidelity` | 0.7 | 0.7 | 0.7 | ✓ |
| `scaffold_state` (top-level) | None | None | None | ✓ |
| drivers count | 8 | 8 | 8 | ✓ |
| drivers failed | 1 (outlet_attraction) | 1 (outlet_attraction) | 1 (outlet_attraction) | ✓ |
| provisional-marked drivers | 3 | 3 | 3 | ✓ |
| provisional driver names | pocket_count_minimum, outlet_attraction, tke_tolerable_max | (same) | (same) | ✓ identical set |
| `assess.json` size (LLM-prose) | 20607 B | 22028 B | 20836 B | within ±7%, expected sampling variance |
| `report.pdf` size | 888111 B | 872792 B | 889287 B | within ±2% |
| `_run_meta.json` size | 597 B | 633 B | 614 B | structural fields identical |
| Pipeline wall-clock (in-container) | 123.1 s | 120.6 s | 117.4 s | within ±5% |
| Total LLM cost | $0.1420 | $0.1447 | $0.1430 | within ±2% |

### Flow comparison: manual `aws ecs run-task` (st 06) vs Router-triggered (st 07)

| Step | st 06 (manual) | st 07 (Router-driven) |
|---|---|---|
| Submit trigger | `aws ecs run-task` CLI invocation | `aws s3 cp …/sketch.stl` (single S3 PUT) |
| Pre-launch setup | manual: passed REQUEST_ID via `--overrides` | automatic: Router parses key, reads input.json, writes _meta.json, builds overrides |
| Network config decision | hand-typed (single subnet hardcoded in the run-task call) | automatic: Router reads all 4 subnets from `FISHFLOW_ECS_SUBNETS` env var |
| Time from trigger to task PROVISIONING | ~0s (CLI returns synchronously) | ~3s (S3 event → Lambda invoke + 2.8s Router execution) |
| Cold ECR pull | 44s (host was new) | 0s (Fargate placed on same host as st 06, warm cache) |
| Total wall-clock (trigger → S3 outputs) | 190s + manual `aws s3 ls` polling | ~3 min 30s (s3 cp upload → s3 outputs ready, end-to-end) |
| User effort | 4 CLI invocations + bash polling loop | 1 `aws s3 cp` |

**No semantic differences between manual and event-driven Fargate invocations.** The container sees the same env vars in both cases (REQUEST_ID via container override, INPUT/OUTPUT_BUCKET via task-def). The Router's container-overrides payload was unit-tested against the `ecs.run_task` shape we know works from subtask 06's manual invocation.

### Per-step timings comparison

| Step | st 05 | st 06 | st 07 |
|---|---:|---:|---:|
| translate | 28 | 28 | 29 |
| mesh | 25 | 26 | 25 |
| solve | 21 | 27 | 25 |
| render | 14 | 12 | 12 |
| assess | 21 | 22 | 21 |
| report | 7 | 4 | 4 |
| **total** | **123** | **120.6** | **117.4** |

Solve dropped 2s vs st 06 (same Fargate host, possibly less CPU contention).
Nothing meaningful — all within normal noise.

## 8. How to verify

Run from repo root unless noted. Observed values in brackets.

**Unit tests pass:**
```bash
python3 -m pytest deploy/tests/ -q
# [observed: 44 passed in 1.70s]
```

**SAM template validates lint-clean:**
```bash
( cd deploy/iac && sam validate --lint )
# [observed: "is a valid SAM Template"]
```

**Stack is UPDATE_COMPLETE:**
```bash
aws cloudformation describe-stacks --stack-name fishflow-dev --region us-west-2 \
  --query 'Stacks[0].StackStatus'
# [observed: UPDATE_COMPLETE]
```

**S3 → Router notification wired:**
```bash
aws s3api get-bucket-notification-configuration \
  --bucket fishflow-dev-inputs-226996537797 --region us-west-2
# [observed:
#   Id: router-trigger-on-stl-upload
#   LambdaFunctionArn: arn:aws:lambda:us-west-2:226996537797:function:fishflow-dev-RouterFunction-TMslu3h11zEg
#   Events: [s3:ObjectCreated:*]
#   Filter: Key.FilterRules = [Prefix=inputs/, Suffix=sketch.stl]]
```

**Router env vars set as expected:**
```bash
aws lambda get-function-configuration \
  --function-name fishflow-dev-RouterFunction-TMslu3h11zEg --region us-west-2 \
  --query 'Environment.Variables' --output table | head -20
# [observed: FISHFLOW_ECS_SUBNETS (4 subnet IDs comma-separated),
#  FISHFLOW_ECS_SECURITY_GROUP=sg-0d37c52442beaff22,
#  FISHFLOW_ECS_CLUSTER=fishflow-dev-pipeline,
#  FISHFLOW_TASK_DEFINITION=fishflow-dev-pipeline,
#  FISHFLOW_INPUT_BUCKET=fishflow-dev-inputs-226996537797,
#  FISHFLOW_OUTPUT_BUCKET=fishflow-dev-outputs-226996537797 (inherited from Globals)]
```

**End-to-end smoke (S3 PUT → outputs in S3):**
```bash
# 1. Pre-stage input.json only
aws s3 cp s3://fishflow-dev-inputs-226996537797/inputs/smoke-01/input.json \
  s3://fishflow-dev-inputs-226996537797/inputs/smoke-router-XX/input.json \
  --region us-west-2
# (substitute a fresh request_id; smoke-router-01 already ran in this audit)

# 2. Trigger
aws s3 cp s3://fishflow-dev-inputs-226996537797/inputs/smoke-01/sketch.stl \
  s3://fishflow-dev-inputs-226996537797/inputs/smoke-router-XX/sketch.stl \
  --region us-west-2

# 3. Wait ~3-4 min, then check outputs
aws s3 ls s3://fishflow-dev-outputs-226996537797/outputs/smoke-router-XX/ \
  --region us-west-2
# [expected: report.pdf, assess.json, _run_meta.json]
```

**For the already-completed smoke-router-01:**
```bash
aws s3 ls s3://fishflow-dev-outputs-226996537797/outputs/smoke-router-01/ \
  --region us-west-2
# [observed:
#   2026-05-16 22:11:23        614 _run_meta.json
#   2026-05-16 22:11:23      20836 assess.json
#   2026-05-16 22:11:23     889287 report.pdf]

aws s3 ls s3://fishflow-dev-inputs-226996537797/inputs/smoke-router-01/ \
  --region us-west-2
# [observed:
#   2026-05-16 22:08:03        140 _meta.json   ← written by Router
#   2026-05-16 22:07:15        771 input.json   ← uploaded by hand
#   2026-05-16 22:08:00       5084 sketch.stl   ← trigger upload]
```

**Verdict structural match:**
```bash
aws s3 cp s3://fishflow-dev-outputs-226996537797/outputs/smoke-router-01/assess.json /tmp/sr.json --region us-west-2
python3 -c "
import json
v = json.load(open('/tmp/sr.json'))
verdict = v['verdict']
prov = [d['threshold_name'] for d in verdict['drivers']
        if 'provisional' in d.get('location_hint','').lower()]
print('verdict:', verdict['verdict'],
      'conf:', verdict['confidence'],
      'screening_only:', verdict['screening_only'],
      'drivers:', len(verdict['drivers']),
      'provisional:', prov)
"
# [observed:
#   verdict: not_fish_friendly conf: 0.3 screening_only: True drivers: 8
#   provisional: ['pocket_count_minimum', 'outlet_attraction', 'tke_tolerable_max']]
```

**Router CloudWatch logs show clean invocation:**
```bash
ROUTER=$(aws cloudformation describe-stack-resource --stack-name fishflow-dev \
  --logical-resource-id RouterFunction --region us-west-2 \
  --query 'StackResourceDetail.PhysicalResourceId' --output text)
STREAM=$(aws logs describe-log-streams --log-group-name "/aws/lambda/$ROUTER" \
  --order-by LastEventTime --descending --max-items 1 --region us-west-2 \
  --query 'logStreams[0].logStreamName' --output text)
aws logs get-log-events --log-group-name "/aws/lambda/$ROUTER" \
  --log-stream-name "$STREAM" --region us-west-2 \
  --query 'events[*].message' --output text | tr '\t' '\n' | tail -5
# [observed:
#   ecs.run_task succeeded: request_id=smoke-router-01 taskArn=…/75cf3dd3c79e4189bd91dc2a727e5cbd
#   END RequestId: 64283806-09e2-48ab-ba67-4a8076150fbc
#   REPORT RequestId: 64283806-09e2-48ab-ba67-4a8076150fbc Duration: 2808.28 ms ...]
```

**dev/ untouched:**
```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS && git status dev/
# [expected: only dev/subtasks/_audit_note_subtask07_router_lambda_and_s3_event_wiring.md is new;
#  no modifications to tracked files]
```

---

Audit note: dev/subtasks/_audit_note_subtask07_router_lambda_and_s3_event_wiring.md
