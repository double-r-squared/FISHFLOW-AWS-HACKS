# Mesh validation

How FishFlow detects and handles broken or low-quality meshes. Pairs with `mesh_acquisition.md` (where to get meshes) and the architectural rule in `project_mesh_is_human_provided.md` (LLM never touches mesh geometry).

## Status

**Implemented:** `checkMesh` runs after `blockMesh` in `step_mesh`. Critical errors stop the pipeline. Warnings logged to `<case_dir>/checkMesh.log`.

**Not yet built:** LLM-assisted error interpretation (Phase 3 UI work — see below).

## What checkMesh actually catches

OpenFOAM's `checkMesh -allTopology -allGeometry` runs a battery of checks:

| Check | What can go wrong | Severity if it fails |
|---|---|---|
| Topology | Orphan faces, mismatched patches, unconnected cells | Critical — solver crashes |
| Mesh non-orthogonality | Cells skewed at large angles to neighbors | Warning at >70°, critical at >85° (numerical instability) |
| Skewness | Cells distorted relative to face centers | Warning at >1, critical at >4 |
| Aspect ratio | Cells stretched too thin | Warning at >100, usually fine for boundary layers |
| Volume jumps | Adjacent cells with very different sizes | Warning, may slow convergence |
| Face flatness | Quadrilateral faces that aren't planar | Warning, mostly affects polyhedral meshes |
| Concave cells | Cells with reflex angles | Critical — solver crashes |

`***` lines in stdout indicate critical issues. `Failed N mesh checks.` is the summary verdict for critical failures. `Mesh OK.` means clean.

## Pipeline integration

`step_mesh` flow:

1. Copy template's `mesh/blockMeshDict` into the case directory
2. Run `blockMesh` to generate the `polyMesh`
3. Run `checkMesh -allTopology -allGeometry`, capture to `<case_dir>/checkMesh.log`
4. Parse output:
   - `***` lines OR `Failed N mesh checks` → CRITICAL → fail step (stops pipeline)
   - `Mesh OK.` and no `***` → clean → continue
   - Neither marker present → warnings → continue but log "passed with warnings"
5. Return based on outcome

The CRITICAL failure path is the most important — it prevents the pipeline from running CFD on a broken mesh and producing a confident-looking verdict on garbage data. That's the most insidious failure mode (silently bad output).

## Three roles for LLMs around meshes (and which we use)

| Role | Status |
|---|---|
| **Mesh generation** (LLM invents geometry) | NEVER. Breaks the product promise — see `project_mesh_is_human_provided.md`. |
| **Mesh validation** (is this mesh OK?) | NEVER LLM. Deterministic via `checkMesh`. |
| **Error interpretation** (translate checkMesh terse output → user-readable guidance) | **YES, Phase 3+.** Genuinely value-add when a user uploads their own mesh and needs help fixing it. |
| **Mesh repair (auto)** (LLM modifies user's mesh to "fix" it) | NEVER. Same logic as generation — user expects analysis of THEIR design, not a hallucinated fix. |
| **Mesh repair (guided)** (LLM walks user through fixing it themselves) | Maybe Phase 4+. Requires careful prompt design to avoid overconfident geometry advice. |

## Phase 3 work — LLM-assisted error interpretation

Sketch of how this would integrate when we get to UI work:

1. User uploads a mesh (BYOM). FishFlow runs `checkMesh` immediately as pre-flight.
2. If critical errors: instead of just showing the raw `***` log, hand the log to an LLM with a prompt like:

   > You are a CFD mesh quality consultant. The following is checkMesh output from an OpenFOAM mesh the user uploaded. Identify the specific problems, explain in plain English what they mean, and recommend specific tools or parameter changes the user can apply to fix them. Do NOT attempt to repair the mesh yourself — only diagnose and recommend.

3. Surface the LLM's interpretation alongside the raw log. User sees: "Your mesh has 47 highly non-orthogonal cells (max 89°) clustered near the inlet patch. This typically happens when blockMeshDict has abrupt face transitions. Recommendation: split your inlet block into two with a smoother transition, OR use snappyHexMesh with `nFeatureSnapIter` increased to 30."

4. User fixes their mesh, re-uploads, re-runs validation. No FishFlow code touches the geometry.

**Implementation when we get there:** new module `fishflow/mesh/interpret_check_output.py`. Same `LLMProvider` abstraction as the existing agents. NOT in the validation hot path — only invoked when there's something to explain.

## What we'd do for serious BYOM in v1.0+

Beyond just running checkMesh:

- **Format conversion** — accept Gmsh `.msh`, I-DEAS `.unv`, OpenFOAM `polyMesh.tar.gz`, STL (with snappyHexMesh meshing). Each format has its own pre-validation step.
- **Mesh quality scoring** — beyond pass/fail, give a score 0-100 with breakdown by check. Lets users compare iterations of their mesh.
- **Visualization-only mode** — let the user visualize their mesh in the 3D viewer (vtk.js) BEFORE running any CFD, to verify it looks right.
- **Simulation-readiness gate** — minimum mesh quality threshold before we'll spend compute on the run. Configurable per depth tier (Quick tier accepts lower quality; Detailed tier requires high quality).

These are all v1.0+ work. For MVP `checkMesh` integration is sufficient.

## Tests

- `step_mesh` test: passing mesh runs through checkMesh and emits the expected log file
- (Future) deliberately broken-mesh test: insert a malformed blockMeshDict, verify pipeline fails at the validation step rather than running CFD
