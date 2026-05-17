# Subtask 13 — Container rebuild + ECR repush (audit-trail closure)

- **Role:** AWS agent
- **Estimated cost:** $0.20 cap (one validation smoke ~$0.15-0.20). Build itself is free local CPU + ECR storage.
- **Estimated effort:** 30-60 min wall-clock — most of it the QEMU-emulated `linux/amd64` Docker build on Apple Silicon.

## Goal

Rebuild the Fargate container with current `dev/` source, push to ECR
under the `:latest` tag (overwriting the stale image), and validate the
new image via one paid smoke. The new image picks up subtask 10's fix to
`deploy/handlers/pipeline/run.py:extract_verdict_summary` so that
`_run_meta.json.verdict_summary.provisional_drivers_count` reports the
correct count (3 for the canonical fixture) instead of 0.

This is **audit-trail closure**, not a user-facing bug fix. The API
`/result` response is already correct (computes `_provisional` server-side
in `deploy/handlers/api/result.py`); only the in-container telemetry
counter is stale. Subtask 11's audit §5 + subtask 12's audit §5 both flag
this as the only meaningful carry-forward.

## Hard constraints (DO NOT VIOLATE)

- **Strictly `deploy/`.** No `dev/` edits.
- **Paid budget cap $0.20.** One smoke ~$0.15-0.20. STOP if a retry would
  exceed.
- **Tag the new image `:latest`** to match the ECS task definition's
  reference. The task def auto-pulls latest on next run; no template
  update needed.
- **Don't delete the prior image** from ECR immediately — keep it as
  a digest-pinned rollback target. ECR retains untagged images by default;
  the new `:latest` push simply re-tags. (If lifecycle policy auto-prunes
  later, that's fine.)
- **Use the same `--platform linux/amd64` flag** as subtask 02's build.
  Apple Silicon defaults to arm64; Fargate wants amd64.
- **Validation smoke uses a NEW request_id** like `smoke-rebuild-01` to
  keep the trail distinct from prior smokes.
- **No infrastructure changes** unless a real config gap surfaces.

## STOP-and-ask triggers

- **Build fails for a NEW reason** (apt repo flaked, OF mirror outage,
  Dockerfile cache mismatch). STOP and surface — these are environmental,
  not retry candidates.
- **ECR push fails** (auth expired, region mismatch, repo deleted).
  STOP and surface specific error.
- **Smoke fails for a NEW reason** (not the known stale-counter issue —
  i.e., the new image breaks something previous images didn't). STOP and
  surface; could mean a real regression from a `dev/` change made between
  subtask 02's build and now.

## Files to read before starting

- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/HANDOFF.md` — esp. §3, §9
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/knowledge/agents/aws/aws.md` — your role primer
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/subtasks/_audit_note_subtask11_e2e_api_smoke.md` — esp. §5 (the stale-container carry-forward)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/subtasks/_audit_note_subtask10_hygiene_sweep.md` — esp. §2 deliverable A (the extract_verdict_summary fix this rebuild picks up)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/subtasks/_audit_note_subtask06_ecr_push_and_fargate_smoke.md` — esp. §2 (ECR auth + push procedure)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/containers/openfoam.Dockerfile` — current build recipe

Verify each path. STOP on any miss.

## Concrete deliverables

### A. Rebuild

1. **Build the image** with current source:
   ```bash
   cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS
   docker build --platform linux/amd64 \
     -f deploy/containers/openfoam.Dockerfile \
     -t fishflow-dev-pipeline:local \
     -t 226996537797.dkr.ecr.us-west-2.amazonaws.com/fishflow-dev-pipeline:latest \
     .
   ```
   Both tags applied in one build so we don't double-build for tagging.

2. **Sanity-check the built image** has the new code:
   ```bash
   docker run --rm --entrypoint /bin/sh \
     fishflow-dev-pipeline:local \
     -c 'grep -A 4 "def extract_verdict_summary" /opt/fishflow_deploy/handlers/pipeline/run.py | head -10'
   # Expected: function exists; nearby code references "provisional" in
   #           location_hint matching (not a structured _provisional bool)
   ```
   Confirms the new image includes subtask 10's fix.

### B. ECR push

3. **Authenticate Docker to ECR** (token has 12h TTL; re-run if your
   prior login is stale):
   ```bash
   aws ecr get-login-password --region us-west-2 \
     | docker login --username AWS --password-stdin \
         226996537797.dkr.ecr.us-west-2.amazonaws.com
   ```

4. **Push:**
   ```bash
   docker push 226996537797.dkr.ecr.us-west-2.amazonaws.com/fishflow-dev-pipeline:latest
   ```
   First push of a similar image may take ~3-5 min; this push should be
   faster (most layers re-use prior content from subtask 06's push).

5. **Verify the new digest is in ECR** and is distinct from the prior
   `sha256:a76cb770…`:
   ```bash
   aws ecr list-images --region us-west-2 \
     --repository-name fishflow-dev-pipeline \
     --query 'imageIds[?imageTag==`latest`]' --output table
   # Expected: digest differs from sha256:a76cb770e5c79b…
   ```

### C. Validate

6. **Pre-stage fixtures at a new prefix:**
   ```bash
   for f in sketch.stl input.json _meta.json; do
     aws s3 cp \
       s3://fishflow-dev-inputs-226996537797/inputs/smoke-01/$f \
       s3://fishflow-dev-inputs-226996537797/inputs/smoke-rebuild-01/$f \
       --region us-west-2
   done
   ```

7. **Trigger one Fargate task** via `aws ecs run-task` (manual run is
   sufficient — no need to go through Router for this validation):
   ```bash
   aws ecs run-task \
     --cluster fishflow-dev-pipeline \
     --task-definition fishflow-dev-pipeline \
     --launch-type FARGATE \
     --network-configuration '<from subtask 06 audit §3 or stack outputs>' \
     --overrides '{"containerOverrides":[{"name":"<container-name>","environment":[{"name":"REQUEST_ID","value":"smoke-rebuild-01"}]}]}' \
     --region us-west-2
   ```
   Capture the taskArn. Poll for STOPPED (~3-4 min wall-clock).

8. **Confirm the new image was pulled** (digest match):
   ```bash
   aws ecs describe-tasks --cluster fishflow-dev-pipeline --tasks "$TASK_ARN" \
     --region us-west-2 \
     --query 'tasks[0].containers[0].imageDigest'
   # Expected: the new digest from step 5, NOT sha256:a76cb770…
   ```

9. **Verify `_run_meta.json.provisional_drivers_count` is now 3:**
   ```bash
   aws s3 cp \
     s3://fishflow-dev-outputs-226996537797/outputs/smoke-rebuild-01/_run_meta.json - \
     --region us-west-2 \
     | jq .verdict_summary.provisional_drivers_count
   # Expected: 3 (was 0 with the stale image)
   ```

10. **Verify verdict still matches subtask 05-11 structurally:**
    ```bash
    aws s3 cp \
      s3://fishflow-dev-outputs-226996537797/outputs/smoke-rebuild-01/assess.json - \
      --region us-west-2 \
      | jq '{v: .verdict.verdict, c: .verdict.confidence, d: (.verdict.drivers | length)}'
    # Expected: {"v": "not_fish_friendly", "c": 0.3, "d": 8}
    ```

### D. Optional follow-on

11. **(Optional) Verify via the API path** by re-running the e2e smoke
    from subtask 11:
    ```bash
    deploy/scripts/e2e_smoke.sh
    # Cost: ~$0.15-0.20 additional; ONLY if budget allows after step 9.
    # Spec doesn't require this — the manual `ecs.run_task` validation
    # in step 7-10 fully exercises the new image. The API path was already
    # proven in subtask 11.
    ```
    Skip unless something looks weird in step 9-10.

## Tests

No new unit tests. The validation smoke IS the integration test.
Existing 72 deploy tests must still pass (they should — no `deploy/`
code changes in this subtask, just a rebuild).

## Acceptance gate

```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS

# 1. Build succeeded; image present locally
docker image ls fishflow-dev-pipeline:local --format '{{.Repository}}:{{.Tag}} {{.Size}}'
# expected: ~4 GB image

# 2. New image in ECR; digest differs from a76cb770
aws ecr describe-images --region us-west-2 \
  --repository-name fishflow-dev-pipeline \
  --image-ids imageTag=latest \
  --query 'imageDetails[0].imageDigest'

# 3. ECS task ran with the new image
aws ecs describe-tasks --cluster fishflow-dev-pipeline \
  --tasks "$TASK_ARN" --region us-west-2 \
  --query 'tasks[0].{exit:containers[0].exitCode, digest:containers[0].imageDigest}'
# expected: {"exit":0, "digest":"<new sha256 from step 2>"}

# 4. provisional_drivers_count is now 3
aws s3 cp s3://fishflow-dev-outputs-226996537797/outputs/smoke-rebuild-01/_run_meta.json - \
  --region us-west-2 | jq .verdict_summary.provisional_drivers_count
# expected: 3

# 5. deploy unit tests still pass
python3 -m pytest deploy/tests/ -q
# expected: 72 passed
```

## Out of scope

- **CORS tightening to CloudFront origin.** Post-MVP.
- **Custom domain + ACM cert.** Post-MVP.
- **Container size optimization** (multi-stage build to slim from 4 GB
  → ~2 GB).
- **Lifecycle policy for ECR** to auto-prune old image versions.
- **Real ElectricityMap HTTP client.**

## Closing report

Write audit note at `dev/subtasks/_audit_note_subtask13_container_rebuild_and_repush.md`.

Required sections:

1. **Headline** — new image digest, validation smoke status, counter
   value (3 vs prior 0).
2. **Per-deliverable summary** — table.
3. **Files touched** — should be NONE in dev/ or deploy/ source (this
   subtask is a rebuild + push + validate, no code changes). If a config
   gap forced an edit, document it.
4. **Deviations from scope** — anything outside the spec.
5. **Open questions / follow-ups** — concretely named (esp. anything
   about the rebuild process that's worth automating into CI).
6. **Paid-run accounting** — actual $ spent vs $0.20 cap. Cumulative
   session running total.
7. **Image digest comparison** — old (`sha256:a76cb770…`) vs new digest.
   Confirm via ECS describe-tasks that the running task used the new
   digest.
8. **How to verify** — acceptance-gate block with observed output.

Final line of run: print
`Audit note: dev/subtasks/_audit_note_subtask13_container_rebuild_and_repush.md`.
