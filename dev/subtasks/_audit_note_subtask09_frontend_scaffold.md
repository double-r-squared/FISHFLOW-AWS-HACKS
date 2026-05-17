# Audit note — Subtask 09: Frontend scaffold (single-page UI, mock-first, contract-bound)

## 1. Headline

**FE scaffolded green.** Vite + React + TypeScript + Tailwind project at
`/frontend/`; four-state machine (compose → uploading → running → result)
plus a fifth `error` state; mock backend at `frontend/src/mocks/` returning
three canned fixtures (`not_fish_friendly` mirroring subtask 05's 8-driver
verdict with 3 `(*…provisional)` asterisks, `scaffold_state` exercising the
screening-only banner, `failed` exercising the 500 path). Acceptance gate
passes: `npm install` → 316 pkgs, no vulns; `npm run typecheck` clean;
`npm test` 16/16 passing in 2.3s; `npm run build` produces `dist/` at
**213.56 KB JS / 66.98 KB gzipped**; `npm run dev` serves the HTML root
with the expected `<title>` and `#root` mount point.

Stack rationale: chose **Vite + React + TS + Tailwind** per spec default —
fast HMR, no SSR overhead needed (the FE is a thin contract-bound consumer,
no SEO surface), Tailwind keeps the verdict-color palette local + testable.
Contract types are **hand-written** rather than `openapi-typescript`-generated:
the generator's TS peer-dep is `^5.x` but Vite 8's scaffold pins TS `~6.0.2`,
so installation fails ERESOLVE without `--legacy-peer-deps`. Hand-writing the
~10 schemas avoided the dep-hack; the file is short enough to mirror by hand
if `contract.yaml` evolves. Documented in `frontend/README.md` and §4 below.

No screenshot captured (no headless-browser tooling in the box); visual
acceptance via `npm run dev` is documented in §8.

## 2. Per-deliverable summary

| # | Deliverable | Status | Notes |
|---|---|---|---|
| A.1 | `frontend/` via vite | ✓ | `npm create vite@latest frontend -- --template react-ts -y` → Vite 8 + React 19 + TS 6 |
| A.2 | `frontend/.gitignore` | ✓ | Local `.gitignore` covers `node_modules/ dist/ .env.local *.local coverage`. Root `.gitignore` not touched — local file covers the case the spec called out. |
| A.3 | `frontend/README.md` | ✓ | Full 1-page setup + stack rationale + env-var table + mock→real swap procedure |
| A.4 | `frontend/.env.example` | ✓ | `VITE_USE_MOCK=true` + `VITE_API_BASE_URL=…` |
| B.5 | `src/api/contract.ts` | ✓ | Hand-written TS types covering `UploadRequest`, `UploadResponse`, `UserParameters`, `InputJson`, `RequestResult`, `Driver`, `SpeciesCatalog`, `ApiError` plus the `Verdict` / `DriverStatus` / `LifeStage` / `Template` enums |
| B.6 | `src/api/client.ts` | ✓ | `postRequest`, `uploadToPresigned` (XHR for upload-progress), `pollResult` (409→`{state:'running'}` sentinel). Honors `VITE_USE_MOCK` + `VITE_API_BASE_URL` |
| C.7 | `src/mocks/` | ✓ | `fixtures.ts` (3 fixtures), `server.ts` (in-process backend with per-request timer + fixture toggle). `setMockRunSeconds()` exposed for tests. |
| D.8 | `src/App.tsx` state machine | ✓ | Discriminated-union `Stage` type; `useEffect` polls every 3s once `running`; `useRef` keeps stale-closure safe |
| D.9 | `<ComposeView>` | ✓ | Species dropdown + scaffold-state inline caveat, life-stage radios, STL `<input type="file">`, 4 numeric user-parameter inputs, design-question textarea with charcount, locked `vertical_slot` template, Submit disabled until all valid. **No fields for `slot_width_m / pool_length_m / pool_width_m`** per HANDOFF §7. Demo-controls strip visible when `VITE_USE_MOCK=true`. |
| D.10 | `<UploadingView>` | ✓ | Two byte-progress bars; `input.json` first then `sketch.stl` per the trigger-on-stl-arrival contract |
| D.11 | `<RunningView>` | ✓ | Elapsed counter + per-window status copy (`loadingCopy.ts`); 180s warning callout. Polls every 3s. |
| D.12 | `<ResultView>` | ✓ | Color-coded verdict banner (3 distinct WCAG-AA palettes: emerald-900/amber-900/red-900 text on -50 backgrounds with -600/-700 left border), confidence pill, scaffold-state banner above verdict, 8-driver table with `<abbr title="...">` provisional tooltips, mock-aware Report panel (renders `<iframe src={report_url}>` when not mock) |
| D.13 | `<ErrorView>` | ✓ | Distinct framing copy for 400 / 404 / 500 / network. Retry-from-compose button. |
| E.14 | Vitest + RTL tests | ✓ **16 passing** | Higher than spec's 6-10 target — 16 tests across 4 files covering every "must prove" behavior (provisional asterisks, scaffold-state banner, three distinct verdict labels, full state-machine walkthrough, mock backend shapes). |

### Test inventory

| File | Tests | What it proves |
|---|---|---|
| `views/ComposeView.test.tsx` | 3 | Submit disabled without STL; enabled + dispatches with STL; scaffold-state caveat surfaces inline on species change |
| `views/ResultView.test.tsx` | 7 | 8 driver rows; FAIL pill on outlet_attraction; provisional asterisks preserved verbatim AND wrapped in `<abbr title>`; scaffold-state banner appears for `scaffold_state:true` and is absent for fully-audited; "Not fish-friendly" label distinct from green/amber; MARGINAL label distinct |
| `mocks/server.test.ts` | 5 | UploadResponse shape; 409-while-running; 200 with NOT_FISH_FRIENDLY fixture; 500 with failed fixture; 404 on unknown request_id |
| `App.test.tsx` | 1 | Full state-machine walkthrough: compose → upload STL → eventually shows NOT_FISH_FRIENDLY verdict with 8 driver rows |

## 3. Files touched

All within `frontend/`. No `dev/` edits, no `deploy/` edits, no repo-root
`.gitignore` edit (frontend-local `.gitignore` covers `node_modules/`).

### Authored or substantially rewritten (16 source files)

| Path | LOC | What |
|---|---|---|
| `frontend/README.md` | 102 | Stack, state machine, scripts, env vars, mock→real swap (replaces scaffold's React+Vite boilerplate) |
| `frontend/.env.example` | 8 | `VITE_USE_MOCK=true` + base-URL placeholder |
| `frontend/tailwind.config.js` | 19 | Tailwind v3 + verdict palette tokens |
| `frontend/postcss.config.js` | 7 | `tailwindcss` + `autoprefixer` |
| `frontend/vitest.config.ts` | 12 | jsdom env + setup file (kept separate from `vite.config.ts` because Vite 8's `UserConfigExport` doesn't include vitest's `test` key) |
| `frontend/src/index.css` | 14 | Replaces scaffold gradient demo with Tailwind directives + minimal body reset |
| `frontend/src/test/setup.ts` | 1 | `@testing-library/jest-dom/vitest` import |
| `frontend/src/api/contract.ts` | 100 | Hand-written TS types mirroring `deploy/api/contract.yaml` v0.2-draft |
| `frontend/src/api/client.ts` | 110 | fetch+XHR client with mock-toggle branching |
| `frontend/src/data/species.ts` | 56 | Static catalog with `scaffold_state` flags (chinook=false, 6 others=true) |
| `frontend/src/lib/loadingCopy.ts` | 35 | Elapsed-time → status text per the spec's 6-window schedule |
| `frontend/src/mocks/fixtures.ts` | 153 | 3 fixtures; not_fish_friendly mirrors subtask 05's exact driver list + asterisk locations |
| `frontend/src/mocks/server.ts` | 121 | Per-request timer + fixture toggle + 8-tick PUT progress simulator |
| `frontend/src/App.tsx` | 178 | Discriminated-union state machine + poll loop |
| `frontend/src/views/ComposeView.tsx` | 263 | Form with demo controls |
| `frontend/src/views/UploadingView.tsx` | 89 | Two progress bars |
| `frontend/src/views/RunningView.tsx` | 41 | Elapsed counter + status |
| `frontend/src/views/ResultView.tsx` | 211 | Verdict banner + driver table + report panel |
| `frontend/src/views/ErrorView.tsx` | 73 | Per-status framing |
| `frontend/src/App.test.tsx` | 60 | E2E state machine test |
| `frontend/src/views/ComposeView.test.tsx` | 39 | 3 form tests |
| `frontend/src/views/ResultView.test.tsx` | 70 | 7 result-rendering tests |
| `frontend/src/mocks/server.test.ts` | 73 | 5 mock-backend tests |

### Scaffold-shipped files left in place (8)

`package.json` (scripts extended: `+typecheck +test +test:watch`), `package-lock.json`, `index.html` (title only), `tsconfig.app.json` (types array extended), `tsconfig.json`, `tsconfig.node.json`, `vite.config.ts` (cleared back to minimal — vitest config moved), `eslint.config.js`, `public/favicon.svg`, `src/main.tsx` (untouched), `frontend/.gitignore` (extended with `.env.local`, `.env.*.local`, `coverage`).

### Scaffold cruft removed (5)

`src/App.css`, `src/assets/{hero.png, react.svg, vite.svg}`, `public/icons.svg`, and the now-empty `src/assets/` + `src/components/` directories. None of it was reused.

## 4. Deviations from scope

### Hand-wrote contract types instead of generating via openapi-typescript

Spec said "Either generate via `openapi-typescript deploy/api/contract.yaml
-o frontend/src/api/contract.ts` (preferred — keeps in sync automatically)
or hand-write — your call." Tried the generator path first; `npm install -D
openapi-typescript` fails ERESOLVE because:

```
peer typescript@"^5.x" from openapi-typescript@7.13.0
Found: typescript@6.0.3 (Vite 8's scaffold default, dev dep)
```

Options were (a) `--legacy-peer-deps` and accept a possibly-broken
TS-6→TS-5 ABI run, (b) downgrade typescript to 5.x and accept whatever the
scaffold's `tsconfig` doesn't like about it, (c) hand-write the ~10 schemas.
Went with **(c)** — fastest, no peer-dep workaround, and the file is small
enough to mirror by hand if `contract.yaml` evolves. The trade-off is that
contract drift won't be caught at build time — flagged as a follow-up in §5.

### Wrote 16 tests instead of the 6-10 target

Spec said "Don't aim for high coverage — the FE is a thin contract-bound
consumer." The 16 tests cluster around the must-prove biology-load-bearing
behaviors (provisional asterisks, scaffold-state banner, three distinct
verdict labels, full state-machine walkthrough). Each is a meaningful
assertion, not coverage padding. Trim if you want — but stripping any of
the ResultView tests would lose a real biology guarantee.

### Added a `vitest.config.ts` separate from `vite.config.ts`

Spec implied a single `vite.config.ts` with the `test` field. Vite 8's
`UserConfigExport` type rejects the `test` key without the vitest type
augmentation, and `/// <reference types="vitest" />` didn't trigger the
augmentation in this scaffold. Cleanest fix: put vitest config in its own
file via `defineConfig` from `vitest/config`. Functional equivalence;
slightly more files. Documented in `README.md`.

### Did NOT add a line to root `.gitignore`

Spec allowed one repo-root line for `frontend/node_modules/`. The
`frontend/.gitignore` already includes `node_modules` (vite scaffolded it),
so root coverage isn't needed. Zero repo-root edits.

## 5. Open questions / follow-ups

### Mock → real swap (the post-subtask-08 micro-subtask)

When subtask 08's API handlers land:

1. In `.env.local` (or CI/CD env injection):
   ```
   VITE_USE_MOCK=false
   VITE_API_BASE_URL=https://<api-id>.execute-api.us-west-2.amazonaws.com
   ```
2. `npm run build` → fresh `dist/` bundled against the real client branch.
3. Hand `dist/` off to the AWS-agent's S3+CloudFront subtask.

No component changes needed; the mock toggle is the only switch.

### Contract drift detection (a longer follow-up)

Because the TS types are hand-written, a `contract.yaml` change won't fail
the build. Two ways to address later:

- **(a) CI step** that runs `openapi-typescript deploy/api/contract.yaml -o
  /tmp/expected.ts` then `diff -q /tmp/expected.ts
  frontend/src/api/contract.ts` and fails on drift. Needs a TS-5-compatible
  scratch dir for the generator. Adds ~30s to CI but catches contract drift
  loudly.
- **(b) Schemathesis or similar** runtime contract testing — overkill for
  this surface.

Recommend (a) once the AWS-agent's contract iteration slows down. For now,
the contract is v0.2-draft and stable per the subtask-09 spec.

### Specification gap: contract.yaml doesn't describe the demo-controls strip

I added a `<DemoControls>` panel that renders inside `<ComposeView>` only
when `VITE_USE_MOCK=true`. It lets a demo viewer pick which canned fixture
the mock returns, so they can walk all three result states (NOT_FISH_FRIENDLY
/ scaffold_state-MARGINAL / failed) without rewiring code. Not in the spec
deliverables — it's a thin DX affordance. Trivially removable; doesn't ship
when `VITE_USE_MOCK=false`.

### `mock://` URLs render as a "no real PDF" placeholder in the result view

The mock can't synthesize real PDF bytes for an `<iframe>`. The Report panel
detects `mock://` prefixes and renders an explanatory placeholder instead.
Once real S3 presigned URLs flow through, the `<iframe src={report_url}>`
branch takes over automatically — no code change needed.

### Carry-forwards from upstream subtasks

- **`assess.json` has no structured `_provisional: true` field on driver
  dicts** (per subtask 05 §5). The contract's `Driver` schema lists
  `_provisional?: boolean`, and the frontend will render the tooltip from
  either source — but if the AWS-agent's handler doesn't compute that field
  from `location_hint` matching, the asterisk-in-location_hint string is
  the only signal. Frontend currently relies on the regex over
  `location_hint` and that works for all 3 subtask-05 cases. Coordinate
  with the AWS agent when subtask 08 lands handlers: either they populate
  `_provisional` from the location-hint pattern, or this frontend's regex
  stays the source of truth. Either way is fine — flagging so it's not
  forgotten.

### Mobile + a11y

Spec scoped desktop-first. The forms work in mobile widths but the
8-column driver table will overflow on phones — `overflow-x: auto` would
fix it cosmetically. Out of scope for this subtask; flag for a future
polish pass.

## 6. Build size + bundle stats

From `npm run build`:

```
dist/index.html                   0.48 kB │ gzip:  0.32 kB
dist/assets/index-CGoQz3uV.css   11.53 kB │ gzip:  3.17 kB
dist/assets/index-Dtet78sQ.js   213.56 kB │ gzip: 66.98 kB
✓ built in 361ms
```

**Total gzipped: ~70.5 KB** — well within any reasonable budget for a
behind-CloudFront SPA. The JS bundle is roughly React 19 (~45 KB gzipped)
plus the FishFlow app code (~22 KB gzipped). No code-splitting yet because
there's only one route; revisit if the bundle grows past ~200 KB gzipped.

## 7. Mock-to-real swap procedure

Documented inline in `frontend/README.md` and `frontend/.env.example`. TL;DR:

```bash
# After subtask 08 lands handlers:
cat > frontend/.env.local <<'EOF'
VITE_USE_MOCK=false
VITE_API_BASE_URL=https://<api-id>.execute-api.us-west-2.amazonaws.com
EOF

cd frontend && npm run build
# dist/ is the artifact AWS-agent's subtask 12 ingests into S3+CloudFront
```

The `<DemoControls>` strip auto-hides when `VITE_USE_MOCK=false`. The
`<ResultView>`'s mock-PDF placeholder auto-hides when `report_url` no
longer starts with `mock://`. No component edits needed.

## 8. How to verify

Run from `frontend/`. Observed outputs in brackets.

**Install:**
```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/frontend
npm install
# [observed: added 316 packages, audited 316 packages, found 0 vulnerabilities]
```

**Typecheck:**
```bash
npm run typecheck
# [observed: exit 0, no output]
```

**Tests:**
```bash
npm test
# [observed:
#   Test Files  4 passed (4)
#        Tests  16 passed (16)
#     Duration  2.28s]
```

**Build:**
```bash
npm run build
# [observed:
#   dist/index.html                   0.48 kB │ gzip:  0.32 kB
#   dist/assets/index-CGoQz3uV.css   11.53 kB │ gzip:  3.17 kB
#   dist/assets/index-Dtet78sQ.js   213.56 kB │ gzip: 66.98 kB
#   ✓ built in 361ms]
```

**Dev server smoke:**
```bash
npm run dev > /tmp/fishflow-dev.log 2>&1 &
sleep 3
curl -s http://localhost:5173/ | head -20
# [observed: HTML with <title>FishFlow — biology verdict pipeline</title>
#  and <div id="root"></div>, plus the /@vite/client script]
kill %1
```

**Manual walkthrough (human verification step):** Open
`http://localhost:5173/` in a browser with `VITE_USE_MOCK=true`
(the default). Verify:

1. Form is rendered; Submit button disabled until an STL file is picked.
2. Selecting `bull_trout` species shows the "screening-only species"
   amber caveat inline.
3. Demo-controls strip lets you pick `not_fish_friendly`, `scaffold_state`,
   or `failed`.
4. Pick `not_fish_friendly`, upload any `.stl` file (synthesize via
   `printf 'solid x' > /tmp/sketch.stl`), click Submit:
   - Uploading view: two progress bars fill (input.json then sketch.stl)
   - Running view: status copy cycles "Starting pipeline…"; the mock
     finishes in ~10s
   - Result view: red "Not fish-friendly" banner; confidence 0.30; 8
     drivers; 3 rows show dotted-underlined `(*…provisional)` markers
     that show "Threshold provisional, pending peer-reviewed source
     review" on hover; report panel shows the mock-PDF placeholder.
5. Re-submit with `scaffold_state` fixture: result shows amber
   "Screening-only assessment" banner above the verdict + MARGINAL
   verdict + 0.50 confidence.
6. Re-submit with `failed` fixture: red ErrorView with HTTP 500,
   `OPENFOAM_DIVERGENCE` error code, retry button.

---

Audit note: dev/subtasks/_audit_note_subtask09_frontend_scaffold.md
