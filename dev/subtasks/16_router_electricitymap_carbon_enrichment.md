# Subtask 14 — Router carbon enrichment via live ElectricityMap

- **Role:** AWS agent (cross-surface: backend bulk + minimal FE card explicitly authorized)
- **Estimated cost:** $0.30 cap (one ~$0.18 paid smoke; FE rebuild + redeploy is free).
- **Estimated effort:** 1.5-2.5 hours (HTTP client + Router wiring + pipeline + API + minimal FE + tests + paid smoke).

## Goal

Replace the Router's hardcoded `carbon_intensity_gco2_per_kwh: 180`,
`zone: "US-NW-BPAT"` static values with **live ElectricityMap data** —
real-time carbon intensity for the AWS region the Fargate task runs in
(us-west-2 → BPAT zone), plus the full power-mix breakdown (hydro,
nuclear, gas, etc.). Propagate through `_meta.json` → `_run_meta.json` →
API `/result` response → a minimal one-line FE carbon card. **Falls
back gracefully to the hardcoded value with a `carbon_data_stale: true`
marker** when ElectricityMap is unreachable (timeout, 5xx, auth failure,
parse error) — the pipeline never hard-fails on a third-party API blip.

After this lands, the demo visibly shows real-time carbon impact +
power-mix profile per run, building on existing scaffolding without
disturbing the verdict path.

## Hard constraints (DO NOT VIOLATE)

- **Scope is `deploy/` + minimal FE card** (cross-surface authorized).
  Backend bulk lives in `deploy/`; the FE card is one read of new
  contract fields rendered as a single status line at the top of
  `<ResultView>`. The full carbon-card design lives in the bigger UI
  redesign — keep this one tight.
- **Paid budget cap $0.30.** One full pipeline ≈ $0.18. STOP if
  iteration would exceed.
- **Graceful fallback on ANY ElectricityMap failure.** Hardcoded value
  (`180 gCO₂/kWh`, `US-NW-BPAT`, `region=us-west-2`) + `carbon_data_stale: true`.
  Never hard-fail the Router on a third-party blip.
- **HTTP timeout = 5s** (Router has 30s Lambda timeout; need headroom
  for retry + ECS task launch).
- **No thresholds, no agent-prompt edits, no `dev/` source edits.**
- **Preserve `_provisional` + `scaffold_state` flags** end-to-end
  (transitive — this subtask doesn't touch verdict generation).
- **DO NOT TOUCH `deploy/handlers/api/upload_url.py`'s ContentType-in-
  presigned-URL contract.** Both presigned PUT URLs are generated with
  `Params={..., "ContentType": "application/octet-stream"}` paired with
  the FE setting `Content-Type: application/octet-stream` on the
  client-side PUT (see `frontend/src/api/client.ts:uploadToPresigned`).
  This pairing is load-bearing — S3 V4 signature validation rejects
  any mismatch with HTTP 403 SignatureDoesNotMatch. The subtask
  shouldn't need to touch upload_url.py at all, but if any incidental
  edit lands there, the ContentType params MUST be preserved verbatim
  on both URLs. Same rule applies to any NEW presigned-URL helpers
  this subtask might introduce.
- **Contract.yaml additions only — no breaking changes.** New fields
  are additive; existing clients keep working.
- **The `CarbonBlock` schema is ALREADY DEFINED in `deploy/api/contract.yaml`**
  by subtask 14. Field names are LOCKED — do NOT rename, reorder, or
  restructure. Subtask 16's job is to **populate** the existing nullable
  fields with live ElectricityMap data (replace `null` with real values
  on the success path; keep `null` on the fallback path with
  `carbon_data_stale: true`). No `RunningResponse` / `ProgressBlock` /
  `CarbonBlock` schema edits.
- **Field-naming inconsistency between schemas is intentional, do NOT unify.**
  `CarbonBlock.carbon_intensity_gco2_per_kwh` (compressed) vs
  `RequestResult.carbon_intensity_g_co2_per_kwh` (separated) — both stay
  as-is. Renaming either side would break clients (subtask 15's FE
  hard-codes the compressed form for `CarbonBlock`).
- **Subtask 14's `_meta.json` write in Router is the only Router edit needed.**
  The pipeline reads `_meta.json` and propagates fields through; the
  `/result` 409 handler reads `_meta.json` and emits `CarbonBlock` — both
  paths are already wired by subtask 14. Subtask 16 makes the Router's
  HTTP call live + populates more fields in `_meta.json`. No `result.py`
  or `pipeline/run.py` edits needed.
- **Frame the FE addition simply.** One-line card. Don't preempt the
  bigger redesign's design choices.

## STOP-and-ask triggers

1. **ElectricityMap free-tier quota / rate limit issue.** If the API
   returns 429 / quota-exhausted, surface the specific error — we may
   need to upgrade or add caching. NOT a retry candidate.
2. **Power-breakdown response shape varies for BPAT in unexpected
   ways** (e.g., zone unsupported, fields missing). Surface for
   contract decision.
3. **HTTP client lib choice** — `httpx` is already a dev/ dependency
   (subtask 03 added it); `urllib` is stdlib. Either is fine; flag
   the choice for the record. Prefer `urllib` if you want to avoid
   adding a Lambda-bundle dependency, `httpx` if it's already
   bundle-accessible. Don't add a new dependency without flagging.

## Files to read before starting

- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/HANDOFF.md` — esp. §3, §9
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/knowledge/agents/aws/aws.md` — your role primer
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/scheduler/electricitymap_client.py` — current typed-stub
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/handlers/router/handler.py` — Router impl (hardcoded carbon line lives here)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/handlers/pipeline/run.py` — entrypoint that propagates `_meta.json` → `_run_meta.json`
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/handlers/api/result.py` — assembles the API response
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/api/contract.yaml` — schema you extend
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/handlers/common/secrets.py` — for fetching the ElectricityMap API key
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/iac/template.yaml` — Router IAM (may already grant secretsmanager:GetSecretValue on the ElectricityMap secret — verify)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/frontend/src/views/ResultView.tsx` — where the FE card lands
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/frontend/src/api/contract.ts` — where new TS types go
- ElectricityMap API docs: https://static.electricitymaps.com/api/docs/index.html
  - `GET /v3/carbon-intensity/latest?zone={zone}` — single number + datetime + zone
  - `GET /v3/power-breakdown/latest?zone={zone}` — full source mix + renewable% + fossil-free%

Verify each. STOP on any miss.

## Concrete deliverables

### Group A — Backend

1. **Implement `deploy/scheduler/electricitymap_client.py`**:
   - `latest_carbon_intensity(zone: str, *, api_key: str, timeout: float = 5.0) → CarbonIntensityPoint`
     - GET `/v3/carbon-intensity/latest?zone={zone}` with `auth-token: {api_key}` header
     - Returns `CarbonIntensityPoint(zone, carbon_intensity_gco2_per_kwh, datetime_iso)` dataclass
   - `latest_power_breakdown(zone: str, *, api_key: str, timeout: float = 5.0) → PowerBreakdown`
     - GET `/v3/power-breakdown/latest?zone={zone}` same auth pattern
     - Returns `PowerBreakdown(zone, source_breakdown_pct: dict[str, float], renewable_pct, fossil_free_pct, datetime_iso)` dataclass
   - Both methods raise `ElectricityMapError` on any HTTP failure (timeout, 5xx, 4xx, bad JSON, missing fields). Specific error subclasses optional.

2. **Update `deploy/handlers/router/handler.py`** carbon block:
   - Fetch ElectricityMap API key via existing Secrets Manager helper
   - Call both client methods inside a single `try/except ElectricityMapError`
   - **Success path:** write enriched `_meta.json`:
     ```json
     {
       "carbon_intensity_gco2_per_kwh": <live value>,
       "zone": "US-NW-BPAT",
       "region": "us-west-2",
       "power_breakdown": {"hydro": 62.3, "nuclear": 18.1, "gas": 12.0, ...},
       "renewable_pct": 68.5,
       "fossil_free_pct": 81.2,
       "carbon_data_datetime": "2026-05-17T18:00:00Z",
       "carbon_data_stale": false,
       "species": "...", "life_stage": "..."
     }
     ```
   - **Failure path:** write fallback `_meta.json`:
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
       "species": "...", "life_stage": "..."
     }
     ```
   - Log the specific ElectricityMap error on fallback (for CloudWatch troubleshooting).

3. **Update `deploy/handlers/pipeline/run.py`**:
   - The entrypoint already reads `_meta.json`. Extend the propagation
     into `_run_meta.json` to include a `carbon` block with the full
     enriched fields. Specifically, `_run_meta.json.carbon` should
     mirror the `_meta.json` enriched fields (minus species/life_stage
     which already live in `verdict_summary`).

4. **Update `deploy/handlers/api/result.py`**:
   - Add new fields to the `RequestResult` body the handler builds:
     - `power_breakdown` (object, nullable)
     - `renewable_pct` (number, nullable)
     - `fossil_free_pct` (number, nullable)
     - `carbon_data_datetime` (string, nullable)
     - `carbon_data_stale` (boolean)
   - Existing `region` + `carbon_intensity_g_co2_per_kwh` already
     pass through; keep them.

5. **Update `deploy/iac/template.yaml`** if needed:
   - Confirm Router has `secretsmanager:GetSecretValue` on the
     ElectricityMap secret ARN (`arn:aws:secretsmanager:${region}:${account}:secret:fishflow/electricitymap/api_key-*`).
     If missing, add it.

6. **Update `deploy/api/contract.yaml`**:
   - Extend `RequestResult` schema with the 5 new fields above.
   - Document each: `carbon_data_stale: true` means "ElectricityMap was
     unreachable; carbon values are conservative defaults," etc.
   - No removed or renamed fields — backward-compatible addition.

### Group B — Frontend

7. **Update `frontend/src/api/contract.ts`**:
   - Add `PowerBreakdown = Record<string, number>`
   - Extend `RequestResult` interface with the 5 new optional fields.

8. **Update `frontend/src/views/ResultView.tsx`** — add a useful,
   informative carbon-profile card.

   **Before designing the card, READ the ElectricityMap API docs
   (https://static.electricitymaps.com/api/docs/index.html) end-to-end**
   to understand what's actually available. The spec gives the bare
   minimum (carbon intensity + power breakdown), but the API exposes
   a lot more — historical hourly data, consumption-vs-production mix
   accounting for imports, low-carbon/fossil-free split, lifecycle vs
   direct emissions, country/zone baselines for comparison, "updated at"
   freshness, etc. Surface what's genuinely informative for someone
   running a fishway-CFD pipeline who wants to understand the carbon
   impact of their run.

   Constraints on the card design (within the API's surface):
   - Lives at the TOP of `<ResultView>` (above the verdict banner).
   - Must surface, at minimum: region, zone, live carbon intensity,
     renewable %, fossil-free %, top 2-3 power sources, freshness
     timestamp.
   - Should NOT be a full dashboard — this is a **summary card**, not
     a deep-dive page. Keep it card-sized (~150-300 LOC TSX
     including any inline SVG for sparkline / pie / progress).
   - If `carbon_data_stale: true`, the card displays "Cached estimate"
     prominently and dims values that would otherwise be live.
   - Honest dimensional units (gCO₂/kWh, not "low/medium/high").
   - Accessible color use (WCAG AA contrast); avoid red-green only.

   Document the card's design choices in the audit's §10 below — what
   API fields informed each visual element, what was deliberately left
   out, what was deferred for a v2 deep-dive panel.

   The bigger FE redesign (separate future subtask) will expand this
   card into a richer carbon panel with the full historical breakdown,
   per-source CO₂ contribution, etc. For now: ship the summary that
   actually informs the demo viewer.

### Group C — Tests + validation

9. **Tests:**
   - `deploy/tests/test_electricitymap_client.py` (new) — mock HTTP
     with `requests-mock` or `urllib.mock`:
     - happy: 200 with valid JSON → returns dataclass
     - timeout → raises ElectricityMapError
     - 5xx → raises
     - 4xx → raises
     - bad JSON / missing fields → raises
   - `deploy/tests/test_router_handler.py` (extend existing):
     - Add: live-carbon happy path (mocked client) — `_meta.json` has
       enriched fields, `carbon_data_stale: false`
     - Add: fallback path (client raises) — `_meta.json` has hardcoded
       values, `carbon_data_stale: true`, Router still launches the
       Fargate task
   - Aim for ~8-10 new tests; existing 72 must still pass.

10. **Paid smoke validation** ($0.18):
    - Run `deploy/scripts/e2e_smoke.sh` (or trigger via the FE)
    - Capture the actual carbon intensity returned for BPAT
    - Verify `_run_meta.json` has the `carbon` block populated with
      live data + `carbon_data_stale: false`
    - Verify `/result` response includes the new fields
    - Open the FE — confirm the carbon card renders with live values

11. **Failure-path validation** (FREE — no paid run needed):
    - Temporarily invalidate the ElectricityMap API key (or set a
      bogus zone) via test override
    - Confirm Router falls back gracefully + writes
      `carbon_data_stale: true`
    - **Restore the valid key before declaring done.**

## Acceptance gate

```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS

# 1. Unit tests pass
python3 -m pytest deploy/tests/ -q
# expected: 80+ tests passing (was 72; +8-10 new)

# 2. SAM template lint-clean
( cd deploy/iac && sam validate --lint )

# 3. Stack UPDATE_COMPLETE
aws cloudformation describe-stacks --stack-name fishflow-dev --region us-west-2 \
  --query 'Stacks[0].StackStatus'
# expected: UPDATE_COMPLETE

# 4. Live smoke: _run_meta.json has enriched carbon block
deploy/scripts/e2e_smoke.sh
# (request_id from output)
aws s3 cp s3://fishflow-dev-outputs-226996537797/outputs/<request_id>/_run_meta.json - --region us-west-2 \
  | jq .carbon
# expected: full carbon block, carbon_data_stale=false, recent datetime

# 5. /result response carries the new fields
curl -fsS https://8o98116mze.execute-api.us-west-2.amazonaws.com/dev/requests/<request_id>/result | jq '{r:.region, c:.carbon_intensity_g_co2_per_kwh, b:.power_breakdown, ren:.renewable_pct, stale:.carbon_data_stale}'
# expected: all fields populated, stale=false

# 6. FE renders the card
# Open https://d1t9ryq7u2upo0.cloudfront.net, walk through a test run,
# verify the carbon-profile card surfaces at the top of the result view.

# 7. Fallback path verified offline
# (See deliverable 11 — temporary key swap; restore after)
```

## Out of scope (other subtasks)

- **Full FE redesign** — slate carousel, recommendations panel, loading
  checkpoints, full carbon-profile panel. Separate subtask (TBD).
- **STL editor integration** — separate subtask.
- **Multi-region carbon-aware routing** — v2; Router picks the
  greenest region instead of static us-west-2.
- **ElectricityMap response caching** — per-invocation HTTP is fine
  for MVP; <5s round-trip; CloudFront-level caching is overkill here.
- **Real-time carbon updates during running** — one snapshot at
  trigger time is enough.
- **Custom domain / CORS tightening / auth** — post-MVP.

## Closing report

Write audit note at `dev/subtasks/_audit_note_subtask14_router_electricitymap_carbon_enrichment.md`.

Required sections:

1. **Headline** — live carbon intensity observed for BPAT, fallback
   path verified, smoke cost.
2. **Per-deliverable summary** — table.
3. **Files touched** — paths + LOC delta + reason.
4. **Deviations from scope** — anything outside the spec (esp. any
   `dev/` touches — should be none).
5. **Open questions / follow-ups** — concretely named (esp. anything
   about ElectricityMap's rate-limit observability).
6. **Paid-run accounting** — actual $ spent vs $0.30 cap + cumulative.
7. **Live carbon data sample** — paste a real ElectricityMap response
   captured during the validation. Include both the carbon-intensity
   number AND the top 3 power-breakdown sources for BPAT at run time.
8. **Failure-path evidence** — show the `carbon_data_stale: true`
   shape from the offline fallback validation.
9. **How to verify** — acceptance-gate block with observed output.

Final line of run: print
`Audit note: dev/subtasks/_audit_note_subtask14_router_electricitymap_carbon_enrichment.md`.
