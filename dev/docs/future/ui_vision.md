# UI Vision (future work)

The user-facing web app. Captures the UX flow Nate sketched out 2026-05-03. Not built yet — current MVP is CLI-only (JSON in, PDF out). This doc is the design target for Phase 3 of the roadmap.

## End-to-end user flow

```
1. Submission                   2. Progress                3. Results
   ┌─────────────────┐             ┌─────────────────┐       ┌─────────────────┐
   │ • Depth slider  │   submit    │ Pipeline graph  │       │ • Verdict       │
   │ • Model picker  │  ────────→  │ lighting up     │ ────→ │ • PDF download  │
   │ • Form fields   │             │ Cost ticking    │       │ • 3D viewer     │
   │ • Mesh upload   │             │ ETA shrinking   │       │                 │
   └─────────────────┘             └─────────────────┘       └─────────────────┘
```

## Screen 1 — Submission

### Depth-of-analysis selector → drives model choice

A slider or radio group lets users pick analysis depth without exposing model names. Each tier maps to a (translator-model, biology-model) pair selected from OpenRouter.

| Tier | Translator | Biology | Approx cost | Use case |
|---|---|---|---|---|
| **Quick screening** | Haiku 4.5 | Haiku 4.5 | ~$0.04 | Iterative design exploration; "is this in the ballpark?" |
| **Standard** | Sonnet 4.5 | Sonnet 4.5 | ~$0.20 | Default for engineering review |
| **Detailed** | Sonnet 4.5 | Opus 4.7 | ~$1.00 | Final design verification, stakeholder presentations |
| **Custom** | (user picks) | (user picks) | (computed) | Power users; A/B testing models |

The mapping lives in config (per `project_use_openrouter.md` — OpenRouter is our path to all these models). Update the table when pricing changes or new models ship.

### Custom model picker

For Custom tier: dropdown of OpenRouter models pulled live from `https://openrouter.ai/api/v1/models`. Display: name, context window, $/MTok input, $/MTok output. Filter by capability (chat, vision, etc.). Cache the catalog client-side for the session.

### Design parameter form

Per template, the form fields come from `knowledge/templates/<name>/geometry_metadata.json`. For vertical_slot specifically: pool length, pool width, slot width, water depth, discharge. Each field has min/max/default from the metadata; submission validates against ranges before reaching the agents.

The `template` field is a dropdown — initially just `vertical_slot`, grows as we add geometries.

The `species` + `life_stage` are dropdowns scoped to what's in `knowledge/species/`.

### Mesh upload

User uploads their pre-built mesh (per `project_mesh_is_human_provided.md` — LLM never generates mesh). Accept several formats:

| Format | Pipeline integration | Priority |
|---|---|---|
| OpenFOAM polyMesh (zipped) | Direct — extract into case dir | First — most CFD-native |
| Gmsh `.msh` | Convert via `gmshToFoam` (in OpenFOAM container) | Second — broad academic adoption |
| `.unv` (I-DEAS) | Convert via `ideasUnvToFoam` | Third |
| `.stl` | Run `snappyHexMesh` against it (heavier integration) | Fourth — opens custom geometries |

For MVP UI: start with OpenFOAM polyMesh + Gmsh. STL → snappyHexMesh is its own significant integration project (likely v1.0 or later).

## Screen 2 — Progress

Live progress mirroring the agent pipeline diagram (`docs/diagrams/agent_pipeline.svg`). Each step in the diagram lights up as it completes. Per-step status: pending / running / done / failed.

Live readout at the top:
- Cost so far (ticks up after each LLM step)
- Estimated total cost (predicted from depth tier × historical averages)
- ETA (predicted from per-step historical median × remaining steps)

Implementation sketch:
- Server pushes step transitions via Server-Sent Events (SSE) keyed by `job_id`
- React component subscribes to `/api/jobs/<id>/events`
- Pipeline graph rendered with reactflow or D2-Web (D2 has a JS library)
- ETA computed from `logs/<step>/*_<step>.json` aggregates over time (median duration per step per model)

## Screen 3 — Results

When the pipeline completes:
- Verdict at the top (same color-coded box style as the PDF — green / yellow / red)
- Summary text from the Biology agent
- "Download PDF report" button (the existing `<case_dir>/_report/report.pdf`)
- Embedded 3D viewer (see below)

## 3D in-browser flow visualization

A WebGL viewer that lets the user navigate the simulation results — rotate, zoom, slice, change scalar field. The PDF report is static; this is the interactive audit tool.

### Implementation path: `vtk.js`

[vtk.js](https://kitware.github.io/vtk-js/) is the WebGL port of VTK by Kitware (the people who make ParaView). It's the natural choice because:

- It reads the same VTK files our `render` step already produces (no extra conversion needed in the pipeline)
- Native support for unstructured grids, scalar fields, vector fields, streamlines, isosurfaces, slicing
- Reasonable bundle size (~1-2 MB gzipped)
- Active maintenance (Kitware, the original VTK team)

Architecture:
1. Pipeline already runs `foamToVTK` in the render step → produces `<case_dir>/VTK/case_<time>.vtk`
2. Server serves the `.vtk` file (or, better, converts to vtk.js's preferred binary `.vti` format) at `/api/jobs/<id>/mesh.vtk`
3. React component loads it with `vtk.js`'s `vtkReader` and renders into a `<canvas>`
4. UI controls: scalar field selector (|U|, k, ω, p), colormap picker, view reset, streamline seed-point picker, slice plane controls

For very large meshes (>1M cells, future 3D cases), we'd add server-side decimation or progressive loading. Not needed for MVP-scale 2D vertical-slot cases (~2k cells).

### Alternative paths considered

- **Three.js + custom mesh parsing** — possible, but reimplements what vtk.js already does well. Skip.
- **Plotly 3D** — easy to integrate, but limited for CFD-specific operations (streamlines, clipping). Use only if vtk.js proves too heavy.
- **ParaView Web** — most powerful option, but requires running a ParaView server alongside our stack. Skip unless we hit a wall with vtk.js.
- **Pre-rendered angle PNGs** — fallback if all else fails; not interactive but cheap. Always-available baseline.

### What the 3D viewer is FOR

Not "another way to render the same data." It's an **audit tool** — the engineer wants to verify the simulation matches their intuition before trusting the verdict. They want to:

- Rotate and confirm the geometry matches their design
- Slice through the recirculation zone and see the velocity profile
- Toggle between scalar fields to see if anything looks wrong (e.g. asymmetric flow that shouldn't be)
- Place streamlines at custom seed points to trace specific flow paths

This is what makes the report defensible — the engineer didn't just take an LLM's word for it; they audited the underlying simulation themselves.

## Tech stack (rough)

- **Frontend**: React + Vite (per roadmap Phase 3)
- **Pipeline status streaming**: Server-Sent Events from a FastAPI/Flask backend
- **Auth**: Cognito (per roadmap)
- **Storage**: case files + plates + PDFs in S3, served via signed URLs
- **3D viewer**: vtk.js
- **State**: React Query for backend sync; local state for UI (sliders, form, model picker)

## What this DOESN'T cover

- Native mobile / desktop apps — out of scope, web-only per `project_use_openrouter.md` reasoning (portability)
- Real-time collaborative editing of designs — out of scope for MVP and v1.0
- Sharing/embedding result links externally — possibly v1.0 with signed-URL expiry

## Build order (when we get to UI work)

1. Static submission form + JSON POST to backend (replace CLI invocation)
2. Server-side job runner (the pipeline already exists; just wrap it in HTTP)
3. SSE progress stream
4. Results page with PDF download
5. vtk.js viewer integration
6. Depth-tier selector + model picker
7. Mesh upload (start with OpenFOAM polyMesh, then Gmsh)
8. Auth (Cognito) — last, because beta users get magic links
