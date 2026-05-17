# Subtask 09 — Frontend scaffold (single-page UI, mock-first, contract-bound)

- **Role:** web_dev agent
- **Estimated cost:** $0 (no LLM calls; no AWS spend during scaffolding).
- **Estimated effort:** 2-3 hours (vite scaffold + 4 UI states + mock-backend + contract types + minimal tests).

## Goal

Stand up the FE in `/frontend/` against `deploy/api/contract.yaml` (v0.2-draft, stable across subtasks). Build the full four-state user flow (compose → uploading → running → result) against a **mock backend** that lives in `frontend/src/mocks/` and returns static JSON responses shaped exactly like the deployed API will. Once subtask 08 lands real API handlers, swap the mock layer for a real `fetch` via an env-var-driven API base URL — that swap is a separate trivial follow-up.

The MVP user flow per the user's earlier specification:
1. User uploads STL + parameter form
2. Pipeline runs (BYOM preflight inline, CFD solve, render, biology assess, report)
3. User sees verdict + plates + downloadable PDF in browser
4. Failure modes (bad STL, unsupported species, server error) surface honestly

## Hard constraints (DO NOT VIOLATE)

- **Strictly `frontend/` scope.** No `dev/` edits, no `deploy/` edits. The only repo-root change permitted is one line in `.gitignore` for `frontend/node_modules/` (if not already covered by the existing pattern).
- **Bind to `deploy/api/contract.yaml` exactly.** Generate TypeScript types from the OpenAPI spec (use `openapi-typescript` or hand-write — your call). Don't redesign the contract — if a field name feels wrong, surface as a Question, don't unilaterally rename.
- **Preserve `(*…provisional)` asterisks in driver `location_hint`** — render them as tooltip-enabled UI affordances (mouseover → "Threshold provisional, pending peer-reviewed source review"). Do NOT strip the asterisks before display.
- **`scaffold_state: true` species require a screening-only banner** above the verdict. Copy: "Screening-only assessment — biology thresholds for this species are draft pending peer-reviewed audit; confidence capped at 0.5."
- **Verdict colors:** `FISH_FRIENDLY` green, `MARGINAL` amber, `NOT_FISH_FRIENDLY` red. Use accessible contrast (WCAG AA at minimum).
- **Honest loading-state copy** (per user direction):
  - 0-15s: "Starting pipeline..."
  - 15-30s: "Generating CFD case (translator LLM)..."
  - 30-90s: "Running CFD solve..."
  - 90-120s: "Biology assessment..."
  - 120s+: "Generating report PDF..."
  - 180s+: "Still running — this is taking longer than usual"
  Time-elapsed heuristic since the result endpoint doesn't expose per-step state. Don't fake more granularity than we have.
- **PDF display = native browser `<iframe src={report_url}>`** for v1. No PDF.js, no fancy embed. Native works; defer custom rendering to a later subtask.
- **No vtk.js viewer in v1.** Cool but out of scope; defer.
- **No auth, no rate limiting, no user accounts.** MVP demo state.

## STOP-and-ask at start of work

1. **Tech-stack confirmation.** Default recommendation: **vite + React + TypeScript + Tailwind CSS + axios**. Lightweight, fast HMR, no SSR overhead. If you prefer SvelteKit / Next.js / plain HTML, surface the rationale. Default if unsure: vite+React+TS+Tailwind.

2. **Hosting strategy decision.** Two paths:
   - **(a) Hand off to AWS agent**: produce `frontend/dist/` static files; AWS agent adds S3 + CloudFront to the SAM template in a separate subtask (subtask 12).
   - **(b) Wire S3+CloudFront yourself**: requires `deploy/iac/template.yaml` edit which is outside web_dev's normal scope.
   Default: **(a)** — stay in frontend/. Build artifact at `frontend/dist/` is the handoff point.

## Files to read before starting

- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/HANDOFF.md` — esp. §3 role boundaries, §8 dev/deploy split
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/knowledge/agents/web_dev/web_dev.md` — your role primer
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/deploy/api/contract.yaml` — **the contract you bind to** (OpenAPI 3.0 v0.2-draft)
- `/Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/dev/subtasks/_audit_note_subtask05_migration_sweep_and_green_smoke.md` §7 — the verdict shape your UI will render (verdict label, confidence, scaffold_state, drivers array, _provisional markers in location_hint, screening_only semantics)

Verify each path. STOP on any miss.

## Concrete deliverables

### Group A — Scaffolding

1. **`frontend/` directory** at repo root. Initialize with vite (`npm create vite@latest frontend -- --template react-ts`) or your chosen stack.

2. **`frontend/.gitignore`** with standard FE excludes: `node_modules/`, `dist/`, `.env.local`, `*.log`.

3. **`frontend/README.md`** — 1-page setup guide (npm install, npm run dev, npm run build, env vars).

4. **`frontend/.env.example`** — `VITE_API_BASE_URL=http://localhost:5173/mock` for local dev; production override goes in `.env.production` or build-time injection.

### Group B — Contract binding

5. **`frontend/src/api/contract.ts`** — TypeScript types derived from `deploy/api/contract.yaml`. Either generate via `openapi-typescript deploy/api/contract.yaml -o frontend/src/api/contract.ts` (preferred — keeps in sync automatically) or hand-write. Cover at minimum: `UploadRequest`, `UploadResponse`, `RequestResult`, `Driver`, `Error`, `UserParameters`, `InputJson`, `SpeciesCatalog`.

6. **`frontend/src/api/client.ts`** — thin HTTP client. `postRequest()`, `uploadInputJson()`, `uploadStl()`, `pollResult()`. Honors `VITE_API_BASE_URL`. Uses fetch (axios optional but adds a dep).

### Group C — Mock backend

7. **`frontend/src/mocks/`** — static-JSON-based mock returning realistic responses for each endpoint:
   - `POST /requests` → returns a synthesized UploadResponse with fake presigned URLs (point at local FE-server stub endpoints that accept PUTs no-op)
   - `PUT <presigned-url>` → no-op success
   - `GET /requests/<id>/result` → for the first ~30s after a "request", returns 409 with elapsed_seconds telemetry; after 30s returns 200 with a canned RequestResult matching subtask 05's verdict (verdict=not_fish_friendly, 8 drivers, 3 provisional-marked, scaffold_state=null)
   - Includes a second canned response for `scaffold_state: true` (e.g., bull_trout) so the screening-only banner is testable
   - Includes a `_failed` mock response so the error-state UI can be exercised
   Toggle mock vs real backend via `VITE_USE_MOCK=true|false` env var.

### Group D — UI components

8. **`frontend/src/App.tsx`** — top-level state machine: `compose | uploading | running | result | error`. URL hash routing or single-page state — your call.

9. **`<ComposeView>`** — form components:
   - Species selector (dropdown driven by static catalog, mirrors contract.yaml's SpeciesCatalog shape; can be a hardcoded list for v1)
   - Life_stage radio (adult / juvenile)
   - STL file input (`<input type="file" accept=".stl">`)
   - User parameters number inputs (water_depth_m, discharge_cms, slope_pct, biological_pool_count)
   - Design question textarea (maxLength=1024)
   - Template selector (locked to `vertical_slot` for MVP — only enum value in the contract)
   - Submit button (disabled until all required fields valid)

10. **`<UploadingView>`** — progress bars for both S3 PUTs. Honest sequencing: input.json first, then sketch.stl (the .stl triggers the pipeline). Show byte progress per file.

11. **`<RunningView>`** — elapsed-time counter + cycling status message (per the loading-copy schedule in §Hard constraints). Polls `/requests/<id>/result` every 3 seconds. Soft warning at 180s+.

12. **`<ResultView>`** — verdict banner (color-coded), confidence pill, scaffold-state banner if applicable, drivers table with status icons + provisional-asterisk tooltips, inline PDF iframe, download-PDF button (anchor with `download` attribute pointing at `report_url`).

13. **`<ErrorView>`** — 400 (unsupported species), 500 (pipeline failed), 404 (unknown request_id), network errors. Honest copy with retry-from-compose button.

### Group E — Tests (minimal)

14. **Vitest + React Testing Library** light coverage. Target: 6-10 tests.
    - `<ComposeView>` validation: submit disabled until required fields filled
    - `<ResultView>` renders all 8 drivers with correct status colors
    - `<ResultView>` shows scaffold-state banner when scaffold_state=true
    - `<ResultView>` preserves provisional asterisks in location_hint
    - Mock backend returns the right shapes for happy-path + _failed + 409
    - State-machine transitions: compose → uploading → running → result

Don't aim for high coverage — the FE is a thin contract-bound consumer; the verdict shape is tested upstream in deploy/tests/.

## Tests

See Group E. Total ~6-10 new tests.

## Acceptance gate

```bash
cd /Users/NateAlmanza2022/FISHFLOW-AWS-HACKS/frontend

# 1. Install + build
npm install
npm run build
# expected: frontend/dist/ produced; build succeeds

# 2. Type-check passes
npm run typecheck   # or tsc --noEmit if you don't add the script

# 3. Tests pass
npm test            # or npx vitest run
# expected: 6-10 passing

# 4. Dev server starts + loads
npm run dev &
sleep 3
curl -s http://localhost:5173/ | head -20
# expected: HTML with the React root + vite client script
kill %1

# 5. Static smoke: open in browser, walk the full compose → uploading → running → result flow against the mock backend. Verify:
#    - Form validation
#    - Loading-state copy cycles correctly
#    - Verdict banner color + drivers table + PDF iframe render
#    - scaffold_state=true variant shows the screening-only banner
```

## Out of scope (next subtasks)

- **Bind to real API endpoint after subtask 08 lands handlers** — trivial follow-up: flip `VITE_USE_MOCK=false`, point `VITE_API_BASE_URL` at the deployed HttpApi, redeploy `dist/`. Could be its own micro-subtask.
- **Deploy `frontend/dist/` to S3+CloudFront** — AWS-agent subtask (e.g., subtask 12). Adds the static-hosting block to `deploy/iac/template.yaml`.
- **vtk.js velocity-field viewer** — future enhancement; requires VTK files uploaded alongside the PDF.
- **Per-step real status via DynamoDB** — future enhancement; replaces the elapsed-time heuristic with backend-driven status.
- **Auth, accounts, saved runs** — post-MVP.

## Closing report

Write audit note at `dev/subtasks/_audit_note_subtask09_frontend_scaffold.md`.

Required sections:

1. **Headline** — stack chosen, four states scaffolded, mock backend status, screenshot path if you captured one.
2. **Per-deliverable summary** — table.
3. **Files touched** — every file in `frontend/`, plus the `.gitignore` line at repo root if added.
4. **Deviations from scope** — any non-frontend/ writes (should be just the .gitignore line max).
5. **Open questions / follow-ups** — concretely named (esp. integration steps post-subtask-08).
6. **Build size + bundle stats** — `npm run build` reports gzipped bundle sizes; document.
7. **Mock-to-real swap procedure** — short doc on how to flip from mock to deployed API after subtask 08.
8. **How to verify** — acceptance-gate block with observed output (curl localhost, build success, test passes).

Final line of run: print `Audit note: dev/subtasks/_audit_note_subtask09_frontend_scaffold.md`.
