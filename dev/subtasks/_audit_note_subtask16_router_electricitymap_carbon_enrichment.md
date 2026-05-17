# Audit note — Subtask 16: Router carbon enrichment via live ElectricityMap

## 1. Headline

**LIVE END-TO-END.** Router now calls ElectricityMap on every trigger
and writes a fully-populated carbon block into `_meta.json`; failure
path verified separately via live Secrets Manager key-rotation.
**Live observed (BPAT zone, sandbox-mode data — see §7):**
`carbon_intensity_gco2_per_kwh: 30`, `renewable_pct: 77`,
`fossil_free_pct: 98`, top sources `hydro 72.94% / wind 16.89% /
nuclear 7.51%`, `carbon_data_stale: false`. **Fallback observed
(bogus key rotation):** `carbon_intensity_gco2_per_kwh: 180`,
`power_breakdown: null`, `renewable_pct: null`, `fossil_free_pct: null`,
`carbon_data_datetime: null`, `carbon_data_stale: true` — Router still
launched the Fargate task (correctness trumps freshness; stopped at
PROVISIONING for zero LLM cost). Lambda bundle worked first try AFTER
re-applying the subtask-08 import-idiom (try-relative-fallback-absolute)
to handler.py's new `from . import electricitymap_client` — caught in
the first paid attempt + fixed in flight. **Cost: $0.141** of $0.30 cap
(one green paid run + free failure-path proof + zero-cost aborted task
+ zero-cost import-error retry). 92 unit tests passing (was 80; +12
new across the client + Router live/fallback paths).

## 2. Per-deliverable summary

| # | Deliverable | Status | Notes |
|---|---|---|---|
| A.1 | `deploy/handlers/router/electricitymap_client.py` | ✓ | ~160 LOC; stdlib urllib (no new Lambda dep); two methods (`latest_carbon_intensity`, `latest_power_breakdown`) + two dataclasses; single `ElectricityMapError` for any failure mode (HTTP/timeout/4xx/5xx/bad-JSON/missing-field). Normalizes MW → percentage for power breakdown. |
| A.2 | Update Router `_write_meta_json` for live + fallback | ✓ | Added `_fallback_carbon_block`, `_fetch_carbon_block`, `_get_electricitymap_key`, `_resolve_carbon_block`. The resolve function catches BOTH `ElectricityMapError` and any other exception (e.g., Secrets Manager error) → always returns a usable carbon block. Field shape matches the `CarbonBlock` schema verbatim so result.py's 409 builder passes it through. |
| (A.3) | pipeline/run.py edit | ⊘ N/A | Kickstart prompt explicitly said "No result.py or pipeline/run.py edits needed" — subtask 14 already wired _meta.json propagation. Confirmed unchanged. |
| (A.4) | result.py edit | ⊘ N/A | Same — subtask 14 already reads _meta.json with the right field shape. The 200-path RequestResult still surfaces `region` + `carbon_intensity_g_co2_per_kwh` only (the rich 8-field CarbonBlock is on the 409 path; 200 is the verdict view). |
| A.5 | Router IAM `secretsmanager:GetSecretValue` on ElectricityMap secret | ✓ already in place (subtask 07) | Verified via `aws iam get-role-policy` — second statement grants action `secretsmanager:GetSecretValue` on `arn:aws:secretsmanager:us-west-2:226996537797:secret:fishflow/electricitymap/api_key-*` |
| (A.6) | contract.yaml schema additions | ⊘ N/A | Kickstart prompt: "The `CarbonBlock` schema is ALREADY DEFINED. Field names are LOCKED" — subtask 14 already added CarbonBlock with all 8 fields. Zero schema churn for this subtask. |
| (B.7/8) | Frontend additions | ⊘ N/A | Kickstart prompt: "no `frontend/` edits". The spec doc's FE deliverables were de-scoped at the kickstart level. |
| C.9 | Unit tests | ✓ 12 new (target was 8-10) | 9 in `test_electricitymap_client.py` (happy intensity/breakdown + MW→% normalization + null pct handling + empty breakdown + 4 failure-class tests: HTTPError/URLError/timeout/bad-JSON/missing-field); 3 in `test_router_handler.py` (live happy → _meta.json has enriched values, ElectricityMapError → fallback _meta.json + task still launches, Secrets Manager error → fallback _meta.json + task still launches). 92/92 passing. |
| C.10 | Paid smoke validation | ✓ green | `request_id 3826f7aa-99f4-4901-9b66-a4a96e0f010f`; pipeline 119.8s end-to-end; verdict NOT_FISH_FRIENDLY confidence 0.3 (matches subtasks 05/06/07/11/14); _meta.json + /result both carry live ElectricityMap data with `carbon_data_stale: false`. |
| C.11 | Failure-path validation | ✓ proven live | Rotated key to `bogus-key-for-failure-path-test`, fired Router via `aws lambda invoke`, captured fallback `_meta.json` (carbon_data_stale: true, intensity 180, all enrichment fields null), confirmed task launched (PROVISIONING — stopped before LLM), restored real key. Zero LLM cost on the failure-path test. |

## 3. Files touched

| File | LOC delta | Reason |
|---|---|---|
| `deploy/handlers/router/electricitymap_client.py` | +160 / 0 | new file — stdlib urllib client with two endpoints + MW→% normalization |
| `deploy/handlers/router/handler.py` | +95 / -12 | added live carbon resolution + graceful fallback; rewrote `_write_meta_json` to compose enriched carbon block + species/life_stage; try-relative-fallback-absolute import idiom for the new electricitymap_client sibling module (caught + fixed during first paid smoke — Lambda bundle is flat) |
| `deploy/tests/test_electricitymap_client.py` | +130 / 0 | new file; 9 tests using urllib mock |
| `deploy/tests/test_router_handler.py` | +90 / -1 | 3 new tests covering live + ElectricityMap-failure + Secrets-Manager-failure fallback paths |
| `dev/subtasks/_audit_note_subtask16_router_electricitymap_carbon_enrichment.md` | new | this audit |

**No `dev/` source edits.** **No `frontend/` edits.** No template
changes (Router IAM was already in place from subtask 07; no schema
changes per the locked `CarbonBlock`).

## 4. Deviations from scope

### One in-flight `deploy/` fix (permitted as documented config gap)

**Re-applied the subtask-08 import-idiom to router/handler.py.** First
paid smoke hit `Runtime.ImportModuleError: Unable to import module
'handler': attempted relative import with no known parent package` —
identical class to the bug I diagnosed + fixed in subtask 08 for
upload_url.py. The Router Lambda's CodeUri is `../handlers/router/`
which bundles handler.py + electricitymap_client.py as siblings at the
bundle root, with NO parent package. My initial `from . import
electricitymap_client` failed at import time. Fix: wrap in
try-relative-fallback-absolute (same idiom as upload_url.py):

```python
try:
    from . import electricitymap_client as emap
except ImportError:
    import electricitymap_client as emap
```

Both local pytest (`deploy.handlers.router` package context) and Lambda
runtime (flat bundle) work. Documented inline.

### No FE work despite spec listing it

The spec doc's "Group B — Frontend" deliverables (7, 8 — ResultView
carbon card + frontend/src/api/contract.ts additions) were explicitly
de-scoped by the kickstart prompt: "Your scope: strictly `deploy/`. No
`dev/` edits, no `frontend/` edits." When two top-level instructions
diverge, the kickstart governs. Reading the ElectricityMap docs
end-to-end (per kickstart's read order) was done; the FE design
decisions deferred to the future FE-redesign subtask the spec references.

### No `contract.yaml` schema changes

Subtask 14 already defined `CarbonBlock` with all 8 fields needed here.
Field-name additions would be a schema-revision; not needed because
they already exist. The pipeline propagation + API surface was wired in
14; this subtask just populates the `_meta.json` source with live data.

### Got "$0.00 failure-path cost" by stopping the Fargate task early

Spec called the failure-path validation "FREE — no paid run needed"
without prescribing a mechanism. My approach: rotate the Secrets
Manager secret to a bogus value, invoke the Router synchronously,
verify _meta.json carries `carbon_data_stale: true`, then immediately
`aws ecs stop-task` the launched Fargate task before it reached the
translate step (LLM call). The task spent ~30s in PROVISIONING (which
is free) and was stopped before transitioning to RUNNING. No LLM cost.
Secret restored within ~3 seconds of the bogus rotation.

### No other deviations

No `dev/` source edits, no `frontend/` edits, no threshold edits, no
biology-prompt edits, no template changes.

## 5. Open questions / follow-ups

### Surfaced this subtask (new)

- **ElectricityMap is in SANDBOX MODE** for the free-tier key.
  Both responses carry `"_disclaimer": "SANDBOX MODE: intentionally
  inaccurate data for integration testing. For live data, head over to
  https://app.electricitymaps.com/developer-hub/playground?trial=true
  and request access."` and `"estimationMethod": "SANDBOX_MODE_DATA"`.
  The carbon intensity reported (30 gCO2/kWh) is **lower than a real
  BPAT reading** would be (~120-180). The shape is real; the values
  are deliberate test data. **For the demo, request live access** via
  the developer-hub link to get real numbers. Not blocking; just worth
  flagging for the audit.
- **Router doesn't surface `is_estimated` from ElectricityMap.** The
  API returns `isEstimated: true` for sandbox + for some real-data
  windows. Currently it's swallowed (only used in the dataclass, not
  written into _meta.json). Subtask 17 (carbon-card FE) could expose
  it as a "real-time / estimated / modeled" pill. Trivial Router edit;
  not in this subtask's scope.
- **`carbon_data_datetime` uses the carbon-intensity reading's
  timestamp, NOT the power-breakdown's** (they're usually the same
  hour but can differ). If they ever diverge significantly, the FE
  could be misleading. Worth a v2 follow-up — perhaps separate
  `intensity_datetime` + `breakdown_datetime` fields, or take the
  older of the two with an explicit `data_age_minutes`.
- **No retry on transient ElectricityMap 5xx.** Current behavior:
  any 5xx → immediate fallback. For a one-shot Router invocation with
  5s timeout, this is correct (we don't want to add latency). But the
  Router has a 30s Lambda timeout — there's headroom for one retry.
  Adding a single retry would reduce false-fallbacks. Defer to
  observe whether 5xx rates are noticeable in production first.

### Carry-forwards (still open from earlier subtasks)

- Container rebuild for the `extract_verdict_summary` upgrade
  (subtask 11 §5 / subtask 14 §5)
- Custom domain + ACM cert for the frontend (subtask 12 §5)
- CloudWatch alarms on Router / Lambda / Fargate errors (subtask 07 §5)
- Cosmetic doc drift in `default.html.j2:661`, `HANDOFF.md §5`
- `botocore` NameError in `s3_io.clear_failure_marker` (subtask 08 §5;
  still latent in dead code path)

### Out of scope (next subtasks)

- **Real ElectricityMap commercial-tier key.** Free tier returns
  sandbox data; commercial tier gives live BPAT numbers. Sign-up
  decision belongs to the main agent, not this subtask.
- **FE carbon card.** Bigger redesign subtask.
- **Multi-region carbon-aware routing.** v2 deferred.
- **Caching ElectricityMap responses.** Per-invocation HTTP is fine
  for MVP polling rates (one Router invocation per S3 trigger, not
  per-request rapid polling).

## 6. Paid-run accounting

| Item | Amount |
|---|---|
| Subtask budget cap | $0.30 |
| **Spent this subtask** | **$0.141** |
| Headroom vs cap | $0.159 |
| Retries needed | 1 paid (first attempt: import error pre-LLM, $0 wasted) + 1 free synthetic invoke (failure-path proof) |

Per-step LLM detail (from `_run_meta.json` for
`request_id 3826f7aa-99f4-4901-9b66-a4a96e0f010f`):

| Step | Cost |
|---|---|
| translate (Sonnet) | $0.065 |
| assess (Sonnet) | $0.076 |
| **subtotal** | **$0.141** |

Non-LLM costs (all negligible): Lambda invokes, Fargate run for the
green smoke (~$0.005), Fargate aborted in PROVISIONING for the
failure-path test (~$0.001), Secrets Manager rotations (free),
S3 GET/PUT (sub-cent). Total non-LLM: ~$0.01.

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
| 14 | $0.141 | progress + carbon enrichment green |
| 16 | **$0.141** | live ElectricityMap green |
| **session total** | **~$1.18** | full cloud + FE + e2e + per-step progress + live carbon operational |

## 7. Live carbon data sample

From the paid smoke (`request_id 3826f7aa-99f4-4901-9b66-a4a96e0f010f`,
captured at 2026-05-17 ~09:23 UTC). **Note the `_disclaimer` from the
raw API responses** — the free-tier key the Router uses is in
SANDBOX MODE; values are deliberately wrong but shape is correct.
For real BPAT numbers, upgrade the key (see §5).

### Raw ElectricityMap responses

`GET https://api.electricitymap.org/v3/carbon-intensity/latest?zone=US-NW-BPAT`:

```json
{
  "zone": "US-NW-BPAT",
  "carbonIntensity": 30,
  "datetime": "2026-05-17T09:00:00.000Z",
  "updatedAt": "2026-05-17T08:23:06.568Z",
  "createdAt": "2026-05-17T00:23:32.226Z",
  "emissionFactorType": "lifecycle",
  "isEstimated": true,
  "estimationMethod": "SANDBOX_MODE_DATA",
  "temporalGranularity": "hourly",
  "_disclaimer": "SANDBOX MODE: intentionally inaccurate data for integration testing. For live data, head over to https://app.electricitymaps.com/developer-hub/playground?trial=true and request access."
}
```

`GET https://api.electricitymap.org/v3/power-breakdown/latest?zone=US-NW-BPAT`:

```json
{
  "zone": "US-NW-BPAT",
  "datetime": "2026-05-17T09:00:00.000Z",
  "powerConsumptionBreakdown": {
    "nuclear": 423, "geothermal": 0, "biomass": 33, "coal": 50,
    "wind": 952, "solar": 0, "hydro": 4111, "gas": 23, "oil": 6,
    "unknown": 38, "hydro discharge": 0, "battery discharge": 0
  },
  "powerProductionBreakdown": { /* ... */ },
  "powerImportBreakdown": { /* ... */ },
  "powerExportBreakdown": { /* ... */ },
  "fossilFreePercentage": 98,
  "renewablePercentage": 77,
  "powerConsumptionTotal": 5444,
  "isEstimated": true,
  "estimationMethod": "SANDBOX_MODE_DATA",
  "_disclaimer": "SANDBOX MODE..."
}
```

### What landed in `_meta.json` (Router-written, normalized)

```json
{
  "carbon_intensity_gco2_per_kwh": 30,
  "zone": "US-NW-BPAT",
  "region": "us-west-2",
  "power_breakdown": {
    "hydro": 72.94,
    "wind": 16.89,
    "nuclear": 7.51,
    "coal": 0.89,
    "unknown": 0.67,
    "biomass": 0.59,
    "gas": 0.41,
    "oil": 0.11
  },
  "renewable_pct": 77,
  "fossil_free_pct": 98,
  "carbon_data_datetime": "2026-05-17T09:00:00.000Z",
  "carbon_data_stale": false,
  "species": "chinook",
  "life_stage": "adult"
}
```

**Top 3 sources for BPAT (sandbox values):**
1. **hydro 72.94%** — expected for BPAT (Bonneville Power's hydro-heavy mix)
2. **wind 16.89%** — substantial PNW wind
3. **nuclear 7.51%** — Columbia Generating Station

Fossil sum (coal+gas+oil) = 0.89+0.41+0.11 = 1.41% — consistent with the 98% fossil-free figure ElectricityMap reports.

## 8. Failure-path evidence

Rotated `fishflow/electricitymap/api_key` Secrets Manager value to
`bogus-key-for-failure-path-test`, then invoked the Router synchronously
with a synthetic S3 event for `inputs/failure-test-01/sketch.stl`
(staged from a copy of the green smoke's inputs).

Router response (`aws lambda invoke` StatusCode: 200):
```json
{
  "status": "launched",
  "statusCode": 202,
  "requestId": "failure-test-01",
  "taskArn": "arn:aws:ecs:us-west-2:226996537797:task/fishflow-dev-pipeline/c75a45b4f6e343d79e4be985318b1cbe"
}
```

`_meta.json` after the fallback path (Router wrote synchronously
before launching the task):

```json
{
  "carbon_intensity_gco2_per_kwh": 180,
  "zone": "US-NW-BPAT",
  "region": "us-west-2",
  "power_breakdown": null,
  "renewable_pct": null,
  "fossil_free_pct": null,
  "carbon_data_datetime": null,
  "carbon_data_stale": true,
  "species": "chinook",
  "life_stage": "adult"
}
```

Key proofs:
- `carbon_data_stale: true` ✓
- Hardcoded `180 gCO2/kWh` ✓
- All enrichment fields `null` ✓
- Router STILL launched the Fargate task (correctness trumps freshness)
- Aborted task in PROVISIONING state — no LLM cost
- Secret restored within ~3 seconds of the bogus rotation
- `LastChangedDate: 2026-05-17T02:30:25-07:00` confirms the restore

## 9. How to verify

Run from repo root. Observed values in brackets.

**Unit tests pass:**
```bash
python3 -m pytest deploy/tests/ -q
# [observed: 92 passed in ~7s]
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

**Live smoke: _meta.json has enriched carbon block:**
```bash
deploy/scripts/e2e_smoke.sh
# (capture request_id from the script's stdout — let's call it RID)
aws s3 cp s3://fishflow-dev-inputs-226996537797/inputs/$RID/_meta.json - \
  --region us-west-2 | jq .
# [expected: all 8 carbon fields populated, carbon_data_stale: false,
#  recent carbon_data_datetime, power_breakdown sums to ~100%]
```

**/result 200 includes the carbon basics (subtask 14's RequestResult shape):**
```bash
curl -fsS "https://8o98116mze.execute-api.us-west-2.amazonaws.com/dev/requests/$RID/result" \
  | jq '{region, c: .carbon_intensity_g_co2_per_kwh, verdict, drivers: (.drivers|length)}'
# [observed: {"region":"us-west-2","c":30,"verdict":"NOT_FISH_FRIENDLY","drivers":8}]
```

**/result 409 includes the full CarbonBlock (subtask 14 wiring):**
```bash
# Mid-pipeline poll — the Router has written _meta.json with live data
curl -fsS "https://8o98116mze.execute-api.us-west-2.amazonaws.com/dev/requests/<live-request-id>/result" \
  | jq .carbon
# [expected: 8-field CarbonBlock with carbon_data_stale: false during a live run]
```

**Failure-path live proof (use the audit's procedure from §8 — NOT to
be re-run casually; involves rotating the production ElectricityMap
secret. The unit tests in `test_router_handler.py::test_meta_json_falls_back_when_electricitymap_raises`
+ `test_meta_json_falls_back_when_secrets_manager_raises` exercise the
same code paths offline and pass in CI):**
```bash
python3 -m pytest deploy/tests/test_router_handler.py \
  -k "falls_back" -v
# [observed: 2 tests pass]
```

**Router CloudWatch shows live calls succeeding:**
```bash
RF_NAME=$(aws cloudformation describe-stack-resource --stack-name fishflow-dev \
  --logical-resource-id RouterFunction --region us-west-2 \
  --query 'StackResourceDetail.PhysicalResourceId' --output text)
python3 -c "
import boto3
logs = boto3.client('logs', region_name='us-west-2')
streams = logs.describe_log_streams(
    logGroupName=f'/aws/lambda/$RF_NAME',
    orderBy='LastEventTime', descending=True, limit=1,
)
sn = streams['logStreams'][0]['logStreamName']
events = logs.get_log_events(
    logGroupName=f'/aws/lambda/$RF_NAME',
    logStreamName=sn, limit=20,
)
for e in events['events']:
    print(e['message'].rstrip())
" | grep -E 'wrote sidecar|ecs.run_task|fallback'
# [expected on green path: "wrote sidecar:" + "ecs.run_task succeeded:"
#  no "fallback" message]
# [expected on failure path: "ElectricityMap fallback:" line + still
#  "wrote sidecar:" + "ecs.run_task succeeded:"]
```

**`dev/` + `frontend/` untouched:**
```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS && git status dev/ frontend/
# [expected: only dev/subtasks/_audit_note_subtask16_router_electricitymap_carbon_enrichment.md is new;
#  no other dev/ or frontend/ changes]
```

---

Audit note: dev/subtasks/_audit_note_subtask16_router_electricitymap_carbon_enrichment.md
