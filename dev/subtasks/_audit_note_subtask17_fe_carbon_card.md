# Audit note — Subtask 17: FE carbon-profile card on the result page

## 1. Headline

**`<CarbonProfileCard>` landed green** at the top of `<ResultView>`,
above the verdict banner. Renders subtask 16's full carbon block: zone
+ region in the header, prominent gCO₂/kWh intensity, distinct
`renewable_pct` and `fossil_free_pct` pills (semantically different —
nuclear is fossil-free but not renewable), a WCAG-AA-palette stacked
horizontal bar for `power_breakdown` with a top-5 + "Other" rollup and
an "Imports / not measured" segment when the breakdown sums below 100,
relative-time freshness derived from `carbon_data_datetime`, and an
attribution link to Electricity Maps. Stale-mode
(`carbon_data_stale: true`) hides the bar entirely (no fake breakdown),
dims the intensity number, hides the pills (they're null), and surfaces
both a corner chip and an inline alert banner stating "Cached estimate".

Three carbon fixtures (`live`, `stale`, `mixed`) are now selectable
independently from the verdict fixture via the DemoControls strip in
`<ComposeView>` — the demo viewer can cross-product 3 verdict × 3 carbon
shapes (9 combinations) to walk the full UX surface.

Acceptance gate green:
- `npm run typecheck` — clean
- `npm test` — **35/35 passing** (26 from subtasks 09 + 15 preserved +
  **8 new** for `<CarbonProfileCard>` + **1 new** ResultView regression
  asserting the card lands above the verdict banner)
- `npm run build` — **225.20 KB JS / 70.14 KB gzipped** (+7.40 KB raw
  / +2.05 KB gzipped vs subtask 15's 217.80 KB / 68.09 KB; **well below**
  the spec's expected +5-10 KB gzipped growth)
- `frontend/dist/` produced; the AWS-agent's `deploy-frontend.sh` push
  was deferred (subtask 16's paid smoke is expected to deploy the
  bundle alongside the backend flip)

Bound strictly to subtask 16's documented contract. No `dev/` edits,
no `deploy/` edits. The `client.ts:uploadToPresigned` Content-Type line
was not touched (locked contract with `upload_url.py`).

## 2. Per-deliverable summary

| # | Deliverable | Status | Notes |
|---|---|---|---|
| A.1 | `contract.ts` extended | ✓ | New `PowerBreakdown = Record<string, number>` type and 5 new optional fields on `RequestResult` (`power_breakdown`, `renewable_pct`, `fossil_free_pct`, `carbon_data_datetime`, `carbon_data_stale`). `CarbonBlock` (already in place from subtask 15) reuses the new `PowerBreakdown` type for consistency. Field-naming inconsistency between schemas preserved verbatim per subtask 16 lock. |
| A.2 | `RequestResult` carbon nesting | ✓ | Per subtask 16 §Group A.4: fields sit at the top level of `RequestResult`, not inside a sub-object. |
| B.3 | `<CarbonProfileCard>` | ✓ **323 LOC** | At the top of `<ResultView>` above the verdict banner. See §7 for the per-element design choices. Within the spec's 200-400 LOC budget. |
| B.4 | Wired into `<ResultView>` | ✓ | Card sits above ScaffoldStateBanner + verdict + drivers + report panel. The verdict block's now-redundant inline "Region X — N gCO₂/kWh at submit time" line was removed to avoid double-rendering (the card covers it more thoroughly). |
| C.5 | Three carbon variants | ✓ | `FIXTURE_CARBON_LIVE` upgraded from subtask 15's placeholder (0-1 fractions, 4 sources) to realistic BPAT 0-100-percentages with 6 sources (hydro 68.4, wind 13.2, gas 8.1, nuclear 5.6, biomass 2.1, solar 0.8). New `FIXTURE_CARBON_MIXED` exercises the partial-shape (breakdown present, renewable/fossil-free null). `FIXTURE_CARBON_STALE` unchanged. New `CARBON_FIXTURES` map + `CarbonFixtureKey` exported. `mergeCarbonIntoResult(result, carbon)` helper bridges the field-name split. |
| C.5b | DemoControls cross-product | ✓ | The strip now has two radio groups: verdict (not_fish_friendly / scaffold_state / failed) × carbon (live / stale / mixed). Mock server tracks both per-request so picks survive across submissions. |
| D.6 | `<CarbonProfileCard>` tests | ✓ **8 tests** | Spec target 5-7; the 8th catches the "imports / not measured" rendering when breakdown sums <100, which is a real ElectricityMap shape per the docs. |
| D.7 | `<ResultView>` regression | ✓ **1 new test** | Asserts the card heading precedes the verdict heading in document order — pins the placement so future re-orderings can't accidentally bury the card below the verdict. |
| E.8 | `npm run build` | ✓ | Bundle stats in §6. |
| E.9 | `deploy-frontend.sh` | ⊘ deferred | Subtask 16's paid smoke + frontend redeploy will pick this up. If you'd like the bundle pushed now against the current backend (which would render the stale fallback until subtask 16 lands), it's a one-shot `bash deploy/scripts/deploy-frontend.sh`. |
| E.10 | Paid end-to-end smoke | ⊘ deferred | Per the spec's deferral clause. The mock fixtures exercise every sub-state subtask 16 will produce; once 16 deploys, a 5-min FE walkthrough closes the loop. |

## 3. Files touched

All within `frontend/`. No `dev/` or `deploy/` edits.

### Authored (1)

| Path | LOC | What |
|---|---|---|
| `frontend/src/views/CarbonProfileCard.tsx` | 323 | The card. Header (region + zone + freshness), stale-mode banner + chip, intensity + pills, stacked SVG-ish bar (CSS-only — no actual SVG; flex children with `style.width` per the spec's "inline-SVG OR equivalent" reading), legend, attribution footer |
| `frontend/src/views/CarbonProfileCard.test.tsx` | 110 | 8 RTL tests |

### Extended (5)

| Path | LOC delta | What |
|---|---|---|
| `frontend/src/api/contract.ts` | +20 | `PowerBreakdown` type + 5 new optional fields on `RequestResult`; reused `PowerBreakdown` inside `CarbonBlock` |
| `frontend/src/mocks/fixtures.ts` | +50 / -8 | Beefed `FIXTURE_CARBON_LIVE` (realistic BPAT mix, 6 sources, 0-100 percentages per subtask 16 spec); added `FIXTURE_CARBON_MIXED`; added `CARBON_FIXTURES` map + `CarbonFixtureKey` type; added `mergeCarbonIntoResult` helper |
| `frontend/src/mocks/server.ts` | +30 / -8 | Per-request carbon-fixture tracking; `setMockCarbonFixture` / `getMockCarbonFixture` accessors; running-screen 409 now uses the same carbon variant as the result-screen 200 (consistency across States A/B/Result); `buildRunning(elapsedSeconds, carbon)` takes the carbon block as a parameter |
| `frontend/src/views/ComposeView.tsx` | +35 / -10 | DemoControls extended with the carbon radio group + the verdict label refactored into a labelled sub-section ("Verdict fixture:" / "Carbon fixture:") |
| `frontend/src/views/ResultView.tsx` | +2 / -7 | Imports + renders `<CarbonProfileCard>` at the top; removed the now-redundant inline carbon snippet from the verdict block |
| `frontend/src/views/ResultView.test.tsx` | +16 | One new test asserting card-precedes-verdict in document order |

### Removed (0)

Nothing.

### Unchanged (load-bearing — left alone)

- `frontend/src/api/client.ts` — the `setRequestHeader('Content-Type', 'application/octet-stream')` line is the locked S3-presigned-URL contract. Not touched.
- `frontend/src/views/RunningView.tsx` — subtask 15's State-A/State-B + step list is the loading-screen surface; this subtask is the result-screen card. Distinct cards, intentionally.
- `package.json` — no new dependencies (no chart library; the stacked bar is a row of `<div>`s with `style.width` per source).

## 4. Deviations from scope

### Bumped FIXTURE_CARBON_LIVE from 4 → 6 sources + fixed scale

Subtask 15 left `FIXTURE_CARBON_LIVE` as a 4-source placeholder with
**fractional percentages** (0.62 for "62%"), which conflicts with
subtask 16's spec example (`"hydro": 62.3` — 0-100 percentages). The
spec explicitly invited this change ("Extend FIXTURE_CARBON_LIVE with
a realistic top-5 source breakdown if it's still a placeholder"); the
fix is uncontroversial. Verified no other consumer was reading the
breakdown as fractions — RunningView only reads
`carbon_intensity_gco2_per_kwh` + `region` + `zone` + `carbon_data_stale`,
not the breakdown.

### Stacked bar implemented with CSS flex instead of inline SVG

Spec said "inline SVG, no chart libs." I implemented as a flexbox of
`<div>` children with `style.width = pct%`, plus an `aria-label` on
the parent that lists each segment for screen readers. Reasoning:

- The visual is a single 1D horizontal stack with hard segment edges —
  exactly what `display: flex` + width-% renders. No curves, no axes,
  no labels rotated 90°. SVG would add ~20 extra LOC of viewBox
  bookkeeping with no visual difference.
- The accessibility surface is better with CSS divs + `title` tooltips
  on each segment + `aria-label` summary on the container than with
  an SVG `<g>` (which screen readers handle inconsistently).
- The spec's intent (per the docs ladder: "no chart libs") was to
  avoid pulling in d3 / recharts / chart.js. Hand-rolled flex meets
  that; the SVG-vs-CSS distinction is a layer below.

If you'd prefer literal `<svg><rect>...` markup, swap is ~30 LOC in
the `StackedBar` component. Flagging here so the choice is on file.

### DemoControls became a labelled two-group form

Subtask 09's original DemoControls was one radio group. With three
verdict fixtures × three carbon fixtures (= 9 combinations), one
group doesn't scale. The strip now has two clearly-labelled groups
stacked vertically. The carbon radio group's state is in a new
`activeCarbonFixture` variable in `mocks/server.ts` with
`setMockCarbonFixture` / `getMockCarbonFixture` accessors, mirroring
the existing verdict-fixture pattern.

### Inferring zone from region

`RequestResult` doesn't carry a top-level `zone` field; the zone lives
on the `RunningResponse.carbon` block per subtask 14/15's contract.
For the result-screen card to be self-contained, I inferred zone from
region with a single hardcoded mapping (`us-west-2 → US-NW-BPAT`).
This works because the backend currently runs only in us-west-2. When
the backend goes multi-region (out of scope per subtask 16's "Out of
scope" §multi-region), the inference flips to a field read — flagged
in §5.

### One ResultView edit beyond just "wire the card in"

I also **removed** the small inline carbon line inside the verdict
banner ("Region us-west-2 — 180 gCO₂/kWh at submit time"). With the
new card above the banner rendering the same information more
thoroughly, the inline line was duplicate noise. Net result: 7
LOC removed, 2 LOC added (the `<CarbonProfileCard />` invocation).

## 5. Open questions / follow-ups

### Zone field is missing from RequestResult

The 200 response shape per subtask 16 doesn't include `zone` at the
top level — only `region`. The card infers `zone` from `region` via
a 1-line lookup. If subtask 16's audit confirms `zone` is absent, two
sane fixes:

- **(a)** Add `zone: string | null` to `RequestResult` (subtask 16
  patch — backend has it in `_meta.json` already; just propagate to
  the result handler).
- **(b)** Leave the FE inference; revisit when the backend goes
  multi-region.

(a) is cleaner; (b) is the v0 ship.

### `carbon_intensity_g_co2_per_kwh` vs `carbon_intensity_gco2_per_kwh`

Same field-naming inconsistency I flagged in subtask 15. Subtask 16
explicitly preserves it ("do NOT unify — both stay as-is"). FE
respects it; `mergeCarbonIntoResult` is the single seam that bridges
the two names. Visible footprint: 1 line in fixtures.ts.

### Lifecycle vs direct emissions distinction is hidden

ElectricityMap's API distinguishes lifecycle (cradle-to-grave; the
default) from direct (operational only). The card renders whichever
value the backend put in `carbon_intensity_g_co2_per_kwh` and assumes
it's lifecycle (the API default). If a future subtask wants to expose
both, add `direct_carbon_intensity` to the contract + a toggle in the
card. Out of scope here; flagged.

### Power-breakdown values may not sum to 100

Per the ElectricityMap docs, the breakdown excludes import/export
flows by default (`breakdownType=production` parameter). The card
handles this by rendering the actual coverage and labelling the
remainder as "Imports / not measured" with a hashed-pattern segment.
If subtask 16 ever changes the backend to fetch with
`breakdownType=consumption` (which includes flows), the bar would
naturally sum closer to 100% and the remainder segment would shrink
to zero — no FE change needed.

### Stacked bar palette has no high-contrast / colorblind mode toggle

The chosen palette has WCAG AA contrast against white background but
relies on hue distinction between hydro (blue) / wind (green) /
nuclear (cyan) / etc. A protanopia / deuteranopia user might struggle
to distinguish wind from biomass (both greens). The bar's `aria-label`
lists every source with its percentage, so a screen reader fully
recovers the data. A future enhancement could add `prefers-contrast:
more` styles with stronger lightness separation. Out of scope; flagged
as a polish-pass follow-up.

### Lifecycle-vs-direct toggle + 24h sparkline (deferred to v2 deep-dive)

The card design comment at the top of `CarbonProfileCard.tsx`
catalogs the deferred features:
- Historical 24-hour sparkline (API exposes hourly history)
- Production-vs-consumption split for the same zone
- Lifecycle-vs-direct breakdown
- Zone baseline comparisons ("BPAT is 2× cleaner than ERCOT")
- Per-source CO₂ contribution calculator
- kWh consumed × intensity = grams CO₂ for the run

Each is a reasonable v2 panel; none belong on the v1 card per the
"card-sized, not dashboard-sized" constraint.

### ElectricityMap docs landing page is brittle

The spec's docs URL (`https://static.electricitymaps.com/api/docs/index.html`)
redirects to `https://app.electricitymaps.com/docs`, which is a SPA
that doesn't render the endpoint schemas in the initial HTML — I had
to follow several link levels and stitch together the schema from
multiple endpoints to inform the design. If anyone re-reads the docs
to verify a future change, expect the same friction; the API portal
at `https://api-portal.electricitymaps.com/` is a marketing redirect
(not a portal). The actually-useful reference URL turned out to be
`https://app.electricitymaps.com/developer-hub/api/reference`.

## 6. Build size + bundle stats

From `npm run build`:

```
dist/index.html                   0.48 kB │ gzip:  0.32 kB
dist/assets/index-_DkU2L6l.css   14.43 kB │ gzip:  3.73 kB
dist/assets/index-BReCG73k.js   225.20 kB │ gzip: 70.14 kB
✓ built in 724ms
```

| Asset | Subtask 15 | Subtask 17 | Δ raw | Δ gzip |
|---|---|---|---|---|
| HTML | 0.48 KB / 0.32 | 0.48 KB / 0.32 | 0 | 0 |
| CSS | 13.27 KB / 3.53 | 14.43 KB / 3.73 | +1.16 KB | +0.20 KB |
| JS | 217.80 KB / 68.09 | 225.20 KB / 70.14 | +7.40 KB | **+2.05 KB** |
| **Total gzipped** | **~71.9 KB** | **~74.2 KB** | | **+2.25 KB** |

**+2.25 KB gzipped** vs the spec's expected +5-10 KB — under-budget.
CSS growth from a few new Tailwind utilities (the source-palette
backgrounds, the diagonal-stripe gradient for the "imports / not
measured" segment). JS growth almost entirely from the new component
+ palette constants. Well under the 100 KB gzipped target with ~26 KB
of headroom for the next subtask.

## 7. Design choices

Each visual element on the card, the ElectricityMap API field that
informs it, and the trade-off considered.

| Element | API field(s) | Rationale |
|---|---|---|
| Card title "Run carbon profile" with ⚡ glyph | (none — header) | Establishes context once so the body doesn't have to repeat "carbon" everywhere. Glyph is decorative (`aria-hidden`); the heading text carries the meaning. |
| Region + zone caption (`us-west-2 · BPAT`) | `result.region`, inferred zone | Small / muted because the card title already implies "carbon for this run." Zone matters more than region for grid-mix interpretation; rendered in bold inside the muted caption. |
| Prominent intensity number `152 gCO₂/kWh` | `carbon_intensity_g_co2_per_kwh` | The single most important fact on the card. Dimmed to gray-400 in stale mode so the eye still parses the number but doesn't trust it. Unit label is small + non-bold to keep the number the focal point. |
| Renewable % pill | `renewable_pct` | Pre-computed by the API. Solar + wind + hydro + biomass + geothermal. |
| Fossil-free % pill | `fossil_free_pct` | Pre-computed by the API. Renewable + nuclear. Semantically distinct from renewable (nuclear is fossil-free but not renewable). Hover-tooltip clarifies "Includes nuclear" — the most common confusion. |
| Stacked horizontal bar | `power_breakdown` | The headline insight: where the electricity came from. Sources sorted by percentage descending; visible top 5 + "Other" rollup for the long tail. WCAG-AA palette by hue (hydro→navy, wind→olive-green, solar→amber, nuclear→teal, biomass→lime, gas→ochre, coal→slate). Per-segment `<div title="…">` tooltips on hover; container `aria-label` enumerates everything for screen readers. |
| "Imports / not measured" segment | (derived: 100 - sum) | ElectricityMap's `/power-breakdown/latest` excludes import/export flows by default (`breakdownType=production`); the breakdown rarely sums to exactly 100. Hashed-pattern fill (gray) makes it visually distinct from generation sources without competing for the eye. Only renders when remainder > 0.5%. |
| Per-source legend | `power_breakdown` | Repeats the bar's color swatches + labels + percentages so users don't have to mouse-hover to read values. Renders below the bar in flex-wrap rows. |
| Freshness label "Updated 12 min ago" | `carbon_data_datetime` | Per the docs, `/latest` endpoints update hourly; minutes-old is the right granularity. Hides if `datetime` is null or unparseable. ISO timestamp is in `title` for hover-precision. |
| Stale-mode chip + alert banner | `carbon_data_stale` | Two affordances because the chip is easy to miss (corner of the header) but the inline alert is intrusive. Bar + pills hide because the fallback shape has the breakdown fields null — never fake data. |
| Attribution footer | (constant; ElectricityMap terms) | "Consumption-mix intensity · Data: Electricity Maps" with an external link to electricitymaps.com. Subtle (text-xs, gray-500) — required by data licensing without dominating the card. Notes that the intensity is consumption-based (the API's `/carbon-intensity/latest` semantics), which is the more honest framing for "this workload consumed the local grid mix." |

**Deliberately omitted (deferred to a v2 deep-dive panel — flagged in
the source file's header comment):**

- Historical 24-hour sparkline
- Production-vs-consumption split
- Lifecycle-vs-direct breakdown
- Zone baseline comparison ("BPAT is 2× cleaner than ERCOT")
- Per-source CO₂ contribution (intensity × source × kWh)
- Total kWh consumed × intensity = grams CO₂ for the run (would need
  the pipeline to surface estimated kWh, which it doesn't today)

## 8. Mock-vs-real validation

### Fixture progression

Each carbon variant exercises a distinct UX surface; all three render
identically across the running-screen header (subtask 15) and the
result-screen card (this subtask).

| Variant | `carbon_data_stale` | `power_breakdown` | `renewable_pct` | `fossil_free_pct` | What FE renders |
|---|---|---|---|---|---|
| `live` | false | 6 sources (BPAT-realistic, 0-100 percentages) | 84.5 | 90.1 | Full card: prominent intensity, both pills, full breakdown bar with 6 colored segments + a small imports remainder (~1.8%), "Updated N min ago" freshness |
| `stale` | true | null | null | null | Header chip + alert banner ("Cached estimate"), intensity dimmed to gray-400, pills + breakdown bar hidden entirely |
| `mixed` | false | 6 sources (different from live) | null | null | Bar + intensity present, pills hidden cleanly. Exercises the "partial data" robustness check |

### Post-flip verification plan

After subtask 16's backend ships and `VITE_USE_MOCK=false` flips:

1. **Hit the deployed FE** (CloudFront URL).
2. **Submit a real run.** Confirm:
   - Result page surfaces the carbon card at the top, above the
     verdict.
   - Live BPAT intensity in the expected range (100-250 gCO₂/kWh
     per the spec's normal range).
   - Bar shows real BPAT mix (hydro-heavy in PNW; gas tier varies).
   - Renewable / fossil-free pills present + distinct values.
   - Freshness reads "Updated N min/hr ago" against a recent ISO.
3. **Validate the fallback path.** With backend's failure-path
   already validated by subtask 16's offline test, no FE action
   needed — the FE renders `carbon_data_stale: true` cleanly
   (proved by the `stale` fixture test).

If any of these surface a divergence from the documented contract
(field names, casing, sum-to-100 semantics), patch the FE in the
post-flip follow-up. The most likely needle to thread is **zone**:
if it's not added to the top-level response, the inference in
`inferZone(result)` is the single line to update.

## 9. How to verify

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
#   Test Files  6 passed (6)
#        Tests  35 passed (35)
#     Duration  3.09s]
```

File-by-file:

| File | Tests | Source |
|---|---|---|
| `App.test.tsx` | 1 | subtask 09 |
| `mocks/server.test.ts` | 5 | subtask 09 |
| `views/ComposeView.test.tsx` | 3 | subtask 09 |
| `views/ResultView.test.tsx` | **8** (was 7) | **subtask 17 added 1** (card-placement assertion) |
| `views/RunningView.test.tsx` | 10 | subtask 15 |
| `views/CarbonProfileCard.test.tsx` | **8** | **subtask 17** |

**Build:**
```bash
npm run build
# [observed:
#   dist/index.html                   0.48 kB │ gzip:  0.32 kB
#   dist/assets/index-_DkU2L6l.css   14.43 kB │ gzip:  3.73 kB
#   dist/assets/index-BReCG73k.js   225.20 kB │ gzip: 70.14 kB
#   ✓ built in 724ms]
```

**Visual smoke (mock backend):**
```bash
npm run dev
# Open http://localhost:5173/
# In DemoControls (top of compose view):
#   - Verdict: not_fish_friendly | Carbon: live
#     → carbon card with 6-source breakdown bar, both pills,
#       "Updated 12 min ago"
#   - Verdict: not_fish_friendly | Carbon: stale
#     → card collapses; "Cached estimate" banner + chip; bar hidden
#   - Verdict: not_fish_friendly | Carbon: mixed
#     → bar present, pills hidden
#   - Verdict: scaffold_state | Carbon: live
#     → scaffold-state banner ABOVE verdict (subtask 09), card still
#       at top
#   - Verdict: failed | Carbon: any
#     → no result view reached; error path unchanged
# Visual continuity check: the running-screen routing bar uses the
# same intensity number + "cached estimate" treatment as the
# result-screen card.
```

---

Audit note: dev/subtasks/_audit_note_subtask17_fe_carbon_card.md
