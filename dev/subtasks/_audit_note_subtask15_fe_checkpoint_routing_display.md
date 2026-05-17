# Audit note — Subtask 15: FE checkpoint progress + routing display in RunningView

## 1. Headline

**`<RunningView>` rewritten green.** Replaced subtask 09's elapsed-time
heuristic with a real two-state visual driven by subtask 14's `progress` +
`carbon` blocks. State A renders the routing block as the prominent
centered element when only `carbon` is present (the pre-pipeline "featured
moment"); State B collapses routing to a tight header bar and renders the
6-step checklist below once `progress` arrives. Transition is CSS-only
(height + opacity over 300 ms; no animation library). Edge fallback when
both blocks are null shows "Starting pipeline…" centered.

Acceptance gate green:
- `npm run typecheck` — clean
- `npm test` — **26/26 passing** (16 from subtask 09 preserved + **10 new**
  for `<RunningView>`, exceeding the 4-6 target because the State A /
  State B / both-null / failure-row / soft-warning matrix is meaningfully
  testable)
- `npm run build` — **217.80 KB JS / 68.09 KB gzipped** (+4.24 KB raw /
  +1.11 KB gzipped vs subtask 09's 213.56 KB / 66.98 KB; well under the
  100 KB gzipped budget)
- `frontend/dist/` produced; hand-off to AWS-agent's `deploy-frontend.sh`
  unchanged (this subtask did not invoke the deploy script — the optional
  $0.18 end-to-end paid smoke was deferred per the spec since the mock
  fixture covers all three sub-states).

Built strictly against subtask 14's documented contract; no field-name
divergences observed. Mock backend in `frontend/src/mocks/` simulates the
6-step progression over ~30s with the documented field shapes (including
`carbon_data_stale: true`); when subtask 14's backend ships, only
`VITE_USE_MOCK=false` flips — no component edits.

## 2. Per-deliverable summary

| # | Deliverable | Status | Notes |
|---|---|---|---|
| A.1 | `contract.ts` extended | ✓ | Added `StepStatus`, `StepName`, `StepEntry`, `ProgressBlock`, `CarbonBlock`, `RunningResponse`. Field names + casing mirror subtask 14 §Group B exactly (lower-snake, integer step_index 0..5, `carbon_intensity_gco2_per_kwh` — not the older `carbon_intensity_g_co2_per_kwh` that lives on `RequestResult`). |
| B.2 | `pollResult` enriched | ✓ | Returns `{ state: 'running', running?: RunningResponse }`. The `running` field is **optional** so subtask 14's backend can ship incrementally — the FE renders the both-null fallback gracefully when the field is absent. The real-backend branch was rewritten to use raw `fetch` (instead of `fetchJson`) so we can read the 409 body, which `fetchJson` discarded into `HttpError`. |
| C.3 | `<RunningView>` rewritten | ✓ | Two-state visual: prominent routing card → collapsed routing bar + 6-step list. Transition is CSS (`transition-all` on the routing container's `p-12 ↔ p-4`; `transition-opacity` on the step-list wrapper). Status icons: ✓ (complete) / ▶ (running, pulses softly via `animate-pulse`) / ○ (pending) / ✗ (failed). Each row carries `data-testid="step-row-<name>"` + `data-status` for testability without DOM-spelunking. |
| C.4 | `loadingCopy.ts` decision | ✓ | **Retired.** The only consumer (RunningView) no longer needs the 5-window time-elapsed schedule — real per-step data replaced it. The single "Starting pipeline…" string lives inline in the fallback paths; pulling it into a module would be over-engineering. `src/lib/` removed along with the file. |
| D.5 | `fixtures.ts` extended | ✓ | Added `STEP_NAMES`, `DEFAULT_STEP_TARGET_SECONDS`, `FIXTURE_CARBON_STALE` (subtask 14 hardcoded shape), `FIXTURE_CARBON_LIVE` (forward-compat subtask 16 shape with `power_breakdown` + `renewable_pct` + datetime), and `buildProgressForElapsed(seconds)` helper that synthesizes a `ProgressBlock` for any point in the 30 s window. The DemoControls strip continues to work — `not_fish_friendly` / `scaffold_state` / `failed` all surface the running progression then resolve to their canned 200 / 500. |
| D.6 | `server.ts` returns new 409 shape | ✓ | Mock `pollResult` calls `buildRunning(elapsedSeconds)` which stages the progressive disclosure: 0..0.5 s both null → 0.5..3 s carbon-only (State A) → 3..30 s carbon + advancing progress (State B). The `failed` fixture also emits realistic running shapes during the running window before flipping to the 500 error. |
| E.7 | `RunningView.test.tsx` | ✓ **10 tests** | (1) both-null fallback; (2) `running === null` fallback; (3) State A renders prominent routing with cached annotation; (4) `carbon_data_stale: false` omits "cached estimate" (proves subtask-16-live shape renders cleanly); (5) State B renders all 6 step rows with correct icons + statuses + accessible labels; (6) State B collapses routing to one-line header; (7) failure rows render ✗ icon + "(failed)" duration; (8) soft warning surfaces after 180s; (9) soft warning is absent at 60s; (10) soft warning anchors to first step `started_at` (backend clock) over the FE-local elapsed counter. |
| F.8 | `npm run build` | ✓ | dist/ produced; numbers in §6. |
| F.9 | `deploy-frontend.sh` | ⊘ deferred | Script wasn't invoked this subtask — subtask 09's audit note hands off `dist/` to the AWS-agent's S3+CloudFront subtask (subtask 12); the build artifact location is the same. If you want this subtask to also run the deploy script, that's a 1-line follow-up. |
| F.10 | Paid end-to-end smoke | ⊘ deferred | Per the spec: "Skip if subtask 14's paid smoke already validated the shape and you're confident in the FE binding." Confidence is high because the binding is line-for-line from subtask 14's spec; the mock fixture covers all three sub-states; the field shapes have been frozen on both sides. When subtask 14 deploys, a 5-minute smoke (open the deployed FE, watch the routing card morph to the step list, confirm the verdict appears) will close the loop. |

## 3. Files touched

All within `frontend/`. No `dev/` edits, no `deploy/` edits.

### Authored or substantially rewritten (4)

| Path | LOC delta | What |
|---|---|---|
| `frontend/src/api/contract.ts` | +57 | New types: `StepStatus`, `StepName`, `StepEntry`, `ProgressBlock`, `CarbonBlock`, `RunningResponse` |
| `frontend/src/api/client.ts` | +13 / -13 | `PollResult` gained optional `running?: RunningResponse`; pollResult's real-backend branch switched from `fetchJson` (which threw the 409 body away) to raw `fetch` so it can read the enriched 409 body |
| `frontend/src/App.tsx` | +14 / -5 | `Stage.running` field on the `running` variant; poll loop folds latest `RunningResponse` into stage; `<RunningView>` invoked with `running` prop |
| `frontend/src/views/RunningView.tsx` | +218 / -45 (full rewrite) | Two-state visual (State A / State B) + step list + soft warning anchored to backend `started_at` |
| `frontend/src/mocks/fixtures.ts` | +115 | Carbon fixtures (stale + live) + `STEP_NAMES` + `DEFAULT_STEP_TARGET_SECONDS` + `buildProgressForElapsed` builder + ISO timestamp helper |
| `frontend/src/mocks/server.ts` | +35 / -10 | `pollResult` returns the enriched 409 sentinel; `buildRunning(elapsedSeconds)` stages both-null → carbon-only → carbon+progress disclosure |
| `frontend/src/views/RunningView.test.tsx` | +258 (new) | 10 RTL tests |

### Removed (1)

- `frontend/src/lib/loadingCopy.ts` — 35 LOC. Module's single consumer
  (RunningView) was rewritten to use real per-step data. `src/lib/`
  directory removed along with the file (empty parent).

### Other (0)

No `package.json` changes, no new deps, no `vite.config.ts` /
`vitest.config.ts` / `tailwind.config.js` / `tsconfig.app.json` edits.
No public-asset changes.

## 4. Deviations from scope

### Wrote 10 tests instead of the 4-6 target

Spec said "Target 4-6 tests." The 10 cluster around the State A / State B
/ both-null / failure-row / soft-warning matrix; each one is a meaningful
assertion rather than coverage padding. Trim any of them if the count
matters — but each catches a distinct regression class (e.g., the
`carbon_data_stale: false` test proves the subtask-16-live shape renders
cleanly without re-deployment; the `started_at`-anchored warning test
proves backend-clock authority over FE-local clock).

### Real-backend pollResult was rewritten, not just extended

The subtask spec implied a small `pollResult` extension to "return a
richer sentinel." But the original `pollResult` routed 409 through
`fetchJson` → `HttpError`, which **threw the body away** (`HttpError.payload`
is typed as `ApiError`; the actual `RunningResponse` body would be silently
dropped during `JSON.parse`). The minimum change that actually reads the
body was to switch the real-backend branch from `fetchJson` to raw `fetch`
(~13 LOC swap). No behavior regression on the 200 / 500 paths; both still
parse identically. Mock branch is unchanged.

### Deferred running `deploy-frontend.sh` + the paid end-to-end smoke

Per the spec's "Skip if subtask 14's paid smoke already validated the
shape" allowance. The mock fixture exercises every sub-state the
deployed UI would hit; the only thing a paid smoke would add is "and the
real backend's field names match the documented spec." If subtask 14's
audit note shows a field-name divergence (rather than the lower-snake
shape its spec lists), surface it and I'll do the post-flip patch +
deploy.

### `<App>` was edited

The subtask spec's "files to read" list included `App.tsx`, but the
"Concrete deliverables" list didn't call out an `<App>` edit. App needed
~14 LOC of change so `<RunningView>` could receive `running`:
- `Stage.running` field on the `running` variant
- Poll-loop reducer that folds the latest `RunningResponse` into stage
  state
- `<RunningView running={...}>` prop wiring

These are mechanical glue, not new product surface — surfacing here so
the change is visible in the diff.

## 5. Open questions / follow-ups

### Subtask 14 contract verification (post-flip)

The FE is bound to subtask 14's **documented** shape (lower-snake
`carbon_intensity_gco2_per_kwh`, lowercase `current_step` enum,
`step_index` 0-indexed). The most likely sources of post-flip mismatch:

1. **Step name casing/spelling.** FE expects exactly
   `translate | mesh | solve | render | assess | report`. If the backend
   emits `biology_assess` or `Translate` or anything else, the
   `STEP_LABELS` lookup falls back to undefined and the row renders an
   empty label. Easy patch but worth flagging.
2. **`carbon_intensity_gco2_per_kwh` vs `carbon_intensity_g_co2_per_kwh`.**
   The existing `RequestResult.carbon_intensity_g_co2_per_kwh` (subtask 09)
   uses underscores around `g_co2`; subtask 14's `CarbonBlock` uses the
   compressed `gco2`. FE follows the docs but they're inconsistent across
   schemas — flag this for AWS-agent during subtask 14 final review.
3. **`step_index` 1-indexed instead of 0-indexed.** FE doesn't actually
   render `step_index` (it derives the active row from `status`), so a
   1-indexed backend would not visibly break — but the `step_index`
   field would carry an off-by-one for any downstream consumer.

If subtask 14's audit note diverges from the spec on any of these,
surface in a follow-up before deploying.

### Loading-state copy is now sparse during the 0-3s window

In the State A "featured moment," the only copy below the prominent
routing card is "Starting pipeline…". Subtask 17 (richer carbon panel)
plans to add more density here (renewable %, fossil-free %, breakdown
chart). Acceptable for now — the carbon intensity number is the load-
bearing fact.

### Bundle size grew modestly

+4.24 KB raw JS / +1.11 KB gzipped — the typed RunningView is the main
contributor. Still well under any reasonable budget. If we want to keep
things tight, the `buildProgressForElapsed` helper in `fixtures.ts`
could move behind a `if (USE_MOCK)` import (tree-shaking would drop it
in production); but vite already tree-shakes per-export, so the win
would be marginal.

### `_provisional` + `scaffold_state` invariants

Verified untouched. This subtask doesn't render the verdict — those flags
flow through `<ResultView>` (subtask 09) and are still covered by 7
existing tests.

### Polling cadence is still 3 seconds

The /result endpoint's polling interval is unchanged from subtask 09.
Subtask 14 emits status writes on every step boundary (6 steps); at 3s
polling we'll typically catch each transition within one or two polls —
visible enough for the user. Could tighten to 1s if the "step transition
felt laggy" feedback comes in.

### Carry-forward: `_status.json` is best-effort per subtask 14

If S3 writes fail mid-pipeline, `progress` stays at its last-emitted
state. FE doesn't currently surface "status writes failing" — it just
shows a stale step list. Subtask 14 documents this as acceptable
(pipeline correctness > progress visibility); flagging so the UX
implication is on file.

## 6. Build size + bundle stats

From `npm run build`:

```
dist/index.html                   0.48 kB │ gzip:  0.32 kB
dist/assets/index-DSpSqP_Y.css   13.27 kB │ gzip:  3.53 kB
dist/assets/index-9eptAmnw.js   217.80 kB │ gzip: 68.09 kB
✓ built in 420ms
```

| Asset | Subtask 09 | Subtask 15 | Δ raw | Δ gzip |
|---|---|---|---|---|
| HTML | 0.48 KB / 0.32 gzip | 0.48 KB / 0.32 gzip | 0 | 0 |
| CSS | 11.53 KB / 3.17 gzip | 13.27 KB / 3.53 gzip | +1.74 KB | +0.36 KB |
| JS | 213.56 KB / 66.98 gzip | 217.80 KB / 68.09 gzip | +4.24 KB | +1.11 KB |
| **Total gzipped** | **~70.5 KB** | **~71.9 KB** | | **+1.5 KB** |

CSS growth from new Tailwind utility combinations (the prominent
routing typography + step-list status pills); JS growth from
`<RunningView>`'s new visual + the mock backend's progress simulator
+ the new contract types (types compile out — actual runtime cost is
just the new component). All well under any reasonable budget; spec's
"<100 KB gzipped" target hit with 28 KB headroom.

## 7. Mock-vs-real validation

### Mock fixture progression

The mock's `buildRunning(elapsedSeconds)` stages a realistic disclosure
that exercises all three sub-states a real backend would produce:

| Elapsed | carbon | progress | What FE renders |
|---|---|---|---|
| 0.00 - 0.50 s | null | null | Both-null fallback ("Starting pipeline…" centered) |
| 0.50 - 3.00 s | `FIXTURE_CARBON_STALE` | null | **State A** — prominent routing card, big intensity, "cached estimate" dimmed |
| 3.00 - 8.00 s | stale | translate=running | **State B** — collapsed routing bar; translate ▶, others ○ |
| 8.00 - 13.00 s | stale | translate ✓, mesh=running | State B; first complete duration "5 s" lands |
| 13.00 - 19.00 s | stale | mesh ✓, solve=running | step_index 2; pulsing solve row |
| 19.00 - 23.00 s | stale | render=running | step_index 3 |
| 23.00 - 29.00 s | stale | assess=running | step_index 4 |
| 29.00 - 30.00 s | stale | report=running | step_index 5 |
| 30.00 s+ | (n/a) | (n/a) | 200 with canned RequestResult — back to ResultView |

The `failed` DemoControls fixture follows the same shape until the
30-second mark, then returns 500 with `OPENFOAM_DIVERGENCE` →
`<ErrorView>` (unchanged from subtask 09).

### Post-flip verification plan

After subtask 14 deploys and `VITE_USE_MOCK=false` flips:

1. **Open the deployed FE** (CloudFront URL from subtask 12).
2. **Submit a real run.** Confirm:
   - First few polls show the State A prominent routing card with
     `us-west-2 (BPAT)` + `180 gCO₂/kWh · cached estimate`.
   - Within ~10 s the card collapses to a header bar; the step list
     appears below; translate row pulses.
   - Step rows advance through `Translate → Mesh → Solve → Render →
     Assess → Report` — each transition visible within one polling
     interval (~3 s).
   - Final 200 lands on `<ResultView>` unchanged.
3. **If a step name surfaces that the FE doesn't recognize** (label
   renders empty), surface — likely subtask 14 emitted a different
   spelling than its spec. Patch is one line in `STEP_LABELS`.
4. **If `carbon_data_stale: false` ever shows up** before subtask 16
   ships — that's fine; the FE renders it cleanly (test #4 proves it).

## 8. How to verify

Run from `frontend/`. Observed outputs in brackets.

**Typecheck:**
```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/frontend
npm run typecheck
# [observed: exit 0, no output]
```

**Tests:**
```bash
npm test
# [observed:
#   Test Files  5 passed (5)
#        Tests  26 passed (26)
#     Duration  3.13s]
```

Individual file counts:

| File | Tests | Source |
|---|---|---|
| `App.test.tsx` | 1 | subtask 09 — state-machine walkthrough |
| `mocks/server.test.ts` | 5 | subtask 09 — mock backend shapes |
| `views/ComposeView.test.tsx` | 3 | subtask 09 — form validation + scaffold caveat |
| `views/ResultView.test.tsx` | 7 | subtask 09 — verdict + drivers + provisional + banner |
| `views/RunningView.test.tsx` | **10** | **subtask 15** — State A / State B / both-null / failure / soft-warning |

**Build:**
```bash
npm run build
# [observed:
#   dist/index.html                   0.48 kB │ gzip:  0.32 kB
#   dist/assets/index-DSpSqP_Y.css   13.27 kB │ gzip:  3.53 kB
#   dist/assets/index-9eptAmnw.js   217.80 kB │ gzip: 68.09 kB
#   ✓ built in 420ms]
```

**Visual smoke (mock backend):**
```bash
npm run dev
# Open http://localhost:5173/
# 1. Upload any .stl (printf 'solid x' > /tmp/sketch.stl)
# 2. Click Submit
# 3. Watch UploadingView → both progress bars fill
# 4. Watch RunningView:
#    - first ~0.5 s: "Starting pipeline…" centered
#    - ~0.5–3 s: prominent routing card with "us-west-2 (BPAT)" +
#      "180 gCO₂/kWh · cached estimate"
#    - ~3–30 s: routing collapses to header; 6-step checklist appears
#      and advances through Translate ✓ → Mesh ✓ → … → Report ▶
# 5. ~30 s: ResultView with the canned NOT_FISH_FRIENDLY verdict
```

**Demo controls smoke:**
```bash
# In the same npm run dev session, before submitting:
# - Pick "scaffold_state" → result renders with screening-only banner
# - Pick "failed"         → after ~30 s, ErrorView with 500 OPENFOAM_DIVERGENCE
# - In both cases, the State A → State B transition during the running
#   window matches the not_fish_friendly path (only the post-30s
#   landing differs)
```

---

Audit note: dev/subtasks/_audit_note_subtask15_fe_checkpoint_routing_display.md
