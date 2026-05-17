# BYOM (Bring Your Own Mesh) preprocessor — v4

Convert a user-supplied STL of a vertical-slot ladder geometry into a
complete OpenFOAM case directory ready for the FishFlow pipeline. v4 is
the current generation; v1 / v2 / v3 history lives in subtask 34 / 35 /
36 audit notes and in this file's git history.

Locked scope (same as v1):

- **Geometry**: vertical-slot ladder topology only.
- **STL units**: meters (no auto-detection).
- **STL orientation**: streamwise axis = `x` (user rotates beforehand if
  not). y is cross-channel, z stays the depth-averaged thin slab.
- **Output dimensionality**: 2D depth-averaged (`z ∈ [0, 0.1]` m, single
  z-cell, `frontAndBack` patches end up `empty`).

## Architecture

```
byom/                       sibling to fishflow/ at the repo root
├── __init__.py             re-exports preprocess_stl
├── preprocess.py           pure function: STL bytes + dict → file dict
├── cli.py                  local CLI wrapper (writes dict to disk)
├── collapse_to_slab.py     subtask 38 v4: post-subsetMesh z-collapse +
│                           rescale + xy-pair symmetrization
├── strip_empty_patches.py  subtask 38 v4: drop zero-sized patches from
│                           polyMesh/boundary after createPatch
├── lambda_handler.py       AWS Lambda entry point (base64-encodes dict)
├── templates/              Jinja templates for system/* + description.md
└── tests/                  pytest unit + integration tests
```

**Hard rule**: no imports from `fishflow.*`. The byom package is a
deployable artifact independent of the main codebase. The main codebase
doesn't import from `byom` either.

## Snap pipeline (v4 chamber-mode chain)

Subtask 38 (Path A) replaced the v3 "snap on 1-cell-thick slab" approach
— which produced staircase walls or negative-volume cells depending on
snap controls — with a "snap in 3D, then take a slice" chain. The chain
runs end-to-end in `scripts/smoke_test.sh:step_mesh` when the case's
`system/topoSetDict_slice` is present (BYOM chamber-mode marker):

1. **3D blockMesh** — multi-z-layer scaffolding (`nz_3d=5` layers by
   default; z-thickness scales as `5 / cells_per_m` to keep 1:1:1 cell
   aspect ratio). Snap operates in 3D where vertex moves in z don't
   collide with the 2D-slab `maxInternalSkewness` constraint.
2. **surfaceFeatures + snappyHexMesh -overwrite** — castellation + snap.
   The chamber-shell STL drives `chamber_surface` wall fitting. Standard
   `snapControls` (matches `meshes/vertical_slot_chamfered_pair_3x2.5`
   reference); no z-clamp tuning needed.
3. **topoSet -dict system/topoSetDict_slice** — selects the middle
   z-layer cellSet.
4. **subsetMesh middle_layer -overwrite -noFields** — keeps only the
   middle z-layer cells. The slab thickness becomes one cell.
5. **`byom.collapse_to_slab`** — clamps z to two cluster means
   (`{z_front_mean, z_back_mean}`), linearly rescales to `[0, Z_EXTENT_M]`.
   `enforce_xy_symmetry=True` averages front/back xy pairs after
   lex-sort matching to eliminate the residual ~10-micron drift snap
   introduces on 1:1:1 meshes.
6. **topoSet -dict system/topoSetDict** — inlet/outlet/walls/frontAndBack
   face-set extraction (same as v3).
7. **createPatch -overwrite** — renames patches.
8. **`byom.strip_empty_patches`** — removes zero-sized
   `oldInternalFaces` (and any other empty source patches) so
   `patch_completer` doesn't choke on stale "internal"-type entries.
9. **restamp_patch frontAndBack → empty** — 2D-depth-averaged solver
   convention.
10. **checkMesh** — strict-grep gate (`grep -E '^\s*\*\*\*|Failed [0-9]+
    mesh check'`). Subtask 42 tightened the leading-`*` regex to include
    leading whitespace (OF12 indents some critical-error markers).

Design rationale, viability-probe data, and per-stage cell counts at
parent-repo subtask 37 + 38 audit notes (Path A choice rationale)
(why Paths A/B/C/D were rejected).

## Local CLI

```bash
$ uv pip install -r byom/requirements.txt    # or pip / venv equivalent
$ python -m byom.cli \
    --stl path/to/sketch.stl \
    --pool-length 5.2 \
    --pool-width 2.7 \
    --water-depth 1.0 \
    --slot-width 0.3 \
    --slope-pct 5.0 \
    --discharge 0.5 \
    --pool-count 2 \
    --output meshes/byom_case/
```

After the CLI runs, the output directory is a valid mesh case consumable
by the main pipeline:

```bash
$ scripts/smoke_test.sh --pipeline --mesh meshes/byom_case -y --step solve
```

The `--step solve` flag halts at CFD convergence; omit it to run the full
pipeline (assess + report).

### CLI flags (v4)

- `--topology {auto,chamber,obstacles}` — STL topology. `auto` (default)
  classifies via `closed_volume / bbox_volume` ratio (subtask 35);
  `chamber` for a closed CAD-exported surface whose interior is fluid;
  `obstacles` for scattered baffles inside a fluid box (v1 path).
- `--cells-per-m FLOAT` — background xy resolution (cells per metre).
  Subtask 39 (2026-05-13). Defaults to 40. Recommended values:
  - 40 = screening (~20k cells, ~30s solve)
  - 80 = refined (~80k cells, ~2 min solve, smoother visuals)
  - 100 = publication (~125k cells, ~3–5 min solve, finest)
- `--z-thickness-3d FLOAT` — chamber mode only. Z extent of the temporary
  3D mesh snappy operates on. **Auto-derives** from `--cells-per-m` as
  `5 / cells_per_m` when not explicitly set (preserves 1:1:1 cell aspect
  ratio across resolutions).
- `--nz-3d INT` — chamber mode only. Number of z-layers in the temporary
  3D mesh. Default 5.
- `--no-snap` — v1 escape hatch. Skip snappy entirely, emit blockMesh
  only on the padded fluid box. Useful for pathological STLs that trip
  the snap chain.

## Troubleshooting

### `checkMesh: CRITICAL ERRORS DETECTED` after `--step mesh`

The strict-grep gate in `scripts/smoke_test.sh:step_mesh` flags any
`***`-marked line in `checkMesh.log` as a critical error. The v4 chain
can produce a small number of concave / non-orthogonal cells on
chamfered geometries that the strict gate rejects but RANS solvers
tolerate fine.

Override with:

```bash
$ FISHFLOW_ALLOW_CHECKMESH_WARNINGS=1 \
    scripts/smoke_test.sh --pipeline --mesh meshes/byom_case -y --step solve
```

Use the override when checkMesh's *other* quality metrics are
comfortably within limits — typically non-orthogonality < 65, max
skewness < 4, max aspect ratio < ~20, zero negative volumes. The v4
acceptance run on sketch.stl produced 1 concave cell out of 19,608
(0.005%) at non-ortho 21.7 / 65 + skewness 2.03 / 4 — strict gate
rejected but the solver ran clean.

Read `checkMesh.log` in the case dir to confirm before overriding; if
non-orthogonality is also red or there are negative volumes, fix the
mesh rather than override.

### Snap produces unexpected geometry on a new STL

Run `byom/cli.py` with the existing `meshes/byom_chamber_v4` case +
acceptance-gate STL (`meshes/vertical_slot_chamfered_pair_pool_by_hand/
sketch.stl`) at the same `--cells-per-m` first as a known-good baseline.
If that succeeds, the new STL is the differentiating factor — verify
its closure (`m.is_closed`), its xy footprint shape, and that snap's
`locationInMesh` candidate (printed in `description.md`) lies inside
the chamber.

## AWS Lambda

Zip `byom/` + its dependencies into a deployment package, upload, set the
handler to `byom.lambda_handler.handler`, invoke via API Gateway / direct
invocation.

**Event payload**:

```json
{
  "stl_b64": "<base64-encoded STL bytes>",
  "user_parameters": {
    "pool_length_m": 5.2,
    "pool_width_m": 2.7,
    "water_depth_m": 1.0,
    "slot_width_m": 0.3,
    "slope_pct": 5.0,
    "discharge_cms": 0.5,
    "pool_count": 2
  },
  "output_name": "byom_case"
}
```

**Response** (200 path):

```json
{
  "statusCode": 200,
  "headers": {"Content-Type": "application/json"},
  "body": {
    "files": {
      "system/blockMeshDict": "<base64>",
      "system/snappyHexMeshDict": "<base64>",
      ...
    },
    "metadata": {
      "byom_version": "0.2.0",
      "n_files": 8
    }
  }
}
```

This README documents the architecture so a future deployment subtask
(API Gateway / IAM / packaging script) can wire it up without revisiting
the byom package itself. Actual deployment infrastructure is out of v1
scope.

## What gets generated

The chamber-mode preprocess pipeline produces a complete case directory:

| Path | Source |
|---|---|
| `system/blockMeshDict` | template `blockMeshDict_chamber.j2` — multi-z-layer 3D scaffold (nz_3d × cells_per_m × cells_per_m) |
| `system/snappyHexMeshDict` | template `snappyHexMeshDict_chamber.j2` — snap=true, locationInMesh at mid-3D |
| `system/surfaceFeaturesDict` | template `surfaceFeaturesDict.j2` — edge extraction for snap |
| `system/topoSetDict_slice` | template `topoSetDict_slice.j2` — middle z-layer cellSet selector |
| `system/topoSetDict` | template `topoSetDict.j2` — inlet/outlet/walls/frontAndBack face-set selector |
| `system/createPatchDict` | template `createPatchDict.j2` — patch renaming |
| `constant/triSurface/baffles.stl` | normalised STL (translated to origin + z extruded to `z_thickness_3d` for 3D snap) |
| `zones.json` | empty placeholder so downstream grep-based tools don't fail |
| `description.md` | auto-generated audit trail (input bounds vs output bounds, user_parameters, BYOM version) |

The STL is normalised in two passes:

1. **Translate to origin**: `dx = -xmin`, `dy = -ymin`, `dz = -zmin`. After
   this the STL bounds start at `(0, 0, 0)`. Geometry shape preserved.
2. **Flatten z to slab**: z is linearly rescaled so `[zmin, zmax]` →
   `[0, z_thickness_3d]` (chamber mode) or `[0, Z_EXTENT_M=0.1]`
   (obstacles / simple mode). For chamber mode the 3D thickness comes
   from `--cells-per-m`; the slab is collapsed back to `Z_EXTENT_M`
   downstream by `byom.collapse_to_slab`.

## Out of scope

- STL repair (non-manifold, degenerate triangles) — error out, don't fix.
- Unit auto-detection — warn-only if bounds look very large or very small.
- Orientation auto-detection — user rotates STL beforehand if needed.
- Multi-region STL decomposition — single combined STL → single `baffles`
  patch. Per-baffle decomposition is a future subtask.
- 3D output mesh — the final mesh is always 1-cell-thick in z (the 3D
  step is internal scaffolding).
- S3 / API Gateway integration — Lambda handler returns base64; deployment
  scripts are a separate subtask.
- Render-side STL overlay — prototyped + reverted; not coming back
  without a new design pass.

## Tests

```bash
$ python -m pytest byom/tests/
```

Tests don't depend on the main `fishflow/` codebase being importable.

## Related design notes

Detailed design history (v1 → v4 evolution, snap-tuning rejection, cell-density knob rationale, Z3 patch_attraction rule introduction, jet-stream attraction velocity origin) lives in the parent repo's subtask audit notes. The current fork ships only the as-of-today behavior; design-decision archaeology is intentionally out-of-scope here. If you need the rationale for a specific design choice, ask before re-litigating it.
