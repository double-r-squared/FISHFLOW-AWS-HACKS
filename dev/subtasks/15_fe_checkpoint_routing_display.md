# Subtask 15 — FE checkpoint progress + routing display in RunningView

- **Role:** web_dev agent
- **Estimated cost:** $0 (no LLM, no AWS spend; only paid run is optional final-smoke verification — defer if subtask 14's paid smoke already proved the backend contract).
- **Estimated effort:** 1-1.5 hours (RunningView rewrite + types + mock fixtures + tests + FE redeploy).

## Goal

Replace `<RunningView>`'s elapsed-time-heuristic loading copy with a
real step-by-step progress indicator + a routing line, both driven by
the new `progress` and `carbon` blocks in `/result`'s 409 response
(documented by subtask 14). The user now sees:

```
Running in us-west-2 (US-NW-BPAT) · 180 gCO₂/kWh · cached estimate

  ✓  Translate    28 s
  ✓  Mesh         25 s
  ▶  Solve        12 s (running)
  ○  Render
  ○  Assess
  ○  Report
```

instead of a generic "Running CFD solve..." that cycles on elapsed
time. Closes the perceived-progress gap that makes the ~3-min wait
feel broken.

**Builds against subtask 14's contract.** Mock-first pattern (proven
in subtask 09): FE wires against the documented response shape using
mocked fixtures, ships its UI; subtask 14's actual backend lands
shortly; FE flips from mock to live with zero component edits.

## Hard constraints (DO NOT VIOLATE)

- **Strictly `/frontend/` scope.** No `dev/` edits, no `deploy/` edits.
- **Bind to subtask 14's documented contract exactly.** If the
  documented shape changes mid-development, surface as a Question —
  don't silently diverge.
- **Don't regress existing tests.** 16 tests passed in subtask 09;
  all must still pass; expect ~4-6 new tests.
- **Honest copy on missing data.** If `progress: null` (very early
  poll, no status yet), show "Starting pipeline…" without faking
  step state. If `carbon: null` (pre-Router), omit the routing line
  entirely — don't show a fake intensity.
- **Preserve subtask 09's contract types pattern.** Hand-written
  `frontend/src/api/contract.ts` extended; do NOT switch to
  openapi-typescript-generated (subtask 09 documented the
  TS-version peer-dep conflict).
- **`carbon_data_stale: true` displays "cached estimate"** dimming
  in the routing line. Subtask 14's contract preserves this flag
  for the eventual switch to live data in subtask 16.

## STOP-and-ask triggers

- **Subtask 14's documented response shape disagrees with a field
  the FE needs** — surface, don't paper over.
- **A step name in subtask 14's contract doesn't match what the FE
  copy expects** (e.g., "biology_assess" vs "assess"). Surface.
- **The 409 response shape changes shape mid-poll** (e.g., some
  polls return `progress`, others omit it) — describe the observed
  shape variance and ask for the canonical interpretation.

## Files to read before starting

- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/HANDOFF.md` — esp. §3, §9
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/knowledge/agents/web_dev/web_dev.md` — your role primer
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/subtasks/14_pipeline_checkpoint_health_pings.md` — **the contract you bind to**, esp. §Group B (the 409 enrichment shape) and §Group C (contract.yaml updates). Read this carefully; treat the documented shape as canonical.
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/api/contract.yaml` — confirm subtask 14's contract is reflected here once it lands
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/frontend/src/views/RunningView.tsx` — current elapsed-time heuristic
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/frontend/src/lib/loadingCopy.ts` — elapsed-time copy you replace
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/frontend/src/api/client.ts` — `pollResult` returns the parsed 409 body's data
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/frontend/src/api/contract.ts` — extend
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/frontend/src/mocks/fixtures.ts` — add mock progress + carbon for development
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/frontend/src/mocks/server.ts` — mock backend that returns the new 409 shape during the running window

Verify each path. STOP on any miss.

## Concrete deliverables

### Group A — Types

1. **Extend `frontend/src/api/contract.ts`** with the new types per
   subtask 14's contract. Approximate shape:
   ```typescript
   export type StepStatus = 'pending' | 'running' | 'complete' | 'failed'
   export type StepName =
     'translate' | 'mesh' | 'solve' | 'render' | 'assess' | 'report'

   export interface StepEntry {
     name: StepName
     status: StepStatus
     started_at: string | null
     completed_at: string | null
     duration_s: number | null
   }

   export interface ProgressBlock {
     current_step: StepName
     step_index: number     // 0..5
     step_count: number     // always 6 for v1
     steps: StepEntry[]
   }

   export interface CarbonBlock {
     region: string
     zone: string
     carbon_intensity_gco2_per_kwh: number
     carbon_data_stale: boolean
     power_breakdown: Record<string, number> | null
     renewable_pct: number | null
     fossil_free_pct: number | null
     carbon_data_datetime: string | null
   }

   export interface RunningResponse {
     error_code: 'PIPELINE_RUNNING'
     message: string
     progress: ProgressBlock | null
     carbon: CarbonBlock | null
   }
   ```
   Read subtask 14's spec carefully to confirm field names + casing
   match exactly.

### Group B — Client updates

2. **Extend `frontend/src/api/client.ts:pollResult`**:
   - On 409, parse the body into `RunningResponse`
   - Return a richer sentinel: `{ state: 'running', running: RunningResponse }`
   - Existing `done` / `error` shapes unchanged

### Group C — RunningView rewrite

3. **Rewrite `frontend/src/views/RunningView.tsx`** with a **two-state
   visual transition** — prominent routing card during the pre-pipeline
   window, then collapse to a tight header once steps start streaming:

   **State A — Prominent routing (when `progress: null` AND `carbon` present):**
   The routing block is the dominant element on the screen:
   - Larger type (e.g., 1.5-2× the body type) for region/zone
   - Centered horizontally; vertically positioned in the upper-third
   - Three-line layout:
     - Line 1: "Running in **us-west-2 (BPAT)**" (region prominent, zone parenthesized)
     - Line 2: "**180 gCO₂/kWh** · cached estimate" (intensity prominent; dim "cached estimate" if `carbon_data_stale: true`)
     - Line 3 (small, muted): "Starting pipeline…"
   - This is the "featured moment" — the user is waiting; show them
     the carbon context now while there's nothing else to show.

   **State B — Collapsed routing header (when `progress` becomes non-null):**
   - Routing line collapses to a single tight bar at the top:
     `us-west-2 (BPAT) · 180 gCO₂/kWh · cached estimate`
   - Step list takes over the main viewport below.
   - Smooth transition (CSS height transition or opacity-fade
     ~200-300 ms; non-blocking).

   **Step list rendering (in State B):**
   - Vertical list of 6 step rows, each with:
     - Icon: ✓ (complete) | ▶ (running) | ○ (pending) | ✗ (failed)
     - Step name, title-cased ("Translate", "Mesh", "Solve", …)
     - Duration if known (`28 s` for complete; `12 s (running)` for in-flight)
   - The `running` step row may pulse softly to draw the eye.

   **Edge fallback — both `progress: null` AND `carbon: null`** (very
   first poll, before even Router has fired):
   - Show "Starting pipeline…" centered. No fake state.

   **Soft warning:** keep the existing 180s+ "this is taking longer
   than usual" message, driven by `started_at` of the first
   `running`/`complete` step, not by `RunningView`'s elapsed counter.

   **Implementation note:** the state transition logic is one ternary
   in the component: `progress === null ? <StateA /> : <StateB />`.
   The transition itself is CSS (height + opacity on the routing
   block + opacity on the step list). Keep it visually subtle —
   no flashy animation; the data shift is the news.

4. **Retire `frontend/src/lib/loadingCopy.ts`** OR keep it as the
   pre-status fallback ("Starting pipeline…"). Whichever ends up
   cleaner; document in audit.

### Group D — Mocks

5. **Extend `frontend/src/mocks/fixtures.ts`** with a "running"
   fixture progression that simulates the 6-step path over ~30s:
   - t=0..3s: `progress: null`, `carbon: { hardcoded 180 + stale: true }`
   - t=3..10s: `progress.current_step = "translate"`, step_index 0
   - t=10..15s: `current_step = "mesh"`, step_index 1
   - … etc through report
   - t=30s+: 200 with full result
   The DemoControls strip should let the demo viewer skip ahead.

6. **Update `frontend/src/mocks/server.ts`** to return the new 409
   shape during the running window (already returns 409; just
   enrich the body).

### Group E — Tests

7. **`frontend/src/views/RunningView.test.tsx`** (new or extended):
   Target 4-6 tests covering:
   - Renders 6 step rows with correct icons for each status
   - Routing header renders with `carbon` present + stale annotation
   - Routing header HIDDEN when `carbon: null`
   - Fallback "Starting pipeline…" when `progress: null`
   - Soft warning surfaces after 180s elapsed (use jest fake timers)

### Group F — Build + deploy

8. **`npm run build`** produces a fresh hashed bundle.

9. **Run `deploy/scripts/deploy-frontend.sh`** from the repo root to
   push the new bundle to S3 + invalidate CloudFront.

10. **(Optional, $0.18)** end-to-end paid smoke: open the FE in
    browser, walk through a real run, confirm:
    - Routing line surfaces during loading
    - Step list advances visibly (translate → … → report)
    - Final result view unchanged
    Skip if subtask 14's paid smoke already validated the shape and
    you're confident in the FE binding.

## Acceptance gate

```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/frontend

# 1. Typecheck
npm run typecheck

# 2. Tests
npm test
# expected: 20+ (was 16; +4-6 new)

# 3. Build
npm run build
# expected: clean dist/, JS bundle ~70-80 KB gzipped

# 4. Mock smoke (visual, in browser)
npm run dev
# walk through compose → uploading → running:
#   - routing line visible
#   - step list advances over ~30s
# end with the mock fixture's 200 result
```

## Out of scope (next subtasks)

- **Real ElectricityMap data** — subtask 16 (replaces hardcoded values
  in the same field names; this subtask renders both stale + live shapes
  identically)
- **Full carbon panel** — subtask 17 (rich card; this subtask only adds
  the routing line)
- **Sub-step granularity** — deferred
- **Bigger result-page redesign** — separate (slate carousel,
  recommendations panel, polish pass) — deferred

## Closing report

Write audit note at `dev/subtasks/_audit_note_subtask15_fe_checkpoint_routing_display.md`.

Required sections:

1. **Headline** — RunningView replaced, test count delta, bundle stats,
   FE deployed.
2. **Per-deliverable summary** — table.
3. **Files touched** — every `frontend/` file with LOC delta.
4. **Deviations from scope** — any non-frontend writes (should be none).
5. **Open questions / follow-ups** — concretely named.
6. **Build size + bundle stats** — `npm run build` output (gzipped JS
   should stay <100 KB).
7. **Mock-vs-real validation** — describe the mock fixture's
   progression. Once subtask 14 ships, document the post-flip
   verification in a follow-up note.
8. **How to verify** — acceptance-gate block with observed output.

Final line of run: print
`Audit note: dev/subtasks/_audit_note_subtask15_fe_checkpoint_routing_display.md`.
