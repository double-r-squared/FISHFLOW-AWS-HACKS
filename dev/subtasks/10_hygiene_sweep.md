# Subtask 10 — Cross-surface hygiene sweep (audit follow-ups, optional)

- **Role:** generalist (cross-surface authorized — deploy/ + dev/ + HANDOFF)
- **Estimated cost:** $0. No paid LLM runs; verification reuses existing case dirs or mock fixtures.
- **Estimated effort:** 45-75 minutes. Optional; not on the demo critical path.

## Goal

Land the small follow-ups flagged in audits §5 across subtasks 02-07 in one disciplined sweep. None blocks the demo; all are quality-of-life or correctness fixes that close known gaps. Doing them in one subtask keeps the audit trail clean and avoids the "ten one-line PRs" anti-pattern.

## Hard constraints (DO NOT VIOLATE)

- **Cross-surface scope authorized explicitly.** This subtask touches `deploy/`, `dev/knowledge/agents/report/templates/`, `HANDOFF.md`, and possibly `dev/scripts/`. The generalist primer's "no deploy/ edits" boundary is **lifted for this subtask specifically** by main-agent authorization — your role here is "mechanical sweep across multiple surfaces" per the generalist's listed strengths.
- **No threshold edits.** `dev/knowledge/species/<species>/<life_stage>/thresholds.json` stays untouched.
- **No biology-agent-prompt edits.** Agent role primers under `dev/knowledge/agents/` stay untouched.
- **No paid runs.** All verification is offline (pytest, sam validate, grep, py_compile).
- **Preserve all prior subtask invariants.** No regressions to subtask 01-07's deliverables.
- **Each fix is independent.** If one fails or needs more thought, ship the rest. Audit-note the one that didn't land.

## STOP-and-ask triggers

- **You find a follow-up worth doing that wasn't in this spec's list.** Don't expand scope unilaterally — surface in the audit and let the main agent decide whether to fold it in here or spec it separately.
- **A fix turns out to be larger than expected** (e.g., the provisional-counter fix requires changes to assess.json shape across multiple files). STOP and surface; don't blow up the subtask scope.

## Files to read before starting

- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/HANDOFF.md` — esp. §6 _provisional surfacing convention
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/knowledge/agents/generalist/generalist.md` — your role primer
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/subtasks/_audit_note_subtask05_migration_sweep_and_green_smoke.md` §5 (cost anchor §5, doc-drift) and §7 (cosmetic line 661)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/subtasks/_audit_note_subtask06_ecr_push_and_fargate_smoke.md` §5 (test_taskdef_env follow-up)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/subtasks/_audit_note_subtask07_router_lambda_and_s3_event_wiring.md` §5 (post-deploy.sh follow-up)

## Concrete deliverables

### A. Fix `provisional_drivers_count: 0` in `_run_meta.json`

**Surface:** `deploy/handlers/pipeline/run.py:extract_verdict_summary()` (or wherever the count is computed). The deploy entrypoint counts drivers with a `_provisional: true` boolean field that doesn't exist on driver dicts. The HANDOFF.md §6 surfacing convention is `(*…provisional…)` asterisks in `location_hint` + degraded `source_confidence`.

**Fix:** change the counter to grep `location_hint` for `"provisional"` (case-insensitive substring match, robust to wording variation):
```python
provisional_count = sum(
    1 for d in verdict.get("drivers", [])
    if "provisional" in d.get("location_hint", "").lower()
)
```

**Test:** add a unit test in `deploy/tests/test_pipeline_run.py` exercising both: (a) verdict with 3 provisional-marked drivers → count = 3, (b) verdict with no provisional markers → count = 0.

### B. Clear orphaned `_failed` marker on successful upload

**Surface:** `deploy/handlers/pipeline/run.py:upload_outputs()` (or the surrounding success path). When the pipeline succeeds, the entrypoint uploads the three artifacts but doesn't delete a pre-existing `_failed` marker from a prior failed run. Result: `outputs/<request_id>/` contains both success artifacts AND the stale failure marker — confusing for the result endpoint.

**Fix:** before uploading success artifacts, `s3:DeleteObject` on `outputs/<request_id>/_failed` (ignore 404). On failure path, the existing `upload_failure_marker` writes `_failed`; on success path, ensure it's removed.

**Test:** add a unit test using moto: pre-populate `outputs/<request_id>/_failed`, run upload_outputs path, confirm `_failed` is gone after.

### C. Cosmetic Jinja doc-drift at `default.html.j2:661`

**Surface:** `dev/knowledge/agents/report/templates/default.html.j2:661` — prose paragraph still shows `<code>user_parameters.pool_count</code>`. HTML-only (no Jinja eval), so it doesn't break rendering, but the rendered report tells readers the field is named `pool_count` when it's actually `biological_pool_count` post-subtask 47.

**Fix:** replace `user_parameters.pool_count` with `user_parameters.biological_pool_count` in the prose. Single-line edit.

**Test:** none warranted (cosmetic).

### D. `HANDOFF.md §5` cost anchor refresh

**Surface:** `HANDOFF.md §5` — "Full paid pipeline (~$0.05-0.07 + ~30-60s)" is stale. §1 was refreshed in subtask 05 to ~$0.15-0.20 with the Sonnet parenthetical; §5 wasn't.

**Fix:** Same parenthetical pattern as §1: "(~$0.15-0.20 + ~120-130s; anchor current as of the Sonnet translator/assess swap in subtask 03)".

### E. New `deploy/tests/test_taskdef_env.py`

**Surface:** subtask 06 audit §5 follow-up. Add a unit test that asserts the env-var names declared in `deploy/iac/template.yaml`'s `PipelineTaskDefinition.ContainerDefinitions[0].Environment` block exactly match the names the entrypoint reads in `RunEnv.from_environ()` (or wherever the env contract lives in `deploy/handlers/pipeline/run.py`).

**Test:**
```python
# deploy/tests/test_taskdef_env.py
import yaml
import re
from pathlib import Path

def test_taskdef_env_vars_match_entrypoint_contract():
    template_path = Path(__file__).parent.parent / "iac" / "template.yaml"
    runpy_path = Path(__file__).parent.parent / "handlers" / "pipeline" / "run.py"

    # Parse template (skip SAM-specific tags for simple loading)
    template = yaml.safe_load(template_path.read_text().replace("!Ref ", "Ref_").replace("!GetAtt ", "GetAtt_"))
    env_block = template["Resources"]["PipelineTaskDefinition"]["Properties"]["ContainerDefinitions"][0]["Environment"]
    declared_names = {item["Name"] for item in env_block}

    # Extract env-var reads from run.py
    runpy = runpy_path.read_text()
    read_names = set(re.findall(r'os\.environ\[["\']([A-Z_][A-Z0-9_]*)["\']\]|os\.environ\.get\(["\']([A-Z_][A-Z0-9_]*)["\']', runpy))
    read_names = {a or b for a, b in read_names}
    # Filter to the canonical pipeline env vars (e.g., starting with REQUEST_ID, INPUT_BUCKET, OUTPUT_BUCKET, AWS_*, FISHFLOW_*)
    canonical_reads = {n for n in read_names if n in {"REQUEST_ID", "INPUT_BUCKET", "OUTPUT_BUCKET", "AWS_REGION", "AWS_DEFAULT_REGION", "FISHFLOW_LLM_SECRET_ID", "FISHFLOW_ALLOW_CHECKMESH_WARNINGS"}}

    missing_in_template = canonical_reads - declared_names
    assert not missing_in_template, f"Entrypoint reads env vars not declared in task definition: {missing_in_template}"
```
Tune the canonical-reads set based on what the entrypoint actually reads. Document any AWS-injected env vars (e.g., `AWS_REGION`) excluded from the diff.

### F. New `deploy/scripts/post-deploy.sh`

**Surface:** subtask 07 audit §5 follow-up. The `aws s3api put-bucket-notification-configuration` step that wires S3 → Router is manual and must be re-run on stack delete+recreate. Bake it into a script.

**Fix:** create `deploy/scripts/post-deploy.sh`:
```bash
#!/usr/bin/env bash
# Idempotent post-deploy wiring for state CloudFormation can't express cleanly.
# Run after every `sam deploy` to (re-)attach the S3 → Router event notification.
set -euo pipefail

STACK_NAME=${1:-fishflow-dev}
REGION=${AWS_REGION:-us-west-2}

INPUT_BUCKET=$(aws cloudformation describe-stacks --stack-name "$STACK_NAME" --region "$REGION" \
  --query "Stacks[0].Outputs[?OutputKey=='InputBucketName'].OutputValue" --output text)
ROUTER_ARN=$(aws lambda get-function --function-name fishflow-dev-RouterFunction --region "$REGION" \
  --query 'Configuration.FunctionArn' --output text 2>/dev/null || \
  aws cloudformation describe-stack-resource --stack-name "$STACK_NAME" --logical-resource-id RouterFunction --region "$REGION" \
    --query 'StackResourceDetail.PhysicalResourceId' --output text \
  | xargs -I {} aws lambda get-function --function-name {} --region "$REGION" --query 'Configuration.FunctionArn' --output text)

aws s3api put-bucket-notification-configuration --bucket "$INPUT_BUCKET" --region "$REGION" \
  --notification-configuration "{
    \"LambdaFunctionConfigurations\": [{
      \"Id\": \"router-trigger-on-stl-upload\",
      \"LambdaFunctionArn\": \"$ROUTER_ARN\",
      \"Events\": [\"s3:ObjectCreated:*\"],
      \"Filter\": {\"Key\": {\"FilterRules\": [{\"Name\": \"prefix\",\"Value\": \"inputs/\"},{\"Name\": \"suffix\",\"Value\": \"sketch.stl\"}]}}
    }]
  }"

echo "✓ S3 → Router notification (re-)attached on $INPUT_BUCKET"
```

Mark executable: `chmod +x deploy/scripts/post-deploy.sh`.

Reference from `deploy/README.md` §5 (deploy procedure) so future runs of `sam deploy` are paired with `deploy/scripts/post-deploy.sh`.

### G. (Optional) `dev/scripts/foam.sh` nested-Docker gate

**Surface:** `dev/scripts/foam.sh:33` — interactive ad-hoc Docker wrapper. Persists across subtasks 01-07 audits as a future hygiene item. Same pattern as the FISHFLOW_NATIVE_OPENFOAM gate in `dev/scripts/smoke_test.sh` and `dev/scripts/run_render.py`.

**Fix:** add the same env-var gate. Default behavior unchanged.

**Test:** `bash -n dev/scripts/foam.sh` in both modes.

**This deliverable is OPTIONAL.** Skip if time pressure; flag in audit's §Open questions for a future round.

## Tests

- New: `deploy/tests/test_taskdef_env.py` (Deliverable E) — 1 test
- New: `deploy/tests/test_pipeline_run.py` additions (Deliverables A + B) — ~2 tests
- All existing tests must still pass.

## Acceptance gate

```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS

# 1. All edited files compile
python3 -m py_compile deploy/handlers/pipeline/run.py
bash -n deploy/scripts/post-deploy.sh
[[ -x deploy/scripts/post-deploy.sh ]] || echo "post-deploy.sh not executable"
bash -n dev/scripts/foam.sh   # if Deliverable G done

# 2. Unit tests pass (counts grow by ~3 new tests)
python3 -m pytest deploy/tests/ -q

# 3. SAM template still lint-clean
( cd deploy/iac && sam validate --lint )

# 4. Doc fixes verifiable via grep
grep -n 'biological_pool_count' dev/knowledge/agents/report/templates/default.html.j2
grep -n 'per full run' HANDOFF.md  # should show the refreshed §5 anchor

# 5. post-deploy.sh runs successfully (idempotent re-attach)
bash deploy/scripts/post-deploy.sh fishflow-dev
# expected: "✓ S3 → Router notification (re-)attached on fishflow-dev-inputs-..."

# 6. No regressions in subtask 05+06+07 — quick sanity that the test_router_handler.py
# + existing tests still pass
python3 -m pytest deploy/tests/test_router_handler.py -q
```

## Out of scope

- **Verifying the fixes via a paid pipeline run.** No paid runs needed for this subtask; the test_taskdef_env + provisional-count unit tests are sufficient verification. A natural future-paid-run (e.g., subtask 11's e2e API smoke) will incidentally validate the fixes.
- **Architectural changes.** No refactors beyond the spec's 7 deliverables.
- **CORS tightening, real ElectricityMap HTTP, auth.** All post-MVP.

## Closing report

Write audit note at `dev/subtasks/_audit_note_subtask10_hygiene_sweep.md`.

Required sections:

1. **Headline** — which deliverables landed, which deferred + why.
2. **Per-deliverable summary** — table with each A-G + status.
3. **Files touched** — paths + LOC delta + one-line description each.
4. **Deviations from scope** — anything outside the spec's 7 items.
5. **Open questions / follow-ups** — what's still open (if you deferred G or anything surfaces new).
6. **Test count delta** — old vs new pytest count.
7. **How to verify** — acceptance-gate block with observed output.

Final line of run: print `Audit note: dev/subtasks/_audit_note_subtask10_hygiene_sweep.md`.
