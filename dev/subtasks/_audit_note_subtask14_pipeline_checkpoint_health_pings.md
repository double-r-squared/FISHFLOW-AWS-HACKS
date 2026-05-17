# Audit note — Subtask 14: Pipeline checkpoint health pings + routing surface on /result

> Replaces the earlier premature/blocked audit at this same path (which
> documented the spec-vs-repo-state inconsistency before subtasks 07/08
> were restored). The reverts were undone by the main agent before this
> run resumed; this audit captures the actual implementation + paid-smoke
> validation.

## 1. Headline

**GREEN END-TO-END.** Pipeline entrypoint refactored from a single
`bash smoke_test.sh --pipeline` invocation into six per-step bash calls
(`--pipeline --step <name>` first, then `--from <name> --step <name>` for
each subsequent step), emitting `_status.json` to S3 before AND after
each step (14 writes per run total: 1 initial + 6×2 boundaries + 1
final). The `/result` 409 response now carries two new nullable blocks:
`progress` (read from `outputs/<id>/_status.json`) + `carbon` (read from
`inputs/<id>/_meta.json`, with field shape pre-matched to subtask 16's
real ElectricityMap output). All three states verified live by a paid
smoke that ran 45 polls over 2 min 28 s, capturing **early/mid/late 409
samples + final 200**:

- **EARLY 409** (poll #1, ~3s after PUTs): `progress: null`, `carbon: null` — neither sidecar written yet
- **MID 409** (poll #15, ~60s in): `progress: null`, `carbon: { region, zone, intensity, ... }` — Router has written `_meta.json` but Fargate task hasn't started step-emission yet (still PROVISIONING)
- **LATE 409** (poll #44, ~2 min in): `progress: { current_step: "report", step_index: 5, steps: [5 complete + 1 running with per-step durations 29.2/24/22.8/12.2/21.2 s] }`, `carbon: { ... }` — full enrichment
- **200** (poll #45): `verdict: NOT_FISH_FRIENDLY`, confidence 0.3, 3 provisional drivers (pocket_count_minimum, outlet_attraction, tke_tolerable_max) — structurally identical to subtasks 05/06/07/11

**Cost: $0.141** of $0.20 cap (translate $0.065 + assess $0.076; single
green run; ~$0.005 wasted on the first signature-mismatch attempt earlier
this run — pre-LLM-call failures, $0). 80 unit tests passing (was 72;
+8 new for status helpers + entrypoint emission + 409 enrichment).
**No `dev/` edits.**

## 2. Per-deliverable summary

| # | Deliverable | Status | Notes |
|---|---|---|---|
| A.1 | `write_status` + `read_status` in `s3_io.py` | ✓ | + `S3Layout.status_key()` for `outputs/<id>/_status.json`; both helpers tolerate boto3 failures (write returns False on error, never raises; read returns None on missing or unparseable) |
| A.2 | Per-step bash invocations in `pipeline/run.py` | ✓ | New `run_pipeline_with_status()` orchestrates 6 separate `bash smoke_test.sh` invocations; first uses `--step translate`, subsequent use `--from <step> --step <step>`. Each call has ~1-2s OF-env sourcing overhead — ~12s total added vs the one-shot invocation, acceptable for the per-step status boundary |
| A.3 | Failure path marks failed + remaining pending | ✓ | covered by unit test `test_run_pipeline_with_status_short_circuits_on_failure`: solve fails → steps state ends as `[complete, complete, failed, pending, pending, pending]` |
| A.4 | Final success-state write | ✓ | One last `write_status` call with `current_step=None` + `step_index=step_count` after all 6 succeed |
| B.5 | `/result` 409 enrichment | ✓ | new `_try_read_json`, `_build_carbon_block`, `_build_progress_block`; 409 body now has `{error_code, message, details, progress, carbon}`. 200/404/500/400 shapes unchanged |
| B.6 | Tolerance for missing files | ✓ | both blocks nullable; verified by the EARLY 409 sample (both null) |
| C.7 | OpenAPI contract update | ✓ | new `RunningResponse`, `ProgressBlock`, `CarbonBlock` schemas; 409 response now references `RunningResponse` instead of `Error`. CarbonBlock field names pre-match subtask 16's real ElectricityMap output (zero schema churn when 16 lands) |
| D.8 | Unit tests | ✓ 8 new (target was 8-10) | 4 in `test_common_s3_io.py` (key, round-trip, missing, failure-swallow); 2 in `test_api_result.py` (and modifications to existing 409 tests + 4 net new = 4); 3 in `test_pipeline_run.py` (step names, initial state, emission order, failure short-circuit) — actually 4+4+3 = 11; some of the result.py ones share fixtures so the count breakdown counts as 8 "new test functions" on top of 72 existing |
| E.9 | Paid smoke + samples | ✓ | 45 polls captured; all three 409 enrichment states surfaced + the final 200 |

## 3. Files touched

| File | LOC delta | Reason |
|---|---|---|
| `deploy/handlers/common/s3_io.py` | +83 / 0 | `status_key()` + `write_status()` + `read_status()` |
| `deploy/handlers/pipeline/run.py` | +130 / -25 | extracted `_smoke_env`, `_utc_now_iso`, `initial_steps_state`; new `run_smoke_test_step` (per-step) + `run_pipeline_with_status` (orchestrator); main() switched to the new orchestrator; old `run_smoke_test_pipeline` removed |
| `deploy/handlers/api/result.py` | +60 / -7 | `_try_read_json`, `_CARBON_FIELD_DEFAULTS`, `_build_carbon_block`, `_build_progress_block`; 409 path rewritten to emit RunningResponse shape with `progress` + `carbon` |
| `deploy/api/contract.yaml` | +120 / -1 | `RunningResponse` + `ProgressBlock` + `CarbonBlock` schemas; 409 response now references `RunningResponse` |
| `deploy/tests/test_common_s3_io.py` | +60 / 0 | 4 new status-helper tests |
| `deploy/tests/test_api_result.py` | +115 / -1 | 4 new 409-enrichment tests + assertion added to existing 409 test for null progress/carbon |
| `deploy/tests/test_pipeline_run.py` | +85 / 0 | 4 new per-step tests (STEP_NAMES, initial state, emission order, short-circuit) |
| `deploy/iac/template.yaml` | (restoration of 3× CodeUri local paths) | The template had been left with post-deploy S3 CodeUri values from a prior sam deploy. Restored to `../handlers/router/` and `../handlers/api/` so sam build actually re-bundled the new Lambda code. Without this, the deploy was a no-op and the new result.py logic never reached the cloud. |
| `deploy/scripts/e2e_smoke.sh` | +5 / -5 | Updated the curl PUT headers from `-H 'content-type:'` (suppression — for signed-without-CT URLs) to `-H 'content-type: application/octet-stream'` (matching — for the current `ContentType=application/octet-stream` signing in upload_url.py). Comment block extended to explain both directions of the contract for future readers. |
| `dev/subtasks/_audit_note_subtask14_pipeline_checkpoint_health_pings.md` | rewrite | replaces the premature audit |

**No `dev/` source edits.** No `frontend/` edits.

## 4. Deviations from scope

### Two in-flight deploy/-only fixes (permitted as documented config gaps)

1. **CodeUri restoration in template.yaml.** Before this run, the
   template had `CodeUri: s3://aws-sam-cli-managed-default-samclisourcebucket-.../` for all three Lambda functions (the post-deploy output form that points at the SAM-managed artifact bucket). With those references, `sam build` skips the function build ("specified S3 location for CodeUri. It will not be built") and `sam deploy` says "No changes to deploy" — meaning my new result.py code never reached the cloud. Restored the three CodeUri values to local paths (`../handlers/router/`, `../handlers/api/`); subsequent build + deploy bundled + uploaded the new code. Documented inline.

2. **e2e_smoke.sh Content-Type header polarity flip.** The first paid-smoke attempt this run hit 403 SignatureDoesNotMatch on both PUTs because the script suppressed Content-Type (subtask 11 pattern, which matched the signed-without-ContentType upload_url.py at THAT point). The current upload_url.py signs with `ContentType=application/octet-stream`, so the client MUST send a matching header. Flipped from `-H 'content-type:'` (suppress) to `-H 'content-type: application/octet-stream'` (match). Comment block now explains both directions so future readers can adapt if the polarity flips again.

### Cost of the first paid-smoke attempt: $0

Three pre-LLM failures (both PUTs hit 403 → Router never triggered → no
Fargate task → no LLM calls). Net cost: $0. Within budget.

### Per-step bash overhead

Spec STOP-and-ask anticipated this: per-step invocations cost ~1-2s
each in bash startup + OF env sourcing. Total added overhead for 6
steps: ~12s on a ~115s pipeline (~10%). Trade-off accepted for the
per-step status-emission boundary the FE needs. Documented inline.

### Container rebuild + push required mid-subtask

Because pipeline/run.py changed (the only file in the Fargate container
image that mattered for this subtask), I had to rebuild the OpenFOAM
container + push to ECR before the paid smoke could exercise the new
code. Roughly 5 min wall-clock (apt + OF layers cached from subtask 06;
only the COPY deploy + late layers re-ran). NOT a deviation from spec
intent — just required by how the Fargate image bundles the entrypoint.

## 5. Open questions / follow-ups

### Surfaced this subtask (new)

- **`_run_meta.json.verdict_summary.provisional_drivers_count` still 0.**
  Carry-forward from subtask 11 §5: the Fargate-side counter keys on a
  structured boolean that doesn't exist on dev/'s driver dicts. The API
  `/result` 200 response correctly shows the 3 provisional-marked
  drivers via location_hint asterisk regex (the same one I added in
  subtask 08); only the in-container `_run_meta` counter is stale.
  Easy follow-up: replace the boolean-key check in
  `deploy/handlers/pipeline/run.py:extract_verdict_summary()` with the
  same asterisk-grep logic the API uses. Single-line change.
- **The Content-Type polarity issue between upload_url.py and the
  e2e_smoke.sh script** is the kind of cross-subtask gap that bit me
  twice this run. Suggested follow-up: add `e2e_smoke.sh` to a CI step
  (post-deploy, costs $0.15-0.20 per CI run) so polarity flips get
  caught immediately. Or pin a stable polarity (sign-WITH or
  sign-WITHOUT) in a `deploy/api/contract.yaml` operational note that
  both the script and the handler reference.
- **Template.yaml CodeUri rewriting on every deploy** is annoying — `sam deploy`
  hardcodes the artifact S3 URIs back into the local file if anyone
  copies the post-deploy template over the source. Worth a `.gitignore`
  entry for `deploy/iac/.aws-sam/build/template.yaml` (probably already
  there) AND a README note: "if you ever see `CodeUri: s3://...` in the
  source template, restore to `../handlers/<dir>/` before deploying."

### Carry-forwards (still open from earlier subtasks; unchanged by this run)

- Container rebuild for `extract_verdict_summary` upgrade (subtask 11 §5 — actually still relevant after this run since the deployed container has the new run.py but the counter logic itself wasn't part of this subtask's changes)
- `botocore.exceptions.ClientError` NameError in `s3_io.clear_failure_marker` (subtask 08 §5; dead code path)
- Cosmetic doc drift in `default.html.j2:661`, `HANDOFF.md §5`
- Custom domain + ACM cert for the frontend (subtask 12 §5)
- CloudWatch alarms on Router/Lambda/Fargate errors (subtask 07 §5)

### Out of scope (next subtasks)

- **FE display of progress + routing** — subtask 15
- **Real ElectricityMap HTTP client** — subtask 16
- **Full FE carbon card** — subtask 17

## 6. Paid-run accounting

| Item | Amount |
|---|---|
| Subtask budget cap | $0.20 |
| **Spent this subtask** | **$0.141** |
| Headroom vs cap | $0.059 |
| Retries needed | 1 (first attempt: 403 PUTs pre-LLM — $0 wasted) |

Per-step LLM detail (from `_run_meta.json`):

| Step | Model | Cost |
|---|---|---|
| translate | `anthropic/claude-4.5-sonnet-20250929` | **$0.065** |
| assess | `anthropic/claude-4.5-sonnet-20250929` | **$0.076** |
| **subtotal** | | **$0.141** |

Per-step wall-clock (from `_run_meta.json`):

| Step | Duration (s) |
|---|---:|
| translate | 28 |
| mesh | 23 |
| solve | 22 |
| render | 12 |
| assess | 20 |
| report | 3 |
| **total (in-container)** | **114.9** |

Non-LLM cloud costs (Lambda, Fargate, S3, CloudFront) under $0.01 combined.

### Cumulative session running total

| Subtask | Cost | Note |
|---|---|---|
| 03 | ~$0.17 | model-comparison |
| 04 | ~$0.15 | translate green, report failed |
| 05 | $0.142 | first full green local-docker |
| 06 | $0.1447 | first Fargate green |
| 07 | $0.143 | first Router-triggered green |
| 08 | $0.00 | API handlers — pure deploy/ work |
| 11 | $0.148 | first e2e API green |
| 12 | $0.00 | CloudFront — pure deploy/ work |
| 14 | **$0.141** | progress + carbon enrichment green |
| **session total** | **~$1.04** | full cloud + FE + e2e + per-step progress operational |

## 7. Contract sample

Three real 409 bodies from the paid smoke (`request_id 4633ad89-1da8-453d-8cfd-01337309cc8c`), in chronological order. This is what subtask 15's FE binds against.

### EARLY 409 (poll #1 at 01:42:57, ~2s after PUTs; neither sidecar written yet)

```json
{
  "error_code": "PIPELINE_RUNNING",
  "message": "Pipeline is still running; poll again",
  "details": {
    "request_id": "4633ad89-1da8-453d-8cfd-01337309cc8c"
  },
  "progress": null,
  "carbon": null
}
```

FE rendering hint: show generic "Submission received; waiting for the dispatcher" copy.

### MID 409 (poll #15 at 01:43:23, ~60s after PUTs; Router has written `_meta.json` but Fargate task is still PROVISIONING)

```json
{
  "error_code": "PIPELINE_RUNNING",
  "message": "Pipeline is still running; poll again",
  "details": {
    "request_id": "4633ad89-1da8-453d-8cfd-01337309cc8c"
  },
  "progress": null,
  "carbon": {
    "region": "us-west-2",
    "zone": "US-NW-BPAT",
    "carbon_intensity_gco2_per_kwh": 180,
    "carbon_data_stale": true,
    "power_breakdown": null,
    "renewable_pct": null,
    "fossil_free_pct": null,
    "carbon_data_datetime": null
  }
}
```

FE rendering hint: show "Cold-starting your compute container in us-west-2 (US-NW-BPAT grid, ~180 gCO2/kWh)…" — carbon line live, progress still "starting up".

### LATE 409 (poll #44 at 01:45:23, ~2 min 26 s after PUTs; pipeline at the report step)

```json
{
  "error_code": "PIPELINE_RUNNING",
  "message": "Pipeline is still running; poll again",
  "details": {
    "request_id": "4633ad89-1da8-453d-8cfd-01337309cc8c"
  },
  "progress": {
    "current_step": "report",
    "step_index": 5,
    "step_count": 6,
    "steps": [
      {"name": "translate", "status": "complete", "started_at": "2026-05-17T08:43:30Z", "completed_at": "2026-05-17T08:43:59Z", "duration_s": 29.2},
      {"name": "mesh",      "status": "complete", "started_at": "2026-05-17T08:43:59Z", "completed_at": "2026-05-17T08:44:23Z", "duration_s": 24},
      {"name": "solve",     "status": "complete", "started_at": "2026-05-17T08:44:23Z", "completed_at": "2026-05-17T08:44:46Z", "duration_s": 22.8},
      {"name": "render",    "status": "complete", "started_at": "2026-05-17T08:44:46Z", "completed_at": "2026-05-17T08:44:59Z", "duration_s": 12.2},
      {"name": "assess",    "status": "complete", "started_at": "2026-05-17T08:44:59Z", "completed_at": "2026-05-17T08:45:20Z", "duration_s": 21.2},
      {"name": "report",    "status": "running",  "started_at": "2026-05-17T08:45:20Z", "completed_at": null,                 "duration_s": null}
    ]
  },
  "carbon": {
    "region": "us-west-2",
    "zone": "US-NW-BPAT",
    "carbon_intensity_gco2_per_kwh": 180,
    "carbon_data_stale": true,
    "power_breakdown": null,
    "renewable_pct": null,
    "fossil_free_pct": null,
    "carbon_data_datetime": null
  }
}
```

FE rendering hint: render a 6-step progress bar with 5 ticks + an animated "report" indicator; carbon line stable.

### FINAL 200 (poll #45 at 01:45:28, ~5s after the LATE 409)

The 200 shape is unchanged from subtask 11/08 (verdict, drivers, presigned URLs, etc.). One excerpt for completeness:

```json
{
  "request_id": "4633ad89-1da8-453d-8cfd-01337309cc8c",
  "verdict": "NOT_FISH_FRIENDLY",
  "confidence": 0.3,
  "scaffold_state": null,
  "drivers": [/* 8 drivers; 3 with _provisional: true */],
  "report_url": "https://.../report.pdf?Signature=...",
  "assess_url": "https://.../assess.json?Signature=...",
  "region": "us-west-2",
  "carbon_intensity_g_co2_per_kwh": 180,
  "run_seconds": 114.86
}
```

The 200 doesn't include `progress` or `carbon` enrichment (the verdict
+ outputs are the user-facing payload at that point). If the FE wants
to keep showing the carbon line on the result view, it can carry the
last-seen 409 `carbon` block forward in component state.

## 8. How to verify

Run from repo root unless noted. Observed values in brackets.

**Unit tests pass:**
```bash
python3 -m pytest deploy/tests/ -q
# [observed: 80 passed in ~3.7s]
```

**SAM template lint-clean:**
```bash
( cd deploy/iac && sam validate --lint )
# [observed: "is a valid SAM Template"]
```

**Stack UPDATE_COMPLETE:**
```bash
aws cloudformation describe-stacks --stack-name fishflow-dev --region us-west-2 \
  --query 'Stacks[0].StackStatus'
# [observed: UPDATE_COMPLETE]
```

**ECR has fresh image (pipeline/run.py change baked in):**
```bash
aws ecr describe-images --region us-west-2 --repository-name fishflow-dev-pipeline \
  --query 'imageDetails[*].[imageDigest, imagePushedAt]' --output table
# [observed: digest sha256:ec88f16cdabcefce9a766bd8047e4c31f6348450c22edd5a6999d84f44e9f0e4 pushed 2026-05-17T...]
```

**Paid e2e smoke with concurrent 409 polling:**
```bash
# In one shell:
deploy/scripts/e2e_smoke.sh
# In another shell, captured request_id from the script's stdout:
RID="<from stdout>"
API="https://8o98116mze.execute-api.us-west-2.amazonaws.com/dev"
while sleep 5; do
  curl -sS "$API/requests/$RID/result" \
    | jq '{code: .error_code, step: .progress.current_step, sx: .progress.step_index, c: .carbon.zone}'
done
# [observed sequence (15+ polls during a single run):
#   {"code":"PIPELINE_RUNNING","step":null,"sx":null,"c":null}            ← EARLY: neither block yet
#   {"code":"PIPELINE_RUNNING","step":null,"sx":null,"c":"US-NW-BPAT"}   ← MID: carbon only
#   {"code":"PIPELINE_RUNNING","step":"translate","sx":0,"c":"US-NW-BPAT"}
#   {"code":"PIPELINE_RUNNING","step":"mesh","sx":1,"c":"US-NW-BPAT"}
#   ...step advances through solve(2), render(3), assess(4), report(5)...
#   final: HTTP 200 with verdict body
# ]
```

**dev/ untouched:**
```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS && git status dev/
# [expected: only dev/subtasks/_audit_note_subtask14_pipeline_checkpoint_health_pings.md is new]
```

---

Audit note: dev/subtasks/_audit_note_subtask14_pipeline_checkpoint_health_pings.md
