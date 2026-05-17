# Subtask 06 — ECR push + first Fargate task smoke

- **Role:** AWS agent
- **Estimated cost:** $0.20 cap (~$0.18 LLM cost + Fargate compute pennies for one cold-start task).
- **Estimated effort:** 30-60 minutes (ECR auth + push 5-10 min; Fargate task ~3-5 min wall-clock; polling + audit).

## Goal

Promote the locally-validated container image (`fishflow-dev-pipeline:local`,
4.11 GB, linux/amd64) into AWS ECR so the deployed ECS task definition can pull
it, then trigger one real Fargate task with the same `smoke-01` fixture shape
(stored under a new `smoke-fargate-01` prefix to keep the local-docker and
Fargate test trails separate). Acceptance is `report.pdf` + `assess.json` +
`_run_meta.json` landing in
`s3://fishflow-dev-outputs-226996537797/outputs/smoke-fargate-01/` from a
genuine ECS-managed Fargate run.

This is **Layer 2** of the cloud pipeline test (per the layered plan from
mid-session). Subtask 05's local-docker green smoke proved the container's
internals work; this subtask proves the AWS delivery vehicle (ECR pull +
Fargate task scheduling + task-execution-role permissions + Fargate-side
network egress to OpenRouter + S3 IO under the task role) works. Subtask 07
will then implement Router Lambda + S3-event wiring to close Layer 3.

## Hard constraints (DO NOT VIOLATE)

- **Strictly `deploy/`.** No `dev/` edits. dev/ is green per subtask 05; any
  cloud-side failure surfaced here is an AWS-side configuration gap, not a
  dev/ bug.
- **Paid budget cap $0.20.** One full pipeline = ~$0.15-0.20 (Sonnet
  translator + Sonnet assess); Fargate compute is pennies. STOP and surface
  if a retry would exceed the cap.
- **Use `smoke-fargate-01` as the request_id**, NOT `smoke-01`. Keeps the
  local-docker (subtask 05) and Fargate (this subtask) audit trails distinct
  in S3.
- **Preserve `_provisional` and `_scaffold_state` flag preservation** —
  same end-to-end contract subtask 05 verified. The verdict from this
  Fargate run should match subtask 05's structurally (same fixtures, same
  code, same deterministic verdict engine).
- **No mesh-quality changes, no threshold edits, no biology-prompt edits.**
- **First-pull cold-start is expected** (~60s for the 4 GB image on a fresh
  Fargate host). NOT a bug. The total wall-clock will be cold-pull + 2:06
  pipeline = ~3:06; subsequent tasks on the same host would be ~10s + 2:06
  = ~2:16.

## STOP-and-ask at start of work

- **If the ECS task definition's `image` field doesn't reference the same
  ECR URI** you're pushing to (e.g., if it points at `:v1` but you push
  `:latest`, or vice versa), STOP and surface. Don't silently retag.
- **If the task fails with an IAM error** (e.g., task can't pull from ECR,
  can't access Secrets Manager, can't write to S3), STOP and surface the
  specific role + policy gap. These are cloud-config bugs, not retry
  candidates.
- **If the task fails with a NEW pipeline-internal error** (not anything
  subtask 05 surfaced), STOP — don't iterate. The container is the same as
  subtask 05's; new errors would mean cloud-specific differences (env vars,
  /tmp size, etc.).

## Files to read before starting

- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/HANDOFF.md` — esp. §3 role boundaries, §8 dev/deploy split
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/knowledge/agents/aws/aws.md` — your role primer
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/subtasks/_audit_note_subtask05_migration_sweep_and_green_smoke.md` — esp. §7 (verdict shape this Fargate run should reproduce) and §6 (cost anchor for budget planning)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/_audit_note_v1_scaffold_and_first_deploy.md` — esp. the outputs table (ECR URI, cluster name, bucket names)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/iac/template.yaml` — confirm the ECS task definition's `image:` field references the ECR URI you're about to populate

Verify each path. STOP on any miss.

## Concrete deliverables

### Group A — ECR push

1. **Verify the local image is still tagged `fishflow-dev-pipeline:local`**:
   ```bash
   docker image ls fishflow-dev-pipeline:local --format '{{.Repository}}:{{.Tag}} {{.Size}}'
   # expected: fishflow-dev-pipeline:local 4.11GB (or similar)
   ```
   If missing, rebuild via the existing Dockerfile per subtask 05's
   acceptance gate.

2. **Authenticate Docker to ECR:**
   ```bash
   aws ecr get-login-password --region us-west-2 \
     | docker login --username AWS --password-stdin \
         226996537797.dkr.ecr.us-west-2.amazonaws.com
   ```

3. **Tag for ECR** with the image URI the ECS task definition references.
   Confirm the tag (`:latest` or `:v1` or whatever the SAM template specifies)
   matches `deploy/iac/template.yaml`'s `image:` field before pushing:
   ```bash
   docker tag fishflow-dev-pipeline:local \
     226996537797.dkr.ecr.us-west-2.amazonaws.com/fishflow-dev-pipeline:<tag>
   ```

4. **Push:**
   ```bash
   docker push 226996537797.dkr.ecr.us-west-2.amazonaws.com/fishflow-dev-pipeline:<tag>
   ```
   First push takes ~5-10 minutes (4 GB image; many layers).

5. **Verify ECR shows the image:**
   ```bash
   aws ecr list-images --region us-west-2 \
     --repository-name fishflow-dev-pipeline \
     --query 'imageIds' --output table
   # expected: at least one entry with imageTag matching the tag you pushed
   ```

### Group B — pre-stage fixtures at the new prefix

6. **Copy the smoke fixtures** from `smoke-01/` to `smoke-fargate-01/` —
   identical content, distinct prefix:
   ```bash
   aws s3 cp s3://fishflow-dev-inputs-226996537797/inputs/smoke-01/sketch.stl \
     s3://fishflow-dev-inputs-226996537797/inputs/smoke-fargate-01/sketch.stl

   aws s3 cp s3://fishflow-dev-inputs-226996537797/inputs/smoke-01/input.json \
     s3://fishflow-dev-inputs-226996537797/inputs/smoke-fargate-01/input.json

   aws s3 cp s3://fishflow-dev-inputs-226996537797/inputs/smoke-01/_meta.json \
     s3://fishflow-dev-inputs-226996537797/inputs/smoke-fargate-01/_meta.json
   ```

7. **Confirm fixtures staged:**
   ```bash
   aws s3 ls s3://fishflow-dev-inputs-226996537797/inputs/smoke-fargate-01/ --region us-west-2
   # expected: sketch.stl (5084 B), input.json (771 B), _meta.json (84 B)
   ```

### Group C — Fargate task

8. **Trigger one Fargate task** via `aws ecs run-task` against the
   `fishflow-dev-pipeline` cluster. Pass `REQUEST_ID=smoke-fargate-01` via
   container overrides. Network configuration (subnet IDs + security group)
   comes from the SAM stack outputs or the task-definition's defaults; check
   `deploy/iac/template.yaml` for the exact shape. Example:
   ```bash
   aws ecs run-task \
     --cluster fishflow-dev-pipeline \
     --task-definition fishflow-dev-pipeline \
     --launch-type FARGATE \
     --network-configuration 'awsvpcConfiguration={subnets=[...],securityGroups=[...],assignPublicIp=ENABLED}' \
     --overrides '{
       "containerOverrides": [
         {
           "name": "<container-name-from-task-def>",
           "environment": [
             {"name": "REQUEST_ID", "value": "smoke-fargate-01"}
           ]
         }
       ]
     }' \
     --region us-west-2
   ```
   Capture the `taskArn` from the response.

9. **Poll task status until STOPPED:**
   ```bash
   TASK_ARN="<from previous step>"
   while true; do
     status=$(aws ecs describe-tasks --cluster fishflow-dev-pipeline \
       --tasks "$TASK_ARN" --region us-west-2 \
       --query 'tasks[0].lastStatus' --output text)
     echo "$(date +%H:%M:%S) status=$status"
     [[ "$status" == "STOPPED" ]] && break
     sleep 15
   done
   ```
   Expected total: ~3-5 min (cold pull ~60s + pipeline ~2:06 + cleanup).

10. **Inspect task exit details + stopped reason:**
    ```bash
    aws ecs describe-tasks --cluster fishflow-dev-pipeline \
      --tasks "$TASK_ARN" --region us-west-2 \
      --query 'tasks[0].{lastStatus:lastStatus, stoppedReason:stoppedReason, containers:containers[*].{name:name, exitCode:exitCode, reason:reason}}' \
      --output json
    # expected: stoppedReason is "Essential container in task exited", container exitCode 0
    ```

11. **Pull CloudWatch logs** for the task (the task definition should have
    `awslogs` logDriver configured per the SAM template):
    ```bash
    aws logs describe-log-streams \
      --log-group-name /aws/ecs/fishflow-dev-pipeline \
      --order-by LastEventTime --descending --max-items 3 \
      --region us-west-2

    # then aws logs get-log-events on the latest stream;
    # confirm the tail shows the same pipeline-cost summary as subtask 05's local-docker run
    ```

### Group D — verify outputs match subtask 05

12. **Confirm three outputs landed in S3:**
    ```bash
    aws s3 ls s3://fishflow-dev-outputs-226996537797/outputs/smoke-fargate-01/ --region us-west-2
    # expected: report.pdf, assess.json, _run_meta.json (sizes similar to subtask 05's smoke-01)
    ```

13. **Download + verify assess.json verdict matches subtask 05's structurally:**
    ```bash
    aws s3 cp s3://fishflow-dev-outputs-226996537797/outputs/smoke-fargate-01/assess.json /tmp/smoke-fargate-01-assess.json --region us-west-2
    python3 -c "
    import json
    v = json.load(open('/tmp/smoke-fargate-01-assess.json'))
    print('verdict.verdict:', v['verdict']['verdict'])
    print('verdict.confidence:', v['verdict']['confidence'])
    print('verdict.screening_only:', v['verdict']['screening_only'])
    print('drivers count:', len(v['verdict']['drivers']))
    prov = [d for d in v['verdict']['drivers'] if 'provisional' in d.get('location_hint','').lower()]
    print('provisional-marked drivers:', len(prov))
    "
    # expected: verdict='not_fish_friendly', confidence=0.3, screening_only=True, drivers=8, provisional-marked=3
    ```

14. **Verify _run_meta.json carries Fargate-specific telemetry:**
    ```bash
    aws s3 cp s3://fishflow-dev-outputs-226996537797/outputs/smoke-fargate-01/_run_meta.json /tmp/smoke-fargate-01-run-meta.json --region us-west-2
    cat /tmp/smoke-fargate-01-run-meta.json
    # expected: region=us-west-2, zone=US-NW-BPAT, total_run_seconds within ±20% of subtask 05's 123s
    ```

15. **Spot-check report.pdf exists and is non-trivial:**
    ```bash
    aws s3 cp s3://fishflow-dev-outputs-226996537797/outputs/smoke-fargate-01/report.pdf /tmp/smoke-fargate-01-report.pdf --region us-west-2
    file /tmp/smoke-fargate-01-report.pdf
    # expected: "PDF document, version 1.7" + size within ±30% of subtask 05's 867 KB
    ```

## Tests

No new unit tests. The Fargate task IS the integration test.

## Acceptance gate

```bash
# 1. Image visible in ECR
aws ecr list-images --region us-west-2 --repository-name fishflow-dev-pipeline \
  --query 'imageIds' --output text
# expected: at least one row with imageTag matching what you pushed

# 2. Task ran to STOPPED with container exitCode 0
aws ecs describe-tasks --cluster fishflow-dev-pipeline --tasks "$TASK_ARN" \
  --region us-west-2 \
  --query 'tasks[0].containers[0].exitCode'
# expected: 0

# 3. All three outputs in S3 under the smoke-fargate-01 prefix
aws s3 ls s3://fishflow-dev-outputs-226996537797/outputs/smoke-fargate-01/ --region us-west-2

# 4. Verdict matches subtask 05's local-docker run structurally
# (see deliverable 13)

# 5. CloudWatch logs show the pipeline-cost summary (translate + assess + total)
# (see deliverable 11)
```

## Out of scope (next subtasks)

- **Router Lambda implementation + S3→Router event-notification wiring**
  — subtask 07. Couples upload triggers to ECS task launches.
- **`upload_url` + `result` API handler implementations** — subtask 08.
- **End-to-end via the deployed API** — subtask 09. The user-facing demo.
- **CloudWatch alarms tuning, log retention policies, scaffolded budget
  alerts** — all post-MVP, not blocking the e2e demo.
- **`_run_meta.provisional_drivers_count` fix** (subtask 05's audit §5
  follow-up) — separate deploy/-side fix; doesn't block.

## Closing report

Write audit note at `dev/subtasks/_audit_note_subtask06_ecr_push_and_fargate_smoke.md`.

Required sections:

1. **Headline** — one paragraph: ECR push status, Fargate task status,
   verdict from the Fargate-side assess.json, comparison to subtask 05's
   local-docker run.
2. **Per-deliverable summary** — table with each deliverable + status.
3. **Files touched** — should be NONE in dev/ or deploy/ (this subtask
   only stages S3 fixtures and pushes a container image, no code edits).
   If you do end up editing anything in deploy/ for a config gap, document
   it.
4. **Deviations from scope** — anything outside the spec, including any
   `deploy/` edits you made.
5. **Open questions / follow-ups** — concretely named (any IAM /
   networking / log-config nits surfaced during the run).
6. **Paid-run accounting** — actual $ spent vs $0.20 cap. Include both
   LLM cost (from CloudWatch logs / OpenRouter dashboard) and the
   negligible Fargate compute cost.
7. **Fargate-vs-local-docker comparison** — verdict, confidence,
   screening_only, drivers count, provisional-marked drivers count. The
   structural verdict from this Fargate run should match subtask 05's
   exactly (same fixtures + same deterministic verdict engine). Any
   delta surfaces a cloud-vs-local-docker semantic difference and
   warrants a follow-up subtask.
8. **How to verify** — the acceptance-gate block with observed output.

Final line of run: print
`Audit note: dev/subtasks/_audit_note_subtask06_ecr_push_and_fargate_smoke.md`.
