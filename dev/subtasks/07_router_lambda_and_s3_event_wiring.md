# Subtask 07 — Router Lambda implementation + S3→Router event-notification wiring

- **Role:** AWS agent
- **Estimated cost:** $0.30 cap (one ~$0.18 full pipeline + ~$0.05 retry headroom + negligible Lambda/Fargate compute).
- **Estimated effort:** 60-90 minutes (Lambda implementation + SAM template edits + sam build/deploy + S3 notification wiring + one paid smoke).

## Goal

Implement `deploy/handlers/router/handler.py` so it parses an S3
ObjectCreated event for an uploaded `sketch.stl`, reads the sibling
`input.json` for species/life_stage telemetry, writes a `_meta.json`
sidecar carrying carbon-intensity + region, and launches an ECS Fargate
task via `ecs.run_task` (subtask 06's manual procedure, now automated).
Wire the S3 → Router event notification on the input bucket so an upload
of `inputs/<request_id>/sketch.stl` triggers the Router automatically.
Acceptance: `aws s3 cp` a fresh sketch.stl under `inputs/smoke-router-01/`,
~3-5 minutes later all three outputs (`report.pdf`, `assess.json`,
`_run_meta.json`) appear in `outputs/smoke-router-01/`, structural verdict
matches subtask 05+06.

This closes **Layer 3a** (event-driven Fargate launch). Subtask 08 adds
the API handlers (upload_url + result) so a user can drive the whole
flow from the deployed `https://.../requests` endpoint without manual
`aws s3 cp`.

## Hard constraints (DO NOT VIOLATE)

- **Strictly `deploy/`.** No `dev/` edits. dev/ is green per subtasks 05+06.
- **Paid budget cap $0.30.** One full pipeline = ~$0.15-0.20. STOP and
  surface if a retry would exceed cap.
- **Use `smoke-router-01` as the new request_id**, NOT smoke-01 or
  smoke-fargate-01. Keeps each layer's audit trail distinct.
- **ElectricityMap zone hardcoded `US-NW-BPAT` for MVP.** Per the locked
  decision recorded in feedback memory. Don't implement real HTTP yet —
  the `_meta.json` gets the static value, just like subtask 02/05/06.
- **Preserve `_provisional` / `_scaffold_state` flags** transitively
  (Router doesn't touch the verdict; this is a delivery-vehicle change).
- **Network configuration: pass all 4 default-VPC public subnets** in
  the `ecs.run_task` invocation per subtask 06's audit §5 follow-up.
  Hardcoding one subnet would let an AZ outage queue tasks indefinitely.
- **Trigger ordering contract:** input.json MUST upload first, then
  sketch.stl. The `.stl` arrival is the trigger; the Router reads
  input.json on the same prefix. This contract is in
  `deploy/api/contract.yaml` already — don't redesign.
- **No real auth on the API path yet** — CORS still open, no API key
  required. Out of scope (post-MVP hardening).

## STOP-and-ask at start of work

1. **S3 → Lambda notification mechanism.** Two equally-OK paths:
   - **(a) SAM `Events: S3Trigger` block** on the Router Lambda — clean
     but has a known **circular-dependency issue** when the bucket and
     Lambda are in the same template (SAM tries to put the notification
     on a bucket that doesn't exist yet). Workarounds:
     pre-existing bucket reference (already true here — InputBucket
     exists), or use `Events: S3` on the function with `Bucket: !Ref InputBucket`
     which SAM resolves correctly when the bucket is in the same stack.
   - **(b) Custom resource or post-deploy CLI.** Run
     `aws s3api put-bucket-notification-configuration` manually after
     `sam deploy`. Subtask 02's audit hinted at this approach
     ("S3 → Router notification not wired — needs post-deploy command").
   Default if unsure: **(a)** with `Events: S3` SAM-style trigger. Cleaner;
   one-stack deploy; survives stack updates. Only fall back to (b) if (a)
   fails with the circular-dep error.

2. **IAM permissions for Router → ECS.** Router needs `ecs:RunTask`,
   `iam:PassRole` (for the task execution role + the task role), and
   S3 read/write on the input bucket. Check `deploy/iac/template.yaml`'s
   existing Router function's `Policies:` block. If the policies are
   missing or under-permissioned, add them via SAM's
   `AWS::Serverless::Function.Policies` shorthand
   (e.g., `S3ReadPolicy`, `S3WritePolicy`) plus inline statements for
   the ECS bits.

3. **Subnet + security-group resolution.** Subtask 06 hardcoded one
   subnet. The Router needs to know ALL 4 default-VPC public subnets at
   `ecs.run_task` time. Three approaches:
   - SAM stack output exposes them, Router reads from env vars
   - Router queries `ec2.describe_subnets` at runtime (slower; cold
     Lambda overhead)
   - Hardcode in the template (ties the deploy to the current VPC)
   Pick whichever is simplest for MVP; flag for review in the audit.

## Files to read before starting

- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/HANDOFF.md` — esp. §3 role boundaries, §8 dev/deploy split
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/knowledge/agents/aws/aws.md` — your role primer
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/subtasks/_audit_note_subtask06_ecr_push_and_fargate_smoke.md` — esp. §3 (the manual `ecs.run_task` shape your Lambda automates) and §5 (subnet enumeration + platform version follow-ups)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/subtasks/_audit_note_subtask05_migration_sweep_and_green_smoke.md` — esp. §7 (verdict shape to reproduce)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/handlers/router/handler.py` — current stub + the docstring's required-behavior outline
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/iac/template.yaml` — SAM template; esp. the RouterFunction definition + PipelineTaskDefinition outputs
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/api/contract.yaml` — for the trigger-ordering contract reminder
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/_audit_note_v1_scaffold_and_first_deploy.md` — outputs table (cluster name, bucket names, ECR URI)

Verify each path. STOP on any miss.

## Concrete deliverables

### Group A — Router Lambda implementation

1. **Implement `deploy/handlers/router/handler.py`** — full handler.
   Responsibilities:
   - Parse the S3 event for the new `.stl` key. Extract `request_id`
     from the key shape `inputs/<request_id>/sketch.stl`.
   - Read `inputs/<request_id>/input.json` via boto3; extract
     `species`, `life_stage`, and (for telemetry) `user_parameters.biological_pool_count`.
   - Write `inputs/<request_id>/_meta.json` with: `carbon_intensity_gco2_per_kwh: 180`
     (hardcoded BPAT value for MVP), `zone: US-NW-BPAT`, `region: us-west-2`,
     `species`, `life_stage`.
   - Call `ecs.run_task` with:
     - cluster: from env var (e.g., `ECS_CLUSTER_NAME`)
     - taskDefinition: from env var (e.g., `ECS_TASK_DEFINITION`)
     - launchType: FARGATE
     - networkConfiguration: all 4 default-VPC public subnets +
       security group (from env vars OR resolved at runtime)
     - overrides: containerOverrides with environment array setting
       `REQUEST_ID=<request_id>`, `INPUT_BUCKET=…`, `OUTPUT_BUCKET=…`
       (unprefixed per subtask 06's task-def fix)
   - Return `{statusCode: 202, requestId: <request_id>, taskArn: …}`
     for logging — Lambda logs this; no caller depends on the response.
   - **Idempotency:** if a sketch.stl is uploaded twice for the same
     request_id, log a warning and STILL launch the task (it'll
     overwrite outputs). Don't error.
   - **Error handling:** if input.json is missing, log + return 400-style
     error (don't launch a task with no input).

2. **Add a `deploy/tests/test_router_handler.py`** — moto-mocked unit
   tests. Target: 6-10 tests covering happy path, missing input.json,
   malformed S3 event, idempotent retrigger, ecs:RunTask failure handling.

### Group B — SAM template wiring

3. **Add S3 event trigger to the Router function** in
   `deploy/iac/template.yaml`. Use SAM's `Events:` block:
   ```yaml
   RouterFunction:
     Type: AWS::Serverless::Function
     Properties:
       # ... existing ...
       Events:
         StlUploaded:
           Type: S3
           Properties:
             Bucket: !Ref InputBucket
             Events: s3:ObjectCreated:*
             Filter:
               S3Key:
                 Rules:
                   - Name: suffix
                     Value: sketch.stl
   ```
   If this hits the circular-dependency error (SAM trying to attach
   notification to a bucket in the same template), fall back to STOP-and-ask
   approach (b).

4. **Add Router IAM permissions:**
   ```yaml
   Policies:
     - S3ReadPolicy:
         BucketName: !Ref InputBucket
     - S3WritePolicy:
         BucketName: !Ref InputBucket  # for _meta.json
     - Statement:
         - Effect: Allow
           Action: ecs:RunTask
           Resource: !Ref PipelineTaskDefinition
         - Effect: Allow
           Action: iam:PassRole
           Resource:
             - !GetAtt TaskExecutionRole.Arn
             - !GetAtt TaskRole.Arn
   ```
   Adjust ARNs to match the actual resource names in the existing
   template.

5. **Expose subnets + security group as env vars** to the Router function:
   ```yaml
   Environment:
     Variables:
       ECS_CLUSTER_NAME: !Ref PipelineCluster
       ECS_TASK_DEFINITION: !Ref PipelineTaskDefinition
       ECS_SUBNETS: !Join [',', [<list of 4 subnet IDs>]]
       ECS_SECURITY_GROUP: <reference to the SG>
       INPUT_BUCKET: !Ref InputBucket
       OUTPUT_BUCKET: !Ref OutputBucket
       FISHFLOW_LLM_SECRET_ID: fishflow/llm/openrouter
       # Note: these last two are what the Router PASSES to the Fargate
       # task via container overrides, not what the Router itself uses.
   ```

6. **`sam build && sam deploy`** to push the changes. Confirm stack
   update is `UPDATE_COMPLETE`.

### Group C — Manual S3 notification fallback (only if Group B path (a) fails)

7. **If SAM `Events: S3` hits the circular-dep error**, fall back to:
   ```bash
   aws s3api put-bucket-notification-configuration \
     --bucket fishflow-dev-inputs-226996537797 \
     --notification-configuration '{
       "LambdaFunctionConfigurations": [{
         "LambdaFunctionArn": "<RouterFunctionArn from stack output>",
         "Events": ["s3:ObjectCreated:*"],
         "Filter": {"Key": {"FilterRules": [{"Name": "suffix", "Value": "sketch.stl"}]}}
       }]
     }' \
     --region us-west-2
   ```
   Also requires `aws lambda add-permission` to allow S3 to invoke
   the function. Document the full sequence in the audit.

### Group D — Validation

8. **Pre-stage fixtures at the new prefix** — copy from `smoke-01/`
   (not smoke-fargate-01/ which is downstream of the Router's _meta.json
   write):
   ```bash
   aws s3 cp s3://fishflow-dev-inputs-226996537797/inputs/smoke-01/input.json \
     s3://fishflow-dev-inputs-226996537797/inputs/smoke-router-01/input.json
   ```
   **Important: do NOT upload sketch.stl yet** — that's the trigger.
   And do NOT pre-stage _meta.json — the Router writes it.

9. **Trigger the Router** by uploading sketch.stl:
   ```bash
   aws s3 cp s3://fishflow-dev-inputs-226996537797/inputs/smoke-01/sketch.stl \
     s3://fishflow-dev-inputs-226996537797/inputs/smoke-router-01/sketch.stl
   ```

10. **Watch Lambda CloudWatch logs** for Router invocation:
    ```bash
    aws logs describe-log-streams \
      --log-group-name /aws/lambda/fishflow-dev-RouterFunction-* \
      --order-by LastEventTime --descending --max-items 1 \
      --region us-west-2
    # Then get-log-events on the latest stream; confirm:
    # - Request received for smoke-router-01
    # - input.json read OK
    # - _meta.json written
    # - ecs.run_task succeeded with taskArn
    ```

11. **Watch the launched ECS task** (taskArn from Router logs):
    ```bash
    aws ecs describe-tasks --cluster fishflow-dev-pipeline \
      --tasks "$TASK_ARN" --region us-west-2 \
      --query 'tasks[0].lastStatus'
    # poll until STOPPED (same shape as subtask 06)
    ```

12. **Verify all three outputs in S3:**
    ```bash
    aws s3 ls s3://fishflow-dev-outputs-226996537797/outputs/smoke-router-01/ --region us-west-2
    # expected: report.pdf, assess.json, _run_meta.json
    ```

13. **Confirm _meta.json was written by the Router** (NOT pre-staged
    by anyone):
    ```bash
    aws s3 ls s3://fishflow-dev-inputs-226996537797/inputs/smoke-router-01/ --region us-west-2
    # expected: input.json, sketch.stl, _meta.json (the last one written by Router)
    ```

14. **Verdict structural match vs subtask 05+06:**
    ```bash
    aws s3 cp s3://fishflow-dev-outputs-226996537797/outputs/smoke-router-01/assess.json /tmp/sr.json --region us-west-2
    python3 -c "
    import json
    v = json.load(open('/tmp/sr.json'))
    verdict = v['verdict']
    print('verdict:', verdict['verdict'])
    print('confidence:', verdict['confidence'])
    print('drivers:', len(verdict['drivers']))
    prov = [d['threshold_name'] for d in verdict['drivers'] if 'provisional' in d.get('location_hint','').lower()]
    print('provisional:', prov)
    "
    # expected: same as subtask 05+06 — not_fish_friendly, 0.3, 8 drivers,
    #           ['pocket_count_minimum', 'outlet_attraction', 'tke_tolerable_max']
    ```

15. **Re-run deploy unit tests:**
    ```bash
    python3 -m pytest deploy/tests/ -q
    # expected: 34 + new router tests passing
    ```

## Tests

- `deploy/tests/test_router_handler.py` — 6-10 tests targeting:
  - Happy path: valid S3 event → input.json read → _meta.json written → ecs.run_task called with right env vars
  - Missing input.json → 400-style error (no task launched)
  - Malformed S3 event (no Records, weird key shape) → log + skip
  - Idempotent retrigger (same request_id) → log warning + still launch
  - ecs:RunTask permission error → propagate via Lambda failure (CloudWatch alarm path)

## Acceptance gate

```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS

# 1. Unit tests pass
python3 -m pytest deploy/tests/ -q
# expected: original 34 + new router tests, all passing

# 2. SAM template validates lint-clean
( cd deploy/iac && sam validate --lint )

# 3. SAM deploy succeeded
aws cloudformation describe-stacks --stack-name fishflow-dev --region us-west-2 \
  --query 'Stacks[0].StackStatus'
# expected: UPDATE_COMPLETE (or CREATE_COMPLETE on first-time)

# 4. S3 → Router notification wired
aws s3api get-bucket-notification-configuration \
  --bucket fishflow-dev-inputs-226996537797 --region us-west-2
# expected: LambdaFunctionConfigurations with Filter on suffix=sketch.stl

# 5. End-to-end trigger via S3 upload
# (see deliverables 8-12 — upload sketch.stl, watch logs, confirm outputs)

# 6. Verdict structural match
# (see deliverable 14)
```

## Out of scope (next subtasks)

- **`upload_url` + `result` API handler implementations** — subtask 08
- **End-to-end test via the deployed API** — subtask 09 (the user-facing demo)
- **Real ElectricityMap HTTP client** — post-MVP
- **CORS tightening, API keys, rate limiting** — post-MVP hardening
- **`test_taskdef_env.py`** flagged in subtask 06 audit — separate hygiene subtask
- **The `provisional_drivers_count` deploy/-side counting bug**, the
  orphaned `_failed` marker cleanup — all separate hygiene subtask candidates

## Closing report

Write audit note at `dev/subtasks/_audit_note_subtask07_router_lambda_and_s3_event_wiring.md`.

Required sections:

1. **Headline** — one paragraph: Router implementation status, S3-event-wiring
   path chosen (SAM Events:S3 vs post-deploy CLI), Fargate task auto-launched,
   verdict from the Router-triggered run.
2. **Per-deliverable summary** — table.
3. **Files touched** — paths + LOC delta + reason for each. Expected:
   `deploy/handlers/router/handler.py`, `deploy/iac/template.yaml`,
   `deploy/tests/test_router_handler.py`, the audit note. Possibly
   `deploy/handlers/common/` extensions if shared helpers warrant it.
4. **Deviations from scope** — any `dev/` touches (should be none), any
   approach changes from the spec.
5. **Open questions / follow-ups** — concretely named.
6. **Paid-run accounting** — actual $ spent vs $0.30 cap. Cumulative
   session running total (subtasks 03+04+05+06+07).
7. **Verdict + flow comparison** — Router-triggered task vs subtask 06's
   manually-launched task. Should match structurally; any delta means a
   semantic difference between manual `ecs.run_task` and event-driven
   `ecs.run_task` invocations (mostly likely just env-var passing
   differences worth fixing).
8. **How to verify** — acceptance-gate block with observed output.

Final line of run: print
`Audit note: dev/subtasks/_audit_note_subtask07_router_lambda_and_s3_event_wiring.md`.
