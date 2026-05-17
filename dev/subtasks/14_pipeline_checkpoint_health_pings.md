# Subtask 14 — Pipeline checkpoint health pings + routing surface on /result

- **Role:** AWS agent
- **Estimated cost:** $0.20 cap (one paid smoke ~$0.18 to verify real status emits end-to-end).
- **Estimated effort:** 1-1.5 hours (S3 status writes + result-endpoint enrichment + contract + tests + paid smoke).

## Goal

Surface real per-step pipeline progress to the FE during the long
~3-minute run. Pipeline entrypoint writes `_status.json` to S3 after
every step start + completion (6 steps: translate → mesh → solve →
render → assess → report). The `/result` endpoint enriches its 409
"running" response with two blocks: `progress` (step list with status
+ durations) and `carbon` (region + zone + intensity from `_meta.json`,
already populated by the Router at trigger time). The FE (subtask 15)
plugs the 409 body into a real progress indicator + a routing line on
the loading screen.

**Simplest approach** (per the "one-shot easily" framing):
- Storage: S3 sidecar `_status.json`, overwritten on each transition
- Granularity: 6 top-level steps; per-step duration; no sub-steps; no
  heartbeat
- Polling shape: enrich the existing 409 body on `/result` (no new
  endpoint)

## Hard constraints (DO NOT VIOLATE)

- **Strictly `deploy/`.** No `dev/` source edits, no `frontend/` edits.
  The FE side is subtask 15.
- **Backward-compatible additions only.** The 409 body gets new
  `progress` + `carbon` fields; existing 200/404/500 shapes unchanged.
- **No new infrastructure.** No DynamoDB, no SQS, no WebSocket. S3
  sidecar reuses the existing output bucket.
- **Paid budget cap $0.20.** One full pipeline = ~$0.18.
- **No threshold edits, no agent-prompt edits.**
- **Preserve `_provisional` + `scaffold_state` flags** transitively
  (this subtask doesn't touch verdict generation).
- **DO NOT TOUCH `deploy/handlers/api/upload_url.py`'s ContentType-in-
  presigned-URL contract.** Both presigned PUT URLs are generated with
  `Params={..., "ContentType": "application/octet-stream"}` because S3
  V4 signature validation includes Content-Type when the browser sends
  one (which XHR does automatically). FE `client.ts:uploadToPresigned`
  sets a matching `Content-Type: application/octet-stream` header on
  the PUT. Server + client are coupled; removing the ContentType from
  EITHER side returns HTTP 403 SignatureDoesNotMatch on uploads. If
  the subtask incidentally touches upload_url.py (e.g., adding response
  fields), the existing ContentType params MUST be preserved verbatim.
- **`_status.json` MUST be eventually consistent.** S3 PutObject is
  read-after-write consistent for new objects + overwrites — fine for
  our polling rate (every 3s from FE).

## STOP-and-ask triggers

- **Pipeline can't easily emit step transitions** (e.g., smoke_test.sh
  has no step-completion hook). Two options surface: (1) wrap each
  step's smoke_test.sh invocation in a Python wrapper that emits
  pre/post status writes; (2) modify smoke_test.sh to call a status
  emitter. **(2) is a `dev/` edit and out of scope for this
  AWS-agent subtask** — surface for cross-role authorization rather
  than silently expanding scope.
- **`_status.json` write fails mid-pipeline** (S3 outage, IAM gap).
  Should the pipeline continue (best-effort) or hard-fail? Spec lean:
  best-effort — the status block is decorative; pipeline correctness
  trumps progress visibility.

## Files to read before starting

- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/HANDOFF.md` — esp. §3, §9
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/knowledge/agents/aws/aws.md` — your role primer
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/handlers/pipeline/run.py` — entrypoint where step transitions land
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/handlers/api/result.py` — assembles the API response
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/handlers/common/s3_io.py` — existing S3 helpers
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/api/contract.yaml` — schema you extend
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/handlers/router/handler.py` — Router writes `_meta.json` you read for the carbon block

Verify each path. STOP on any miss.

## Concrete deliverables

### Group A — `_status.json` emission

1. **Define the status-file shape** (write helper functions in
   `deploy/handlers/common/s3_io.py`):
   ```python
   def write_status(layout, request_id, *, current_step, step_index, step_count, steps): ...
   def read_status(layout, request_id) -> dict | None: ...   # None if missing
   ```
   `steps` is a list of dicts:
   ```json
   [
     {"name": "translate", "status": "complete", "started_at": "...", "completed_at": "...", "duration_s": 28.0},
     {"name": "mesh",      "status": "complete", "started_at": "...", "completed_at": "...", "duration_s": 25.0},
     {"name": "solve",     "status": "running",  "started_at": "...", "completed_at": null,   "duration_s": null},
     {"name": "render",    "status": "pending",  "started_at": null,  "completed_at": null,   "duration_s": null},
     {"name": "assess",    "status": "pending",  "started_at": null,  "completed_at": null,   "duration_s": null},
     {"name": "report",    "status": "pending",  "started_at": null,  "completed_at": null,   "duration_s": null}
   ]
   ```
   `status` values: `pending` | `running` | `complete` | `failed`.

2. **Update `deploy/handlers/pipeline/run.py`** to emit `_status.json`
   before AND after each step. Pattern:
   ```python
   STEP_NAMES = ["translate", "mesh", "solve", "render", "assess", "report"]
   # before any step runs:
   write_status(layout, rid, current_step="translate", step_index=0, step_count=6,
                steps=[{"name": n, "status": "pending", ...} for n in STEP_NAMES])
   # at each step boundary, update the relevant entry's status + timestamps + duration_s
   ```
   The pipeline currently runs all steps inside `bash smoke_test.sh
   --pipeline`. Wrapping each step's bash invocation in a Python wrapper
   that emits pre/post status writes is the cleanest path. If
   smoke_test.sh has to be modified, STOP and surface (see STOP-and-ask).

3. **On step failure**, mark the running step `failed` + remaining
   steps stay `pending`. Pipeline exits as before; result endpoint
   sees the failed status next time it polls.

4. **On final success**, all steps marked `complete`. The 200
   response path doesn't need status (it has the verdict + outputs);
   but the final `_status.json` should still be written for
   debuggability.

### Group B — `/result` 409 enrichment

5. **Update `deploy/handlers/api/result.py`** so when the response is
   409 (running), the body includes:
   ```json
   {
     "error_code": "PIPELINE_RUNNING",
     "message": "Pipeline still running",
     "progress": {  ← read from outputs/<id>/_status.json; null if not yet written
       "current_step": "solve",
       "step_index": 3,
       "step_count": 6,
       "steps": [...]
     },
     "carbon": {    ← read from inputs/<id>/_meta.json (Router writes this at trigger)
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
   The `carbon` block uses the values the Router put in `_meta.json`.
   Today those are hardcoded; subtask 16 makes them live. The carbon
   field names match what subtask 16 will produce — so when 16 lands,
   no `result.py` change needed.

6. **Tolerance for missing files:** if `_status.json` not yet written,
   `progress: null`. If `_meta.json` not yet written (very early
   poll, pre-Router), `carbon: null`. FE handles all sub-states.

### Group C — Contract update

7. **Update `deploy/api/contract.yaml`**:
   - Define a new `RunningResponse` schema for the 409 body with
     `error_code`, `message`, `progress` (nullable), `carbon` (nullable)
   - Define `ProgressBlock` schema with the step-list shape
   - Define `CarbonBlock` schema with all 8 fields above (matches
     subtask 16's eventual output exactly)
   - Reference `RunningResponse` from the 409 response in /result

### Group D — Tests

8. **Tests:**
   - `deploy/tests/test_common_s3_io.py` — add ~3 tests for
     `write_status` + `read_status` happy + missing-file paths.
   - `deploy/tests/test_pipeline_run.py` — extend with ~3 tests for
     the step-transition emission (mock subprocess + verify
     `write_status` called with expected args at each boundary).
   - `deploy/tests/test_api_result.py` — extend with ~4 tests for the
     409 response shape: (a) status + meta present, (b) status missing,
     (c) meta missing, (d) both missing.
   - Existing 72 tests must still pass.

### Group E — Paid smoke validation

9. Run `deploy/scripts/e2e_smoke.sh` and capture intermediate /result
   polls. Confirm:
   - Early polls (before status emitted) → 409 with `progress: null`,
     `carbon: { ... hardcoded values ... }` (Router wrote _meta.json
     by now).
   - Mid-pipeline polls → 409 with `progress.current_step` advancing
     through the 6 steps + `carbon` unchanged.
   - Final 200 → unchanged from current behavior.

## Acceptance gate

```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS

# 1. Tests
python3 -m pytest deploy/tests/ -q
# expected: 80+ tests passing (was 72; +8-10 new)

# 2. SAM lint
( cd deploy/iac && sam validate --lint )

# 3. Stack UPDATE_COMPLETE
aws cloudformation describe-stacks --stack-name fishflow-dev --region us-west-2 \
  --query 'Stacks[0].StackStatus'

# 4. Paid smoke + status polling
deploy/scripts/e2e_smoke.sh &
# in another shell or background, capture progress poll output:
SMOKE_RID=<from e2e_smoke.sh stdout>
while sleep 5; do
  curl -fsS https://8o98116mze.execute-api.us-west-2.amazonaws.com/dev/requests/$SMOKE_RID/result \
    | jq '{code: .error_code, step: .progress.current_step, sx: .progress.step_index, c: .carbon.zone}'
  done
# expected: see step_index advance 0 → 5 across polls; verdict at end
```

## Out of scope (next subtasks)

- **FE display of progress + routing** — subtask 15 (parallel,
  builds against this subtask's contract)
- **Real ElectricityMap data** — subtask 16 (replaces hardcoded
  values; same field names so 14+15 don't need changes)
- **Full FE carbon card** — subtask 17 (after 16)
- **Sub-step granularity** (e.g., snappyHexMesh distinct from
  blockMesh inside "mesh") — deferred
- **WebSocket / SSE push** — polling is fine for ≤3min pipelines

## Closing report

Write audit note at `dev/subtasks/_audit_note_subtask14_pipeline_checkpoint_health_pings.md`.

Required sections:

1. **Headline** — status emission working end-to-end, sample 409
   response shape, paid-smoke cost.
2. **Per-deliverable summary** — table.
3. **Files touched** — paths + LOC delta + reason. Expected: only
   `deploy/` files.
4. **Deviations from scope** — anything outside the spec.
5. **Open questions / follow-ups** — concretely named.
6. **Paid-run accounting** — actual $ spent vs $0.20 cap.
7. **Contract sample** — paste a real 409 response from the paid
   smoke at three points in time (early, mid, late). This is what
   subtask 15's FE renders against.
8. **How to verify** — acceptance-gate block with observed output.

Final line of run: print
`Audit note: dev/subtasks/_audit_note_subtask14_pipeline_checkpoint_health_pings.md`.
