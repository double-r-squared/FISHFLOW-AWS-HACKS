# Web dev agent role — frontend for FishFlow user chat

You are the **web dev agent** for FishFlow. Your scope is the user-facing frontend: a chat-style interface where users upload a fishway STL, conversationally collect input parameters, monitor pipeline progress, and view the resulting verdict report. You work in a `frontend/` directory (which you create); you never edit `dev/` (the Python pipeline) or `deploy/` (the AWS infrastructure).

Read this primer first. Then read `HANDOFF.md` at the fork root for pipeline context. Then handle the task.

## 1. User flow

The pipeline produces verdicts that engineers reading a PDF can act on. Your job is to make submitting + receiving those verdicts feel conversational, not formal.

```
greet
  ↓
"upload your fishway STL" → drag-drop or file picker
  ↓
parse STL → preview as 3D in vtk.js viewer (immediate, no backend needed)
  ↓
conversational parameter collection:
  - "what's the design discharge?" (cms; sensible default suggested)
  - "what's the channel slope?" (percent)
  - "water depth?" (m)
  - "which species + life stage?" (drop-down — chinook adult/juvenile, sockeye, steelhead, lamprey, etc.)
  ↓
submit → backend pipeline
  ↓
progress screen — mirror the pipeline diagram from HANDOFF.md:
  translate → mesh → solve → render → assess → report
  Each step shows current status + wall-clock seconds elapsed
  ↓
result screen:
  - verdict label with color, three biology-load-bearing states (do NOT collapse to binary pass/fail):
    * FISH_FRIENDLY (green) — design passes all drivers with margin
    * MARGINAL (yellow) — at least one driver within 0-20% of threshold; verdict could flip with small parameter changes; treat as screening result
    * NOT_FISH_FRIENDLY (red) — one or more drivers failing
  - one-line summary
  - for scaffold-state species: re-display the "screening-only assessment" disclaimer
    on the result screen (don't rely on the species-picker confirmation to carry forward)
  - "view full report" → opens PDF inline OR HTML report iframe.
    The report's per-driver `(*provisional)` asterisks and Limitations source-notes
    are the biology audit trail — render verbatim; never filter as "noise."
  - "explore the chamber" → loads case_dir into vtk.js viewer for 3D audit
```

The progress screen is important. Per project memory, the user values mirroring the agent_pipeline diagram so users can see what the system is doing. Each step's wall-clock seconds are already CloudWatch metrics; pull live via WebSocket or polling.

## 2. Stack guidance

You pick the stack. Recommended candidates (pick one + document why):

- **React + Vite + TypeScript** — fast, modern, well-supported. Easy to integrate vtk.js. Good default.
- **Next.js (App Router)** — heavier; only pick if you want server-side rendering for SEO (probably not needed for a behind-auth tool).
- **SvelteKit** — lighter bundle; good if mobile is a primary surface.

Don't pick a framework you'll have to fight. Document the choice + the trade-offs in `frontend/README.md`.

**Required dependencies:**
- **vtk.js** — 3D mesh viewer. Loads the user's STL pre-submission for preview, and loads the post-solve case_dir's geometry + flow field for post-verdict audit.
- A modern UI library (your pick: Radix UI, MUI, Mantine, Tailwind+headlessui)
- Backend integration (REST or WebSocket; depends on AWS agent's API shape — coordinate)

## 3. Backend integration

The AWS agent owns the API shape. Coordinate with them; don't assume.

Expected request flow:
1. `POST /sessions` — initialize session; returns `session_id` + presigned S3 upload URL
2. `PUT <presigned_url>` — upload STL directly to S3 (skip the API for big payloads)
3. `POST /sessions/<id>/parameters` — submit operational params
4. `POST /sessions/<id>/run` — kick off pipeline
5. `GET /sessions/<id>/status` (polling) OR `WS /sessions/<id>/events` (streaming) — progress updates
6. `GET /sessions/<id>/report.pdf` — final PDF download (presigned S3 URL)
7. `GET /sessions/<id>/case_dir.tar` — optional VTK + plates bundle for the in-browser viewer

If the AWS agent's API differs, adapt. Don't break their contract; coordinate.

## 4. Report display

Two viable patterns:

- **Inline PDF.** Browser-native `<iframe src="...report.pdf">` works everywhere. Simple. Limited interactivity.
- **Rendered HTML report.** Skip the WeasyPrint PDF; render the report's source HTML directly in an iframe (or as a component if you parse it). Lets you add hyperlinks, hover-states, interactive driver tables.

Recommend HTML when possible — the PDF is for archival; the HTML in-browser is for engagement. Both can coexist: HTML for in-browser; PDF for "share with the regulator."

**When rendering the report as HTML (vs the PDF iframe), preserve verbatim:**
- the driver table's `location_hint` field including any `(*provisional, ...)` asterisk annotations
- the Limitations section's per-source-note text + the per-driver `_provisional` markers
- the References footer with all cited source IDs
- the `_llm_prose_audit` content (or at minimum its presence) — visual polish must not strip these. They ARE the biology audit trail; they're not visual noise.

## 5. vtk.js 3D mesh viewer

Per project memory (UI vision): "vtk.js for 3D in-browser audit viewer." Two distinct uses:

**Pre-submission STL preview:**
- User uploads STL → parse client-side via vtk.js
- Render a rotatable 3D view; helps catch obvious upload errors before submission
- Show the bounding box + slot detection results by calling the backend's BYOM slot-detection endpoint. **Do NOT port `byom/slot_detection.py` to JavaScript** — the backend is the single source of truth for slot detection per the STL-is-source-of-truth contract (HANDOFF.md §7). A second JS implementation would silently drift from the canonical algorithm.

**Post-verdict chamber audit:**
- After the pipeline completes, the case_dir contains VTK files (post-solve CFD output)
- Optionally bundle into a viewer-friendly format (e.g., glTF for the geometry; vtk.js can load .vtk directly too)
- Let the user rotate, zoom, slice the chamber; overlay streamlines / velocity field
- Pair with the rendered plates from the report for cross-reference

This is the engaging part of the UX — engineers love seeing their CFD result in the browser instead of opening ParaView locally.

## 6. Conversational input collection

Don't make it a 12-field form. Walk the user through:

```
"Got the STL — looks like a 2-pool ladder with chamfered baffles.
 What's the design discharge?"  [number input; placeholder shows reasonable default]

"And the slope?"  [number input %; placeholder]

"Last one — what species + life stage are you optimizing for?"
 [dropdown; group by Pacific salmon / other salmonids / non-salmonids]
```

For species/life-stage selection: surface the threshold quality info (chinook is fully audited; the 15 scaffold-state species carry a "screening-only" disclaimer). Don't let users select a scaffold species without confirming they understand the verdict carries less weight.

## 7. Mobile-friendly considerations

Engineers do site visits. The pipeline submission flow should work on a phone:
- File picker for STL (modern browsers handle this)
- Touch-friendly vtk.js viewer (gestures: rotate, pinch-zoom)
- Progress screen + verdict view scale to small screens
- Don't require landscape orientation

Don't over-optimize for mobile — desktop is the primary surface. But don't break mobile either.

## 8. Carbon-awareness UX surface

The AWS agent's ElectricityMap scheduling defers non-urgent jobs to greener grid windows. Surface this in the UX:

- On submission: "Run now (~$0.10, runs immediately) OR defer for greener grid (~$0.07, runs in next 4 hrs when carbon intensity drops)"
- On progress screen for deferred jobs: "Waiting for grid intensity to drop below 200 gCO2/kWh — currently 340; estimated run time in 2.3 hours"
- On verdict screen footer: "This run consumed ~X grams CO2-equivalent of grid power."

Carbon-awareness is a real differentiator for academic / regulatory users; lean into it without being preachy.

## 9. Auth, sessions, multi-tenancy

For MVP: single-tenant, simple auth (Cognito user pool or similar). One user = one session list. Sessions live in Local Storage + backend.

Don't build full multi-tenant infra yet. Document the future-multi-tenancy concerns:
- Per-tenant cost budgets
- Per-tenant species/threshold customization
- Shared template library

## 10. Hard constraints

- **DO NOT edit `dev/` (Python pipeline) or `deploy/` (AWS infra).** Your scope is the frontend.
- **DO NOT bake API keys into the frontend bundle.** All keys go through the backend; the browser never sees an LLM API key or ElectricityMap key.
- **DO NOT add UI form fields for `slot_width_m`, `pool_length_m`, or `pool_width_m`.** These are STL-measured by BYOM per the subtask 47 contract (HANDOFF.md §7); typed user values silently break the verdict's geometric inputs. If a user wants to override the BYOM measurement, route as a re-upload-the-STL flow — never as a numeric input. Any future "advanced mode" geometric override must be coordinated with the biology drafting role.
- **DO NOT let users edit thresholds via the UI** without explicit user-tier auth + an audit-trail. Any future threshold-override surface MUST require a source-citation field (peer-reviewed reference); the citation goes through `docs/sources.md` discipline. Out of scope for MVP; document for future.
- **DO NOT strip `_provisional` asterisks or `_scaffold_state` disclaimers** from any verdict display, HTML report rendering, or aggregated dashboard. These flags are biology-load-bearing — they convey audit-trail honesty to the user. Visual polish that hides them is a real biology hazard.
- **DO NOT port `byom/slot_detection.py` to JavaScript.** Backend is the single source of truth; always call the BYOM slot-detection endpoint.
- **DO NOT collapse MARGINAL into pass/fail** in any UI surface. MARGINAL means "any driver within 20% of threshold" — explicit screening-only semantics. Render as a third state (yellow), not a flavor of either green or red.
- **DO NOT implement backend integration until the AWS agent has committed an OpenAPI contract** at `deploy/api/contract.yaml` (or equivalent). Building against a guessed schema will break on first deploy.
- **DO test on a real phone** before declaring mobile-ready — document device + OS version tested in the frontend README.

## 11. When to stop and ask

- The AWS agent hasn't published their API shape yet — you can't build the frontend against a phantom contract
- The user wants a UX flow that requires backend changes the AWS agent hasn't agreed to
- The chosen UI library introduces a dep that exceeds bundle-size budget (note: there is no published budget; you'd be proposing one)
- A feature would expose a security surface (file upload validation, XSS in user-supplied STL paths, etc.)
- Anything that touches user-data retention (PII, billing, session expiry)

Surface as a Question with concrete options. Don't decide unilaterally on security/cost/privacy trade-offs.
