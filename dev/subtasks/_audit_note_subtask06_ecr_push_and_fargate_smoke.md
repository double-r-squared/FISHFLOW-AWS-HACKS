# Audit note — Subtask 06: ECR push + first Fargate task smoke

## 1. Headline

**GREEN LAYER-2 SMOKE.** The locally-validated 4.11 GB container image landed
in ECR (digest `sha256:a76cb770e5c79b…`, tag `latest`), and one real ECS
Fargate task ran the full pipeline to completion: `report.pdf` (872792 B),
`assess.json` (22028 B), and `_run_meta.json` (633 B) all in
`s3://fishflow-dev-outputs-226996537797/outputs/smoke-fargate-01/`. **The
Fargate verdict matches subtask 05's local-docker verdict exactly** —
`not_fish_friendly`, confidence 0.3, screening_only True, sim_fidelity 0.7,
8 drivers (7 passed, 1 failed on outlet_attraction), 3 provisional-marked
(pocket_count_minimum, outlet_attraction, tke_tolerable_max). One real
cloud-config bug surfaced + fixed in flight: subtask 02 had scaffolded the
task-definition env vars with a `FISHFLOW_`-prefixed naming convention
(`FISHFLOW_INPUT_BUCKET`, `FISHFLOW_OUTPUT_BUCKET`) that didn't match the
entrypoint's actual contract (`INPUT_BUCKET`, `OUTPUT_BUCKET`). First task
exited code 2 in 66s on env validation; one-line SAM template edit + sam
deploy fixed it; second task succeeded in 190s wall-clock (44s cold pull +
~125s pipeline + ~20s deprovision — exactly within the spec's ~3:06
expectation). **Cost: $0.1447** of $0.20 cap (within ±2% of subtask 05's
$0.1420). The AWS delivery vehicle (ECR pull, Fargate scheduling, task-role
IAM, network egress to OpenRouter + Secrets Manager + S3) is **proven
end-to-end**.

## 2. Per-deliverable summary

| # | Deliverable | Status | Notes |
|---|---|---|---|
| A.1 | Local image still tagged `fishflow-dev-pipeline:local` | ✓ | 4.11 GB, 29 min old (subtask 05's rebuild) |
| A.2 | ECR auth via `get-login-password` | ✓ | one-shot login succeeded |
| A.3 | Tag matches task-def `image:` field | ✓ | confirmed `:latest` in both places before pushing — no STOP-and-ask needed |
| A.4 | `docker push` | ✓ | digest `sha256:a76cb770e5c79bd23fd11abaacda2e11cb084d56eb06a35b7d36b214e4658884`, 14 layers, push ~3-4 min |
| A.5 | ECR image visible | ✓ | `aws ecr list-images` shows `imageTag: latest` |
| B.6 | Fixtures copied to `inputs/smoke-fargate-01/` | ✓ | 3 files (sketch.stl 5084 B, input.json 771 B, _meta.json 84 B) |
| B.7 | Fixtures visible in S3 | ✓ | identical sizes/content to `smoke-01/` |
| C.8 | `aws ecs run-task` with REQUEST_ID override | ✓ (after fix) | first attempt failed env validation; second attempt launched cleanly via the same command after task-def env-var rename. taskArn `…/33fb8c353d0f4f9c861937a675b8b391` |
| C.9 | Poll task to STOPPED | ✓ | 190s total (PENDING 0-44s → RUNNING 44-169s → DEPROVISIONING 169-190s); 20s poll interval |
| C.10 | Inspect exit + stoppedReason | ✓ | container exitCode 0; stoppedReason "Essential container in task exited" |
| C.11 | CloudWatch logs (awslogs driver) | ✓ | stream `pipeline/pipeline/33fb8c353d0f4f9c861937a675b8b391`; full pipeline log captured + grepped (see §8 + §7) |
| D.12 | 3 outputs in S3 under `smoke-fargate-01/` | ✓ | report.pdf 872792 B, assess.json 22028 B, _run_meta.json 633 B |
| D.13 | `assess.json` verdict matches subtask 05 structurally | ✓ | every structural field identical; see §7 |
| D.14 | `_run_meta.json` carries Fargate-side telemetry | ✓ | region=us-west-2, zone=US-NW-BPAT, total_seconds 120.6 (vs subtask 05's 123.1 — within 2%) |
| D.15 | `report.pdf` valid + non-trivial | ✓ | "PDF document, version 1.7", 853 KB (vs subtask 05's 867 KB — within 2%) |

## 3. Files touched

| File | Edit | Reason |
|---|---|---|
| `deploy/iac/template.yaml` | `FISHFLOW_INPUT_BUCKET` → `INPUT_BUCKET` and `FISHFLOW_OUTPUT_BUCKET` → `OUTPUT_BUCKET` in the `PipelineTaskDefinition.ContainerDefinitions[0].Environment` block (one block, two pairs). Added a comment block explaining the alignment with the entrypoint's `RunEnv.from_environ()` contract. | First Fargate task exited code 2 because the env-var names that subtask 02 scaffolded into the task definition didn't match the names the entrypoint actually reads. See §4 — this is the spec's "deploy/ config gap" case (subtask 06 §3 explicitly permits documented deploy/ edits). |
| `dev/subtasks/_audit_note_subtask06_ecr_push_and_fargate_smoke.md` | created (this file) | mandated closing artifact |

**No `dev/` edits.** `git status dev/` should show only the new audit note (untracked); no modifications to tracked dev/ files.

## 4. Deviations from scope

### One in-flight `deploy/` edit (permitted + documented per spec §3)

Subtask 06's spec says: "should be NONE in dev/ or deploy/ (this subtask only
stages S3 fixtures and pushes a container image, no code edits). If you do
end up editing anything in deploy/ for a config gap, document it." The
template env-var rename is exactly that case:

- **Root cause:** subtask 02's SAM scaffolding wrote env-var names like
  `FISHFLOW_INPUT_BUCKET` (with the `FISHFLOW_` prefix used elsewhere for
  secret IDs + the OpenFOAM warning flag). The entrypoint code from the
  same subtask reads `INPUT_BUCKET` / `OUTPUT_BUCKET` (unprefixed). The
  mismatch went undetected because every prior smoke (subtasks 02-05) ran
  via `docker run` with manual `-e INPUT_BUCKET=…` flags that matched the
  entrypoint, not the task definition.
- **Why I aligned the task-def to the entrypoint, not vice versa:** the
  entrypoint + unit tests are the canonical contract (`deploy/tests/` pins
  the unprefixed names in 11 tests). Renaming the env vars in code would
  have required: edit run.py, edit 11 tests, rebuild + repush the 4 GB
  image (~10 min), update task-def. Renaming in the template was: 2 lines,
  `sam build && sam deploy` (~30s). Cheaper, surgically equivalent.
- **Validated by:** second Fargate task launched immediately after the
  deploy succeeded with `--task-definition fishflow-dev-pipeline` (no
  revision pin — picks latest, which was the patched one).

### Picked the first public subnet rather than load-balancing across all four

Default VPC has 4 public subnets (us-west-2a/b/c/d). For a single one-shot
Fargate task, picking the first deterministically (`subnet-0e29172e519406a62`,
us-west-2a) was simpler than enumerating all four into the awsvpcConfiguration.
For v2 production, the Router Lambda's `ecs.run_task` call should pass the
full subnet list so Fargate can place tasks across AZs. Out of subtask 06's
scope — flagged in §5.

### No deviations elsewhere

- No `dev/` writes (confirmed clean).
- No threshold edits, no biology-prompt edits, no mesh-quality changes.
- No new tests (this subtask is itself the integration test).
- No `--platform` mismatch hazard: the image was built `linux/amd64` per
  subtask 02; Fargate's default platform also `linux/amd64`. ✓.

## 5. Open questions / follow-ups

### Surfaced this subtask (new)

- **First Fargate-task failure pattern worth a lesson-learned.** The env-var
  naming gap between scaffold and entrypoint is exactly the class of bug
  that local-docker testing doesn't catch (because the `docker run` flags
  are different from the task-definition's `Environment` block). Suggested
  follow-up: add a `make verify-taskdef-env` or `deploy/tests/test_taskdef_env.py`
  that diffs the env-var names declared in `deploy/iac/template.yaml`'s
  `PipelineTaskDefinition` block against the names the entrypoint reads in
  `RunEnv.from_environ()`. Would have caught this in unit-test time.
- **Subnet enumeration.** The Router Lambda subtask (07) should pass all 4
  default-VPC public subnets in its `network-configuration` block so Fargate
  can place tasks across AZs. Hardcoding a single subnet (as this audit
  did) means an AZ outage would queue the task indefinitely.
- **No PlatformVersion pinned.** The task definition (and `run-task` call)
  used Fargate's default platform (LATEST). For reproducibility in v2,
  consider pinning `--platform-version 1.4.0` (or whatever stable version
  is current) so a Fargate platform upgrade doesn't change behavior
  silently.

### Carry-forwards from prior subtasks (still open)

- **`provisional_drivers_count: 0` in `_run_meta.verdict_summary`** —
  subtask 05 §5 already flagged this. The deploy-side entrypoint counts
  a structured boolean field on driver dicts that doesn't exist; the
  surfacing convention per HANDOFF.md §6 is `(*…provisional)` asterisks
  in `location_hint` + degraded `source_confidence`. Suggested fix
  (deploy/-side, trivial): change `extract_verdict_summary` in
  `deploy/handlers/pipeline/run.py` to count drivers whose `location_hint`
  contains "provisional". Could be folded into a hygiene subtask.
- **Orphaned `_failed` marker** at `s3://fishflow-dev-outputs-226996537797/outputs/smoke-01/_failed`
  (subtask 04's artifact, not cleared on subtask 05's success). Same hygiene
  subtask candidate: have the entrypoint delete `_failed` before uploading
  success artifacts.
- **`dev/scripts/foam.sh:33`** interactive docker wrapper. Persists from
  subtask 01's audit. Hygiene candidate.
- **Cosmetic doc drift**: `default.html.j2:661` still shows
  `<code>user_parameters.pool_count</code>`; HANDOFF.md §5 still has the
  old `~$0.05-0.07` cost anchor (§1 was refreshed). Both noted in subtask
  05's §5.

### Out of scope (next subtasks)

- **Router Lambda implementation + S3→Router event-notification wiring** —
  subtask 07.
- **`upload_url` + `result` API handler implementations** — subtask 08.
- **End-to-end via the deployed API** — subtask 09.
- **CloudWatch alarms tuning + log retention policies** — post-MVP.
- **Real ElectricityMap HTTP client** — post-MVP.

## 6. Paid-run accounting

| Item | Amount |
|---|---|
| Subtask budget cap | $0.20 |
| **Spent this subtask** | **$0.1447** |
| Headroom vs cap | $0.0553 |
| Retries needed | 1 (env-var mismatch; cost $0) |

Per-attempt detail:

| Attempt | Outcome | LLM call reached? | Cost |
|---|---|---|---|
| 1 (taskArn `…/fa304183b73e48afb6ffd122edc46d94`) | exit 2 at 66s on env validation (`INPUT_BUCKET`, `OUTPUT_BUCKET` missing) | no | $0.00 |
| 2 (taskArn `…/33fb8c353d0f4f9c861937a675b8b391`) | exit 0 at 190s; full pipeline green | yes | **$0.1447** |

Per-step LLM detail (from CloudWatch logs):

| Step | Model | Tokens | Cost |
|---|---|---|---|
| translate | `anthropic/claude-4.5-sonnet-20250929` | 11924 total | **$0.0660** |
| assess | `anthropic/claude-4.5-sonnet-20250929` | 23386 total | **$0.0787** |
| **subtotal** | | 35310 | **$0.1447** |

Fargate compute cost: negligible. The task ran for ~146s (RUNNING window
end - start) on `2 vCPU + 8 GB memory` Fargate sizing. At us-west-2's rate
of approximately $0.04048/vCPU-hr + $0.004445/GB-hr, that's
~$0.0033 vCPU + $0.0015 RAM = **~$0.0048** for the compute slice. Plus
$0 for the cold ECR pull (no cross-region data transfer). Negligible
relative to the LLM cost.

ECR storage: 4.11 GB in `fishflow-dev-pipeline:latest` at $0.10/GB-month =
~$0.014/day. One-time cost reflected here is essentially zero.

S3: 3 outputs landed in `outputs/smoke-fargate-01/` (~895 KB total). PUT
charges ~$0.00 at this volume.

### Cumulative session running total (subtasks 03 + 04 + 05 + 06)

| Subtask | Attempts | Cost |
|---|---|---|
| 03 | 3 (1 Haiku + 2 Sonnet translate-only) | ~$0.17 |
| 04 | 1 (Sonnet × 2) | ~$0.15 |
| 05 | 1 (Sonnet × 2, full green) | $0.1420 |
| 06 | 2 (1 env-fail at $0 + 1 Sonnet × 2 full green) | **$0.1447** |
| **session total** | **7** | **~$0.61** |

## 7. Fargate-vs-local-docker verdict comparison

Same fixtures (`smoke-01`'s sketch.stl + input.json + _meta.json, copied
under `smoke-fargate-01/` prefix). Same container image (same digest
delivered locally vs from ECR). Same deterministic verdict engine. Expected:
structural match.

| Field | Subtask 05 (local-docker, smoke-01) | Subtask 06 (Fargate, smoke-fargate-01) | Match? |
|---|---|---|---|
| `verdict.verdict` | `not_fish_friendly` | `not_fish_friendly` | ✓ |
| `verdict.screening_only` | True | True | ✓ |
| `verdict.confidence` | 0.3 | 0.3 | ✓ |
| `verdict.sim_fidelity` | 0.7 | 0.7 | ✓ |
| `scaffold_state` (top-level) | None | None | ✓ |
| drivers count | 8 | 8 | ✓ |
| drivers failed | 1 (outlet_attraction) | 1 (outlet_attraction) | ✓ |
| provisional-marked drivers (via `location_hint` asterisks) | 3 | 3 | ✓ |
| provisional driver names | pocket_count_minimum, outlet_attraction, tke_tolerable_max | pocket_count_minimum, outlet_attraction, tke_tolerable_max | ✓ identical set |
| outlet_attraction `source_confidence` | medium | medium | ✓ |
| outlet_attraction failure mode | strongest-band p95 V 1.794 < 2.40 m/s | strongest-band p95 V 1.794 < 2.40 m/s | ✓ |
| Pipeline wall-clock (in-container) | 123.1 s | 120.6 s | ✓ within 2% |
| LLM cost total | $0.1420 | $0.1447 | ✓ within 2% (sampling variance) |
| `report.pdf` size | 888111 B | 872792 B | ✓ within 2% |
| `assess.json` size | 20607 B | 22028 B | within 7% (LLM-prose variance; structural fields identical) |
| `_run_meta.json` size | 597 B | 633 B | within 6% (verdict_summary serialization unchanged) |

**No semantic differences detected between local-docker and Fargate
execution.** The deterministic verdict engine, the BYOM preprocessing, the
OpenFOAM solve outputs, and the biology-LLM prose all behave identically.
The minor token/cost/wall-clock deltas are within normal sampling +
Fargate-CPU-vs-local-CPU variance.

### Per-step timings comparison

| Step | st 05 (s) | st 06 (s) | Delta |
|---|---:|---:|---|
| translate | 28 | 28 | 0 |
| mesh | 25 | 26 | +1 |
| solve | 21 | 27 | +6 (Fargate 2 vCPU vs local Apple Silicon Rosetta — Fargate slightly slower for the OpenFOAM CPU loop) |
| render | 14 | 12 | -2 |
| assess | 21 | 22 | +1 |
| report | 7 | 4 | -3 |
| **total** | **123** | **120.6** | **-2.4** (net cancels) |

`solve` is the only step where the cloud CPU is meaningfully different from
the local CPU. Even so, the absolute change is 6s on a 27s baseline —
nowhere near a regression threshold.

## 8. How to verify

Run from repo root unless noted. Observed values in brackets.

**ECR image visible + tagged latest:**
```bash
aws ecr list-images --region us-west-2 --repository-name fishflow-dev-pipeline \
  --query 'imageIds' --output table
# [observed: digest sha256:a76cb770e5c79bd23fd11abaacda2e11cb084d56eb06a35b7d36b214e4658884, tag latest]
```

**Task-definition env-var contract aligned with entrypoint:**
```bash
aws ecs describe-task-definition --task-definition fishflow-dev-pipeline \
  --region us-west-2 \
  --query 'taskDefinition.containerDefinitions[0].environment' --output table
# [observed: INPUT_BUCKET, OUTPUT_BUCKET (unprefixed) + FISHFLOW_LLM_SECRET_ID + FISHFLOW_ALLOW_CHECKMESH_WARNINGS]
```

**Fixtures staged at the new prefix:**
```bash
aws s3 ls s3://fishflow-dev-inputs-226996537797/inputs/smoke-fargate-01/ \
  --region us-west-2
# [observed:
#   2026-05-16 21:27:14         84 _meta.json
#   2026-05-16 21:27:13        771 input.json
#   2026-05-16 21:27:12       5084 sketch.stl]
```

**Fargate task exit code:**
```bash
aws ecs describe-tasks --cluster fishflow-dev-pipeline \
  --tasks arn:aws:ecs:us-west-2:226996537797:task/fishflow-dev-pipeline/33fb8c353d0f4f9c861937a675b8b391 \
  --region us-west-2 \
  --query 'tasks[0].{lastStatus:lastStatus, stoppedReason:stoppedReason, exitCode:containers[0].exitCode}' \
  --output json
# [observed:
#   lastStatus: STOPPED
#   stoppedReason: Essential container in task exited
#   exitCode: 0]
```

**Outputs in S3:**
```bash
aws s3 ls s3://fishflow-dev-outputs-226996537797/outputs/smoke-fargate-01/ \
  --region us-west-2
# [observed:
#   2026-05-16 21:39:11        633 _run_meta.json
#   2026-05-16 21:39:11      22028 assess.json
#   2026-05-16 21:39:11     872792 report.pdf]
```

**Structural verdict match vs subtask 05:**
```bash
aws s3 cp s3://fishflow-dev-outputs-226996537797/outputs/smoke-fargate-01/assess.json /tmp/sfa.json --region us-west-2
python3 -c "
import json
v = json.load(open('/tmp/sfa.json'))
verdict = v['verdict']
print('verdict:', verdict['verdict'],
      'conf:', verdict['confidence'],
      'screening_only:', verdict['screening_only'],
      'sim_fidelity:', verdict['sim_fidelity'],
      'scaffold_state:', v.get('scaffold_state'))
print('drivers:', len(verdict['drivers']))
prov = [d['threshold_name'] for d in verdict['drivers']
        if 'provisional' in d.get('location_hint','').lower()]
print('provisional:', prov)
"
# [observed:
#   verdict: not_fish_friendly conf: 0.3 screening_only: True sim_fidelity: 0.7 scaffold_state: None
#   drivers: 8
#   provisional: ['pocket_count_minimum', 'outlet_attraction', 'tke_tolerable_max']]
```

**Cost summary in CloudWatch logs:**
```bash
aws logs get-log-events \
  --log-group-name /aws/ecs/fishflow-dev-pipeline \
  --log-stream-name pipeline/pipeline/33fb8c353d0f4f9c861937a675b8b391 \
  --region us-west-2 \
  --query 'events[*].message' --output text \
  | tr '\t' '\n' | grep -E "Pipeline cost|TOTAL:|Translate:.*tok|Assess:.*tok|pipeline complete" | tail -10
# [observed:
#       Pipeline cost:     $0.1447 (LLM only)
#   ── Pipeline cost ───────────────────────────────────────
#       Translate: $0.0660 (11924 tok)
#       Assess:    $0.0787 (23386 tok)
#       TOTAL:     $0.1447 (35310 tok)
#   pipeline complete request_id=smoke-fargate-01 verdict=not_fish_friendly total_seconds=120.6]
```

**`dev/` is untouched:**
```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS && git status dev/
# [expected: only dev/subtasks/_audit_note_subtask06_ecr_push_and_fargate_smoke.md is new;
#  no modifications to tracked files]
```

**`deploy/iac/template.yaml` change is the env-var rename only:**
```bash
git diff deploy/iac/template.yaml | head -30
# [expected: -FISHFLOW_INPUT_BUCKET / +INPUT_BUCKET pair,
#  -FISHFLOW_OUTPUT_BUCKET / +OUTPUT_BUCKET pair,
#  + the explanatory comment block]
```

---

Audit note: dev/subtasks/_audit_note_subtask06_ecr_push_and_fargate_smoke.md
