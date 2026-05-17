# Common failure modes — vertical-slot template

Known ways cases for this template fail to converge or produce bad results, with the fixes that work. Used by the error-correction loop and as context for the case-generation prompt.

## Divergence

### Relaxation factors too high
- **Symptom**: residuals oscillate or blow up after a few iterations.
- **Trigger**: `relaxationFactors.equations.U > 0.95` for high-Re flow.
- **Fix**: drop U/k/omega relaxation to 0.7, p relaxation to 0.3.

### Mesh too coarse near the slot
- **Symptom**: jet is smeared, recirculation looks weak or missing entirely.
- **Trigger**: blockMesh cell size > slot_width / 5 in the slot region.
- **Fix**: refine cells in the slot region; minimum 5–10 cells across the slot width.

### Outlet pressure BC causing backflow
- **Symptom**: time step continuity errors grow; reverse flow at outlet.
- **Trigger**: outlet placed too close to recirculation zone.
- **Fix**: extend pool length downstream, or use `inletOutlet` instead of `zeroGradient` on velocity.

## Setup errors

### Missing `wallDist` in fvSchemes
- **Symptom**: solver crashes immediately with "keyword wallDist is undefined".
- **Trigger**: kOmegaSST requires wall distance computation; missing fvSchemes section.
- **Fix**: add `wallDist { method meshWave; }` to fvSchemes.

### Missing `nut` field
- **Symptom**: solver crashes with "cannot find file 0/nut".
- **Trigger**: kOmegaSST requires turbulent viscosity field.
- **Fix**: add 0/nut with `nutkWallFunction` on walls, `calculated` elsewhere.

### Wrong solver name in OpenFOAM 12
- **Symptom**: "command not found: simpleFoam" or solver crashes on startup.
- **Trigger**: using `application simpleFoam;` in controlDict.
- **Fix**: OpenFOAM 12 uses `application foamRun; solver incompressibleFluid;` instead.

### Function object name changed
- **Symptom**: "Unknown function type solverInfo" with valid function list shown.
- **Trigger**: using `type solverInfo;` for residual monitoring.
- **Fix**: in OpenFOAM 12 use `type residuals;`.

### blockMeshDict in wrong directory
- **Symptom**: "Cannot find file system/blockMeshDict".
- **Trigger**: blockMeshDict placed in `constant/` (older OpenFOAM convention).
- **Fix**: move to `system/` — OpenFOAM 12 expects it there.

## Physics errors

### BC type mismatch with patch type
- **Symptom**: solver crashes with "patch type/BC type mismatch".
- **Trigger**: using `noSlip` on a `patch` instead of a `wall`.
- **Fix**: ensure walls have `type wall;` in blockMeshDict; `inlet` and `outlet` have `type patch;`.

### Empty patch on 3D mesh
- **Symptom**: solver crashes on first iteration; "empty patch on non-empty face set".
- **Trigger**: using `empty` BC on a patch with non-zero face area in z direction.
- **Fix**: only use `empty` for true 2D meshes (1 cell in z direction). For pseudo-2D 3D meshes, use `slip` or `symmetry`.

### Inlet velocity inconsistent with discharge
- **Symptom**: simulated flow rate doesn't match user-specified discharge.
- **Trigger**: forgetting that for 2D depth-averaged, the "depth" is implicit (1 m typically).
- **Fix**: compute U_inlet = discharge / (inlet_width * water_depth). For 2D thin-slab cases, the slab depth (typically 0.1 m in blockMesh) is geometric only — actual physical depth is in `water_depth_m`.
