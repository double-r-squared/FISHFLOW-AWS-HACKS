# Subtask 18 — Demo polish: ElectricityMap regional-baseline stub + zone field on /result

- **Role:** AWS agent (cross-surface: backend bulk + 1 small FE field-rename explicitly authorized)
- **Estimated cost:** $0.20 cap (one paid validation smoke ~$0.15-0.20).
- **Estimated effort:** 45-75 minutes.

## Goal

Close two of the three demo-polish items in path (A) from the session
recap:

**(1)** Add a **regional-baseline stub** as a SECONDARY fallback tier
between live ElectricityMap and the existing hardcoded last-resort.
Three-tier chain:

```
1. PRIMARY:   Live ElectricityMap API call (whatever key is configured)
              ↓ if HTTP failure OR sandbox-mode response detected
2. SECONDARY: Regional-baseline stub (curated realistic data per zone)
              ↓ if zone has no baseline in the stub
3. TERTIARY:  Existing hardcoded fallback (180 gCO₂/kWh, all enrichment
              null, carbon_data_stale: true)
```

No env var needed. When a real commercial-tier API key is provisioned
later, primary returns real data → stub doesn't fire. Today with the
free-tier sandbox key, primary returns `SANDBOX_MODE_DATA` → detected →
secondary fires → user sees realistic BPAT values. Network outage or
revoked key: primary throws → secondary fires. Only an unknown zone
(can't happen today; reserved for future multi-region) hits the
tertiary hardcoded path.

Stub-tier responses set `carbon_data_stale: false` — they're curated
realistic data, not a degraded failure marker. The hardcoded tertiary
remains the only path that flags stale.

**(2)** Add `zone` to the `RequestResult` (200) response at top-level
so `<CarbonProfileCard>` can stop inferring it from `region` via a
hardcoded mapping. Backend already has the value in `_meta.json` — just
propagate it.

(Subtask 13 — container rebuild for `extract_verdict_summary` — is path
(A)'s third item; stays as its own subtask. Fire 18 + 13 in parallel —
disjoint files, disjoint impact surface.)

## Hard constraints (DO NOT VIOLATE)

- **Bulk scope is `deploy/`; one small FE field-name fix authorized.**
  CarbonProfileCard currently does `inferZone(region)` — replace with
  reading the new top-level `result.zone` field. ~3-5 LOC TSX.
- **Paid budget cap $0.20.** One paid smoke to verify the full chain
  (stub data → _meta.json → /result 200 with zone → FE card).
- **Backward-compatible additions only.** `RequestResult.zone` is
  optional/nullable. Existing 200 consumers keep working.
- **Stub returns data INDISTINGUISHABLE from live API output.** No
  `data_source: "stub"` field, no obvious giveaway. Internally a
  different code path; externally identical.
- **Stub's response shape MUST match the live ElectricityMap client's
  dataclass shape exactly** — same `CarbonIntensityPoint` /
  `PowerBreakdown` types subtask 16 introduced. The dispatch seam should
  not have to branch on stub-vs-live at the consuming-code level.
- **Stub's `carbon_data_stale: false`** — it's curated realistic data,
  not a degraded fallback. Only the existing TERTIARY hardcoded path
  (unknown zone OR stub itself broken) sets stale=true.
- **Sandbox-mode detection:** if the live API response contains
  `_disclaimer` (any value) OR `estimationMethod: "SANDBOX_MODE_DATA"`,
  treat as failure and fall through to stub. Catch on the client side
  (in `electricitymap_client.py`'s parsing) so the Router doesn't have
  to know about it; client raises `ElectricityMapError` with a clear
  reason ("sandbox-mode response detected"). Stub then takes over via
  the existing exception-catch in `_resolve_carbon_block`.
- **No threshold edits, no agent-prompt edits, no `dev/` source edits.**
- **Preserve subtask 16's import-idiom** (`try-relative-fallback-absolute`)
  for any new sibling modules in `deploy/handlers/router/` — Lambda
  bundle is flat.
- **DO NOT TOUCH `upload_url.py`'s ContentType-in-presigned-URL
  contract** — locked, regression risk.

## STOP-and-ask triggers

- **Env-var naming.** Default proposal: `FISHFLOW_ELECTRICITYMAP_USE_STUB`
  (boolean; `"true"` default for v1; `"false"` flips to live client).
  Alternative: `FISHFLOW_ELECTRICITYMAP_MODE` (`"stub" | "live"`). The
  bool is simpler; flag if the agent prefers the enum.
- **Stub data realism.** Spec gives curated BPAT baselines below
  (carbon_intensity 138, renewable 78%, fossil-free 92%, hydro 71% /
  wind 17% / nuclear 7% / gas 4% / biomass 1% / solar 0%). If these
  conflict with the agent's research (e.g., recent BPAT data shows
  different ratios), surface for re-calibration — the goal is "passes
  a quick fact-check from someone who knows PNW grids."
- **Zone field placement on RequestResult.** Default: nullable string
  at top level, alongside `region`. If the agent thinks it should nest
  inside a `carbon` sub-object (matching the 409 `CarbonBlock` shape),
  surface — that'd be a bigger refactor.

## Files to read before starting

- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/HANDOFF.md` — esp. §3, §9
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/knowledge/agents/aws/aws.md` — your role primer
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/subtasks/_audit_note_subtask16_router_electricitymap_carbon_enrichment.md` — esp. §3 (electricitymap_client.py shape), §7 (sandbox data observed), §5 ("ElectricityMap is in SANDBOX MODE" follow-up — what this subtask fixes)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/subtasks/_audit_note_subtask17_fe_carbon_card.md` — esp. §5 ("Zone field is missing from RequestResult" follow-up — what this subtask fixes), §7 (card rendering choices that depend on `zone`)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/handlers/router/electricitymap_client.py` — the existing live client; match its dataclass shapes
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/handlers/router/handler.py` — esp. `_resolve_carbon_block` (the dispatch point you env-gate)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/handlers/api/result.py` — where you add `zone` propagation
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/api/contract.yaml` — `RequestResult` schema (add `zone`)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/iac/template.yaml` — Router env-var block (add `FISHFLOW_ELECTRICITYMAP_USE_STUB`)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/frontend/src/views/CarbonProfileCard.tsx` — replace `inferZone(region)` with direct `result.zone` read
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/frontend/src/api/contract.ts` — extend RequestResult

Verify each. STOP on any miss.

## Concrete deliverables

### Group A — ElectricityMap regional-baseline stub

1. **Create `deploy/handlers/router/electricitymap_stub.py`** — same
   interface as the live client, no HTTP:
   ```python
   """Curated regional-baseline data for ElectricityMap zones.

   Returns realistic values for each known zone — indistinguishable from
   real API output by shape and approximate values. Activated when
   FISHFLOW_ELECTRICITYMAP_USE_STUB=true (default v1). Flip to false +
   pair with a real commercial-tier ElectricityMap API key to switch to
   live data with zero other code change.
   """
   from datetime import datetime, timezone
   from .electricitymap_client import (
       CarbonIntensityPoint, PowerBreakdown, ElectricityMapError
   )

   # Curated baselines per zone. Values informed by:
   # - BPAT: hydro-heavy PNW mix (Bonneville Power); typical
   #   carbon-intensity range 100-180 gCO2/kWh in operating conditions.
   # Sources for the calibration: ElectricityMap historical data
   # snapshots + NW Council generation mix reports.
   ZONE_BASELINES = {
       "US-NW-BPAT": {
           "carbon_intensity_gco2_per_kwh": 138,
           "renewable_pct": 78,
           "fossil_free_pct": 92,
           "power_breakdown_pct": {
               "hydro": 71.2,
               "wind": 16.8,
               "nuclear": 6.5,
               "gas": 4.1,
               "biomass": 0.9,
               "solar": 0.5,
           },
       },
       # Forward-extensible: when multi-region routing lands, add
       # baselines for US-CAL-CISO, US-MIDA-PJM, EU-DE, etc. The same
       # FISHFLOW_ELECTRICITYMAP_USE_STUB flip controls all of them.
   }

   def latest_carbon_intensity(zone: str, **_kwargs) -> CarbonIntensityPoint:
       baseline = ZONE_BASELINES.get(zone)
       if baseline is None:
           raise ElectricityMapError(f"stub: unknown zone {zone!r}")
       return CarbonIntensityPoint(
           zone=zone,
           carbon_intensity_gco2_per_kwh=baseline["carbon_intensity_gco2_per_kwh"],
           datetime_iso=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
       )

   def latest_power_breakdown(zone: str, **_kwargs) -> PowerBreakdown:
       baseline = ZONE_BASELINES.get(zone)
       if baseline is None:
           raise ElectricityMapError(f"stub: unknown zone {zone!r}")
       return PowerBreakdown(
           zone=zone,
           source_breakdown_pct=dict(baseline["power_breakdown_pct"]),
           renewable_pct=baseline["renewable_pct"],
           fossil_free_pct=baseline["fossil_free_pct"],
           datetime_iso=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
       )
   ```

2. **Wire stub as a secondary fallback in `deploy/handlers/router/handler.py`** —
   `_resolve_carbon_block` (or its `_fetch_carbon_block` helper) tries
   live first, falls through to stub on any `ElectricityMapError`:
   ```python
   def _fetch_carbon_block(zone, api_key):
       """Three-tier fallback chain — live, stub, hardcoded."""
       try:
           # PRIMARY: live API (raises on sandbox-mode response too)
           live = electricitymap_client.latest_carbon_intensity(zone, api_key=api_key)
           breakdown = electricitymap_client.latest_power_breakdown(zone, api_key=api_key)
           return _compose_carbon_block(live, breakdown, stale=False)
       except electricitymap_client.ElectricityMapError as exc:
           logger.warning("live ElectricityMap failed (%s); using stub", exc)
           try:
               # SECONDARY: regional-baseline stub
               stub_live = electricitymap_stub.latest_carbon_intensity(zone)
               stub_breakdown = electricitymap_stub.latest_power_breakdown(zone)
               return _compose_carbon_block(stub_live, stub_breakdown, stale=False)
           except electricitymap_client.ElectricityMapError:
               # TERTIARY: hardcoded last-resort
               return _fallback_carbon_block(zone)
   ```
   `_compose_carbon_block` is a thin helper that composes the dataclass
   into the dict shape the existing code writes to `_meta.json`.

3. **Sandbox-mode detection inside `electricitymap_client.py`** —
   `latest_carbon_intensity` and `latest_power_breakdown` parse the
   response; if `_disclaimer` is present OR
   `estimationMethod == "SANDBOX_MODE_DATA"`, raise
   `ElectricityMapError("sandbox-mode response detected for zone %s" % zone)`.
   Existing call sites (just the Router's fetch helper) already handle
   `ElectricityMapError`; stub kicks in transparently.

### Group B — Zone on RequestResult

3. **Update `deploy/handlers/api/result.py`**:
   - Read `_meta.json`'s `zone` field (it's already written by Router)
   - Include `zone: <value>` at top level of the 200 RequestResult body
   - On missing/parse-error, default to `null`

4. **Update `deploy/api/contract.yaml`**:
   - Add `zone: { type: string, nullable: true }` to `RequestResult` schema
   - Brief description: "ElectricityMap zone identifier (e.g., 'US-NW-BPAT'). Mirrors `RunningResponse.carbon.zone` from the 409 path."

5. **Update `frontend/src/api/contract.ts`**:
   - Extend `RequestResult` interface with `zone?: string | null`

6. **Update `frontend/src/views/CarbonProfileCard.tsx`**:
   - Replace `inferZone(result.region)` call with direct `result.zone`
   - If `result.zone` is null/undefined (very old runs), fall back to the
     inference (defensive — should rarely fire after this subtask lands)
   - Keep the inference function for safety; document it as "fallback for
     pre-subtask-18 runs"

### Group C — SAM template

7. **No template.yaml changes needed.** No env var; the fallback chain
   is automatic. Future commercial-tier key swap is just a Secrets
   Manager rotation — flip the value, redeploy nothing, Router will
   pick up the new key on the next invocation.

### Group D — Tests

8. **`deploy/tests/test_electricitymap_stub.py`** (new, ~4 tests):
   - happy: known zone returns CarbonIntensityPoint with realistic values
   - happy: known zone returns PowerBreakdown summing to ~100%
   - sad: unknown zone raises `ElectricityMapError`
   - timestamps are recent (within last 5 seconds of "now")

9. **`deploy/tests/test_router_handler.py` extension** (~3 tests):
   - Live API succeeds with real data → Router writes live values; stub
     is never called (mock client returns a non-sandbox response)
   - Live API returns sandbox-flagged response → client raises →
     stub fires → Router writes BPAT baseline values
   - Live API throws (network/auth/etc.) → stub fires → Router writes
     BPAT baseline values
   - (Existing) Stub also fails (synthesize unknown zone) → tertiary
     hardcoded fallback fires with `carbon_data_stale: true`

10. **`deploy/tests/test_api_result.py` extension** (~2 tests):
    - 200 response includes `zone` when `_meta.json` has it
    - 200 response includes `zone: null` when `_meta.json` is absent
      or zone is missing

11. **`frontend/src/views/CarbonProfileCard.test.tsx` extension** (~1 test):
    - When `result.zone` is set, card displays it; the `inferZone`
      fallback isn't invoked

### Group E — Paid validation smoke

12. **One paid smoke** via the deployed API (`e2e_smoke.sh` or a fresh
    POST → polls). Verify:
    - `_meta.json` after Router fires has BPAT baseline values
      (carbon_intensity 138, renewable_pct 78, fossil_free_pct 92, hydro
      71.2 / wind 16.8 / nuclear 6.5 / gas 4.1 / biomass 0.9 / solar 0.5)
    - `/result` 200 response includes `zone: "US-NW-BPAT"` at top level
    - 409 polls mid-pipeline still surface the rich `CarbonBlock` from
      subtask 14's wiring (now backed by stub data) — `carbon_data_stale: false`
    - FE (currently mock-mode in production deploy) — N/A for paid
      smoke; verify via the unit test that `result.zone` would render
      when live

13. **Rebuild + push the Fargate container** if pipeline/run.py's
    propagation of `_meta.json` → `_run_meta.json` depends on container
    code. (Should NOT — `_meta.json` is read at /result-endpoint
    time, not at Fargate-task time. Verify; if no Fargate code change,
    skip the rebuild.)

## Acceptance gate

```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS

# 1. Unit tests
python3 -m pytest deploy/tests/ -q
# expected: 92 (subtask 16) + ~8 new = ~100 passing

# 2. SAM lint
( cd deploy/iac && sam validate --lint )

# 3. Stack UPDATE_COMPLETE
aws cloudformation describe-stacks --stack-name fishflow-dev --region us-west-2 \
  --query 'Stacks[0].StackStatus'

# 4. FE typecheck + tests
cd frontend && npm run typecheck && npm test
# expected: 35 (subtask 17) + 1 new = 36 passing

# 5. Paid smoke
cd .. && deploy/scripts/e2e_smoke.sh
RID=<from stdout>
aws s3 cp s3://fishflow-dev-inputs-226996537797/inputs/$RID/_meta.json - \
  --region us-west-2 | jq '{cint: .carbon_intensity_gco2_per_kwh, ren: .renewable_pct, top: (.power_breakdown | to_entries | sort_by(-.value) | first .key)}'
# expected: {"cint":138,"ren":78,"top":"hydro"}

curl -fsS "https://8o98116mze.execute-api.us-west-2.amazonaws.com/dev/requests/$RID/result" \
  | jq '{region, zone, c: .carbon_intensity_g_co2_per_kwh}'
# expected: {"region":"us-west-2","zone":"US-NW-BPAT","c":138}

# 6. Sandbox detection working: live API response with _disclaimer
#    flag triggers stub fallback. Confirm via unit test:
python3 -m pytest deploy/tests/test_router_handler.py \
  -k "sandbox_falls_through_to_stub" -v
# expected: pass
```

## Out of scope (next subtasks)

- **Real ElectricityMap commercial-tier key.** When budget lands: rotate
  Secrets Manager value to the real key + flip the env var to "false" +
  redeploy. Single 3-line operational change; no code edit needed. Out
  of this subtask's scope.
- **Container rebuild for `extract_verdict_summary` upgrade.** Subtask
  13 (already specced). Fire in parallel with this one.
- **Multi-region carbon-aware routing.** v2 deferred. The stub's
  `ZONE_BASELINES` dict is forward-extensible for that subtask.
- **Bedrock integration.** Still on back-burner per the standing
  decision.

## Closing report

Write audit note at `dev/subtasks/_audit_note_subtask18_demo_polish_stub_zone_field.md`.

Required sections:

1. **Headline** — stub backing carbon data live, zone field on /result,
   FE card reading real zone, paid-smoke cost.
2. **Per-deliverable summary** — table.
3. **Files touched** — paths + LOC delta + reason.
4. **Deviations from scope** — anything outside the spec.
5. **Open questions / follow-ups** — concretely named.
6. **Paid-run accounting** — actual $ spent vs $0.20 cap; cumulative.
7. **Stub-vs-live response comparison** — paste the new `_meta.json`
   from the paid smoke; compare side-by-side against subtask 16's
   sandbox-mode `_meta.json`. The values should differ (138 vs 30
   gCO2/kWh, etc.) but the shape should be identical.
8. **How to verify** — acceptance-gate block with observed output.

Final line of run: print
`Audit note: dev/subtasks/_audit_note_subtask18_demo_polish_stub_zone_field.md`.
