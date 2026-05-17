# FishFlow frontend

Single-page UI for the FishFlow biology-verdict pipeline. Users upload a
fishway STL + parameter form, watch the pipeline run, and view the verdict
(FISH_FRIENDLY / MARGINAL / NOT_FISH_FRIENDLY) with the rendered PDF report
inline.

## Stack

- **Vite + React + TypeScript** — fast HMR, no SSR overhead
- **Tailwind CSS** — utility-first; verdict palette defined in `tailwind.config.js`
- **Vitest + React Testing Library** — unit tests
- **Hand-written TypeScript types** bound to `../deploy/api/contract.yaml`
  (`openapi-typescript` would force a TS-5 peer-dep regression against the
  Vite-scaffold's TS 6, and the contract is small enough to mirror by hand)

## State machine

```
compose  →  uploading  →  running  →  result
                                   ↘  error  (from any state)
```

- **compose** — `<ComposeView>` collects species, life_stage, STL file,
  user_parameters, design question. Submit disabled until valid.
- **uploading** — `<UploadingView>` shows two presigned-PUT progress bars
  (input.json first, then sketch.stl — the .stl arrival triggers the
  pipeline per the contract).
- **running** — `<RunningView>` polls `/requests/{id}/result` every 3s.
  Honest elapsed-time copy (no fake per-step granularity since the contract
  doesn't expose it).
- **result** — `<ResultView>` color-coded verdict banner, scaffold-state
  banner if applicable, drivers table with provisional-asterisk tooltips,
  inline PDF iframe + download button.
- **error** — `<ErrorView>` honest copy for 400 / 404 / 500 / network.

## Setup

```bash
cp .env.example .env.local      # toggle VITE_USE_MOCK in here
npm install
npm run dev                     # → http://localhost:5173
```

## Scripts

| Script | What it does |
|---|---|
| `npm run dev` | Vite dev server with HMR |
| `npm run build` | Type-check then production bundle into `dist/` |
| `npm run typecheck` | `tsc -b --noEmit` only |
| `npm test` | Vitest in run-once mode |
| `npm run test:watch` | Vitest watch mode |
| `npm run lint` | ESLint |
| `npm run preview` | Serve the production `dist/` locally |

## Env vars

| Var | Default | Meaning |
|---|---|---|
| `VITE_USE_MOCK` | `true` | If `true`, all API calls resolve from `src/mocks/`. Set `false` to hit the real backend. |
| `VITE_API_BASE_URL` | — | Base URL for the deployed HttpApi (used only when `VITE_USE_MOCK=false`). |

## Mock backend

`src/mocks/` returns realistic responses for each contract endpoint:

- `POST /requests` → synthesized `UploadResponse` with mock presigned URLs
- `PUT <presigned>` → no-op success (resolved in `client.ts` mock branch)
- `GET /requests/{id}/result` → returns `409` for the first ~30s of the
  request's lifetime, then `200` with a canned `RequestResult`
- Three fixtures live in `src/mocks/fixtures.ts`:
  - `not_fish_friendly` — full 8-driver verdict from subtask 05 (3 of
    which carry `(*…provisional)` asterisks in `location_hint`)
  - `scaffold_state` — same verdict but `scaffold_state: true` + capped
    `confidence`, to exercise the screening-only banner
  - `failed` — pipeline 500 to exercise `<ErrorView>`

Toggle which fixture the mock returns via the **demo controls** strip
that renders at the top of the compose view when `VITE_USE_MOCK=true`.

## Mock → real swap (post-subtask 08)

When the AWS agent's API handlers land:

```bash
# In .env.local (or production env injection):
VITE_USE_MOCK=false
VITE_API_BASE_URL=https://<api-id>.execute-api.us-west-2.amazonaws.com
```

The `client.ts` `useMock()` branch flips off; everything else routes
through real `fetch` against `contract.yaml` endpoints. No component
changes needed.

## Hosting

`npm run build` produces `dist/` — a fully static bundle. The AWS agent
adds S3 + CloudFront in a separate subtask (this frontend agent does
not edit `deploy/iac/template.yaml`).

## Out of scope (v1)

- No auth, no accounts, no rate limiting
- No PDF.js (native `<iframe>` is the v1 PDF surface)
- No vtk.js viewer (post-MVP)
- No per-step backend-driven progress (using time-elapsed heuristic)
