# Subtask 17 — FE carbon-profile card on the result page

- **Role:** web_dev agent
- **Estimated cost:** $0 (no LLM, no AWS spend; optional $0.18 final-smoke verification is deferrable to a combined demo dry-run).
- **Estimated effort:** 1.5-2.5 hours (read API docs, design card, build, test, FE redeploy).

## Goal

Build the useful, informative carbon-profile card that surfaces at the
top of `<ResultView>` once the pipeline finishes. Renders the
`carbon` block subtask 16 produces in the `/result` 200 response — full
ElectricityMap data: live carbon intensity, region + zone, full power-
breakdown by source, renewable %, fossil-free %, freshness timestamp,
and a `carbon_data_stale: true` fallback path for when ElectricityMap
was unreachable.

**Builds on subtask 15's design vocabulary.** The "prominent → collapsed"
loading-screen card shows the SAME routing info one-line during the
running state; this subtask is the **full, richer version** for the
result page, with the power-mix breakdown the loading screen
deliberately omitted.

**Read the ElectricityMap API docs end-to-end before designing.** The
backend (subtask 16) exposes the full power_breakdown map; the API has
more than just the carbon-intensity number (lifecycle vs direct
emissions, consumption-vs-production accounting for imports,
historical hourly data, country baselines). Surface what's genuinely
informative for someone running a fishway-CFD pipeline who wants to
understand the carbon impact of their run.

## Hard constraints (DO NOT VIOLATE)

- **Strictly `/frontend/` scope.** No `dev/` edits, no `deploy/` edits.
- **Bind to subtask 16's documented contract exactly.** Field names +
  casing must match the spec at
  `dev/subtasks/16_router_electricitymap_carbon_enrichment.md`. If a
  field looks wrong, surface as a Question — don't silently diverge.
- **Hand-written types pattern** per subtask 09 precedent. Extend
  `frontend/src/api/contract.ts` with the new `CarbonBlock` (or reuse
  what subtask 15 declared if 15 has landed first).
- **`carbon_data_stale: true` displays clearly** — never fake live data
  when the backend tells you it fell back. UX patterns: dim the values,
  prepend "Cached estimate", show the fallback marker prominently.
- **Card-sized, not dashboard-sized.** Lives at the top of ResultView,
  above the verdict banner. ~200-400 LOC of TSX including any inline
  SVG for visualizations.
- **WCAG AA color contrast** — accessible palette for the power-mix
  visualization. Don't rely on red/green only.
- **Honest dimensional units** (gCO₂/kWh, kWh shares as percentages).
  No "low/medium/high" abstractions.
- **No new dependencies** for visualizations — inline SVG, not chart libs.
- **Mock-first pattern** — build against subtask 16's documented shape
  using mock fixtures; flip to live with `VITE_USE_MOCK=false` once
  subtask 16's backend ships.
- **REUSE subtask 15's already-added types + fixtures.** `CarbonBlock`,
  `RunningResponse`, `ProgressBlock`, `StepEntry`, `StepStatus`,
  `StepName` are ALREADY in `frontend/src/api/contract.ts`. Carbon
  fixtures `FIXTURE_CARBON_STALE` (hardcoded BPAT fallback shape) and
  `FIXTURE_CARBON_LIVE` (forward-compat shape with `power_breakdown` +
  `renewable_pct` + datetime) are ALREADY in
  `frontend/src/mocks/fixtures.ts`. Extend `FIXTURE_CARBON_LIVE` with a
  realistic top-5 source breakdown if it's still a placeholder; do NOT
  create new fixture variables that overlap.
- **`CarbonBlock` may appear in TWO places** in the API:
  (a) `RunningResponse.carbon` on /result 409 (during running) —
  subtask 15 renders this as the routing line in `<RunningView>`
  (b) `RequestResult` on /result 200 (final verdict) — **subtask 17
  renders the full card on `<ResultView>`**
  Both surfaces share the `CarbonBlock` shape. Subtask 16 must populate
  it consistently on both paths (Router writes `_meta.json` → pipeline
  propagates to `_run_meta.json` → result 200 → FE).
- **Field-naming inconsistency between schemas is intentional, do NOT
  attempt to unify.** `CarbonBlock.carbon_intensity_gco2_per_kwh`
  (compressed) vs `RequestResult.carbon_intensity_g_co2_per_kwh`
  (separated). If your card reads from `RequestResult` on the 200 path,
  use the separated form; if it reads from a `carbon` block on a
  `RunningResponse`, use the compressed form. Same physical quantity,
  two field names depending on schema context.
- **Maintain visual consistency with subtask 15's collapsed routing bar**
  in `<RunningView>` (`us-west-2 · BPAT · 180 gCO₂/kWh · cached estimate`).
  The result-page card is the expanded version of the same visual
  vocabulary — same fonts, same intensity-value treatment, same
  cached-estimate dimming. Continuity matters.
- **DO NOT TOUCH `frontend/src/api/client.ts:uploadToPresigned`'s
  Content-Type contract.** It explicitly sets
  `xhr.setRequestHeader('Content-Type', 'application/octet-stream')`,
  paired with the server's presigned-URL ContentType in
  `deploy/handlers/api/upload_url.py`. The two declarations MUST stay
  in sync — removing either side returns HTTP 403 SignatureDoesNotMatch
  on uploads. This subtask shouldn't need to touch the upload path at
  all (it's the result page), but if any incidental edit happens in
  client.ts, the `setRequestHeader` line is load-bearing and stays.
- **Preserve subtask 15's loading-screen routing card** — this subtask
  doesn't touch RunningView; the cards are intentionally distinct
  (loading = quick orientation; result = full breakdown).

## STOP-and-ask triggers

1. **Subtask 16's audited response shape differs from the spec** — if
   16 lands and a field's casing/structure isn't what the spec
   documents, surface for canonical interpretation. Don't paper over.
2. **A power-source name appears in `power_breakdown` that's not
   one of the well-known categories** (hydro, nuclear, gas, wind, solar,
   biomass, coal, oil, geothermal, …). Surface; we may want a
   catch-all "other" bucket.
3. **Total power_breakdown percentages don't sum to ~100%** (e.g.,
   sum is 70% — imports/exports may explain the gap). Surface design
   choice: render as-is and label "domestic only", or normalize.
4. **`carbon_intensity_gco2_per_kwh` is wildly different from the BPAT
   baseline** (e.g., < 50 or > 500 — normal BPAT is 100-250). Could be
   bad ElectricityMap data or a unit confusion. Surface for backend
   investigation rather than rendering as-is.

## Files to read before starting

- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/HANDOFF.md` — esp. §3, §9
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/knowledge/agents/web_dev/web_dev.md` — your role primer
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/subtasks/16_router_electricitymap_carbon_enrichment.md` — **the canonical contract you bind to** (see §Group A for the API field shapes, §6 contract.yaml additions)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/subtasks/15_fe_checkpoint_routing_display.md` — sibling card design; **maintain visual consistency with the loading-screen routing card**
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/subtasks/_audit_note_subtask09_frontend_scaffold.md` — prior FE work; same hand-written-types + mock-first patterns
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/frontend/src/views/ResultView.tsx` — where the card goes
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/frontend/src/api/contract.ts` — where the new types go
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/frontend/src/mocks/fixtures.ts` — where the mock carbon fixtures go
- **ElectricityMap API docs:** https://static.electricitymaps.com/api/docs/index.html
  - **READ END-TO-END BEFORE DESIGNING THE CARD.** Critical for choosing
    what to surface visually vs deprioritize. The card should reflect
    informed design choices, not just "render all fields the API gives us".

Verify each path. STOP on any miss.

## Concrete deliverables

### Group A — Types

1. **Extend `frontend/src/api/contract.ts`** with the `CarbonBlock`
   type per subtask 16's spec (8 fields: `region`, `zone`,
   `carbon_intensity_gco2_per_kwh`, `carbon_data_stale`,
   `power_breakdown`, `renewable_pct`, `fossil_free_pct`,
   `carbon_data_datetime`). Reuse the type subtask 15 declared if 15
   has already landed.

2. **Extend `RequestResult` interface** with the new fields if
   subtask 16's audit confirms they're nested at the top level of the
   200 response.

### Group B — `<CarbonProfileCard>` component

3. **Create `frontend/src/views/CarbonProfileCard.tsx`** rendering
   the result-page carbon card. Design (informed by your ElectricityMap
   API doc read):

   **Card structure (suggested; refine based on API docs):**
   ```
   ┌────────────────────────────────────────────────────────────────┐
   │ ⚡ Run carbon profile                                          │
   │                                                                │
   │  us-west-2 · BPAT                       Updated 12 min ago     │
   │                                                                │
   │  152 gCO₂/kWh        68% renewable        81% fossil-free      │
   │                                                                │
   │  ┌────────────────────────────────────────────────────────┐    │
   │  │ ████ Hydro 60% ▓▓ Nuclear 18% ▒▒ Gas 12% ░░ Other 10% │    │  ← stacked bar
   │  └────────────────────────────────────────────────────────┘    │
   │                                                                │
   │  Source: ElectricityMap                                        │
   └────────────────────────────────────────────────────────────────┘
   ```

   **Required visual elements** (within the API's surface):
   - Region + zone (small / muted; no "Run in" prefix here since the
     card title already establishes context)
   - Live carbon intensity (gCO₂/kWh, prominent number)
   - Renewable % (with a "% renewable" label)
   - Fossil-free % (with a "% fossil-free" label)
   - Power breakdown as a **stacked horizontal bar** with source
     labels + percentages
   - "Updated N min/hr ago" freshness label derived from
     `carbon_data_datetime`
   - "Source: ElectricityMap" attribution

   **Stale-mode design (`carbon_data_stale: true`):**
   - Bar chart hidden (no fake breakdown)
   - "Cached estimate" banner across the card
   - Carbon-intensity value dimmed
   - Renewable / fossil-free percentages hidden (since they'd be null)
   - Card height shrinks accordingly

   **Edge cases:**
   - `power_breakdown` has < 3 sources → render all visible
   - `power_breakdown` has > 6 sources → render top 4 + "other" bucket
   - All values null but `carbon_data_stale: false` → unusual
     state; surface in audit's open-questions

4. **Wire `<CarbonProfileCard>` into `<ResultView>`** at the TOP of the
   result view (above the verdict banner). Vertical stacking:
   - Carbon card
   - Verdict banner
   - Confidence + scaffold-state banner if applicable
   - Drivers table
   - Recommendations (if not yet rendered — flag for subtask 18 bigger
     redesign; don't expand scope)
   - PDF iframe + download button

### Group C — Mocks

5. **Extend `frontend/src/mocks/fixtures.ts`** with three carbon
   variants for the demo controls:
   - `live` — full breakdown, recent datetime, carbon_data_stale=false
   - `stale` — hardcoded fallback shape (180 gCO₂/kWh BPAT, all
     breakdown fields null, carbon_data_stale=true)
   - `mixed` — partial data (e.g., breakdown present but
     renewable_pct null — edge case for visual robustness)
   The existing 3 result-state fixtures (not_fish_friendly,
   scaffold_state, failed) cross-product with these 3 carbon
   variants — demo controls let the viewer pick combinations.

### Group D — Tests

6. **`frontend/src/views/CarbonProfileCard.test.tsx`** — RTL tests.
   Target 5-7 tests:
   - Renders full breakdown with 4+ sources (stacked bar visible)
   - Renders stale-mode banner when `carbon_data_stale: true`
   - Hides breakdown bar when `power_breakdown: null`
   - Renders correct "Updated N min ago" relative time from
     `carbon_data_datetime`
   - Hides renewable_pct when null but shows it when present
   - Hides fossil_free_pct when null but shows it when present
   - Honors WCAG AA contrast on the stacked-bar palette (snapshot
     or color-contrast assertion)

7. **`frontend/src/views/ResultView.test.tsx`** — extend existing
   tests to confirm the card renders at the top + drivers table
   still works (regression).

### Group E — Build + deploy

8. **`npm run build`** produces a fresh hashed bundle. Expect bundle
   to grow ~5-10 KB gzipped (one new component + a small SVG section);
   document if it grows more than 20 KB.

9. **Run `deploy/scripts/deploy-frontend.sh`** from the repo root to
   push the new bundle to S3 + invalidate CloudFront.

10. **(Optional, $0.18)** end-to-end paid smoke: walk a real run
    through the FE in browser, confirm the card renders with live
    data (or stale fallback if subtask 16's backend hasn't shipped).
    Defer if subtask 16's paid smoke recently validated the contract
    AND you've manually inspected the card in dev-mode against the
    mock.

## Acceptance gate

```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/frontend

# 1. Typecheck
npm run typecheck

# 2. Tests
npm test
# expected: ~25+ tests passing (was 16+ from subtask 09; +4-6 from
#           subtask 15 + 5-7 from this subtask)

# 3. Build
npm run build
# expected: clean dist/, JS bundle <100 KB gzipped

# 4. Mock smoke (visual, in browser)
npm run dev
# walk through compose → result with each carbon fixture variant:
#   - live  → card shows full breakdown
#   - stale → card shows "Cached estimate" banner, no bar chart
#   - mixed → partial fields render correctly, missing fields hidden
```

## Out of scope (next subtasks)

- **Bigger result-page redesign** (slate carousel, recommendations
  panel, polish pass) — subtask 18 (TBD draft)
- **STL editor integration** — separate subtask (TBD, after demo)
- **Custom domain / CORS tightening / auth** — post-MVP
- **Historical carbon trend (hourly chart)** — could expand the card
  with a sparkline if ElectricityMap exposes it; **defer** unless
  trivial. Card-sized constraint.
- **Country / zone baseline comparison** ("BPAT is 2.5× cleaner than
  Texas") — interesting context but adds API call latency and
  complexity. Defer.
- **Lifecycle-vs-direct emissions distinction** — ElectricityMap
  exposes both; for MVP, render the one the API marks as primary.

## Closing report

Write audit note at `dev/subtasks/_audit_note_subtask17_fe_carbon_card.md`.

Required sections:

1. **Headline** — card landed, three fixture variants render correctly,
   bundle delta, FE deployed.
2. **Per-deliverable summary** — table.
3. **Files touched** — every `frontend/` file with LOC delta.
4. **Deviations from scope** — anything outside the spec.
5. **Open questions / follow-ups** — concretely named (esp. anything
   you observed in the ElectricityMap docs that's worth a future
   richer panel).
6. **Build size + bundle stats** — `npm run build` output (gzipped JS
   should stay <100 KB).
7. **Design choices** — document each visual element + the API field(s)
   that informed it. What was deliberately left out, what was deferred
   for a v2 deep-dive panel.
8. **Mock-vs-real validation** — describe each fixture variant. Once
   subtask 16 ships and the FE flips to live, document the post-flip
   verification in a follow-up note.
9. **How to verify** — acceptance-gate block with observed output.

Final line of run: print
`Audit note: dev/subtasks/_audit_note_subtask17_fe_carbon_card.md`.
