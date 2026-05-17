#!/usr/bin/env bash
# generate_test_meshes.sh — recreate the meshes/ test-fixture geometries.
#
# meshes/ is gitignored (large generated content can re-grow on a fresh clone),
# so this script regenerates everything deterministically. Output:
#
#   meshes/baseline_3x1.5/      Canonical pool (matches template default)
#   meshes/large_pool_6x4/      2× scale — tests geometric scaling
#   meshes/narrow_pool_3x0.5/   Narrow channel — tests aspect ratio sensitivity
#
# Each directory contains:
#   blockMeshDict          — the geometry definition (used by --mesh flag)
#   description.md         — what this mesh tests, expected verdict notes
#
# Run from repo root:
#   ./scripts/generate_test_meshes.sh

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MESHES_DIR="$REPO_ROOT/meshes"
mkdir -p "$MESHES_DIR"

# ── baseline_3x1.5 — canonical reference ──────────────────────────────────────
mkdir -p "$MESHES_DIR/baseline_3x1.5"
cat > "$MESHES_DIR/baseline_3x1.5/blockMeshDict" <<'EOF'
FoamFile
{
    version     2.0;
    format      ascii;
    class       dictionary;
    object      blockMeshDict;
}

scale 1;

vertices
(
    (0   0   0  )  // 0
    (3   0   0  )  // 1
    (3   1.5 0  )  // 2
    (0   1.5 0  )  // 3
    (0   0   0.1)  // 4
    (3   0   0.1)  // 5
    (3   1.5 0.1)  // 6
    (0   1.5 0.1)  // 7
);

blocks
(
    hex (0 1 2 3 4 5 6 7) (60 30 1) simpleGrading (1 1 1)
);

edges ();

boundary
(
    inlet
    {
        type patch;
        faces ((0 4 7 3));
    }
    outlet
    {
        type patch;
        faces ((1 2 6 5));
    }
    walls
    {
        type wall;
        faces
        (
            (0 1 5 4)
            (3 7 6 2)
        );
    }
    frontAndBack
    {
        type empty;
        faces
        (
            (0 3 2 1)
            (4 5 6 7)
        );
    }
);
EOF

cat > "$MESHES_DIR/baseline_3x1.5/description.md" <<'EOF'
# baseline_3x1.5

Canonical reference mesh — matches the template default at
`knowledge/templates/vertical_slot/mesh/blockMeshDict`.

- Pool: 3.0 m × 1.5 m × 0.1 m (depth-averaged 2D thin slab)
- Mesh: 60 × 30 × 1 cells = 1800 cells
- Aspect ratio: 2:1 (length:width)

## Expected verdict

With the default sample input (juvenile Chinook, Q=0.25 m³/s, depth=1.0 m):
**fish_friendly** — peak |U| ~0.17 m/s, well below all juvenile thresholds.

This is the sanity-check baseline. If this case ever gets a non-friendly
verdict, something fundamental is broken.

## What this tests

Pipeline correctness on known-good geometry. Should always pass.
EOF

# ── large_pool_6x4 — 2× scale ─────────────────────────────────────────────────
mkdir -p "$MESHES_DIR/large_pool_6x4"
cat > "$MESHES_DIR/large_pool_6x4/blockMeshDict" <<'EOF'
FoamFile
{
    version     2.0;
    format      ascii;
    class       dictionary;
    object      blockMeshDict;
}

scale 1;

vertices
(
    (0   0   0  )
    (6   0   0  )
    (6   4   0  )
    (0   4   0  )
    (0   0   0.1)
    (6   0   0.1)
    (6   4   0.1)
    (0   4   0.1)
);

blocks
(
    hex (0 1 2 3 4 5 6 7) (120 80 1) simpleGrading (1 1 1)
);

edges ();

boundary
(
    inlet
    {
        type patch;
        faces ((0 4 7 3));
    }
    outlet
    {
        type patch;
        faces ((1 2 6 5));
    }
    walls
    {
        type wall;
        faces
        (
            (0 1 5 4)
            (3 7 6 2)
        );
    }
    frontAndBack
    {
        type empty;
        faces
        (
            (0 3 2 1)
            (4 5 6 7)
        );
    }
);
EOF

cat > "$MESHES_DIR/large_pool_6x4/description.md" <<'EOF'
# large_pool_6x4

Larger pool — 2× the linear dimensions of baseline. Tests geometric scaling.

- Pool: 6.0 m × 4.0 m × 0.1 m
- Mesh: 120 × 80 × 1 cells = 9600 cells
- Aspect ratio: 1.5:1 (length:width)

## Expected verdict

With default sample input (juvenile Chinook, Q=0.25 m³/s, depth=1.0 m):
**fish_friendly** — same low velocities, larger volume to dissipate them.
With high-discharge input (Q=2.0 m³/s):
**not_fish_friendly** — peak |U| should approach sustained_swim_max.

## What this tests

- Pipeline handles larger meshes (~5× cell count)
- Verdict logic correctly scales — bigger pool ≠ different verdict for same Q
- Render step produces readable plates at 2× domain scale
EOF

# ── narrow_pool_3x0.5 — channelized flow ──────────────────────────────────────
mkdir -p "$MESHES_DIR/narrow_pool_3x0.5"
cat > "$MESHES_DIR/narrow_pool_3x0.5/blockMeshDict" <<'EOF'
FoamFile
{
    version     2.0;
    format      ascii;
    class       dictionary;
    object      blockMeshDict;
}

scale 1;

vertices
(
    (0   0   0  )
    (3   0   0  )
    (3   0.5 0  )
    (0   0.5 0  )
    (0   0   0.1)
    (3   0   0.1)
    (3   0.5 0.1)
    (0   0.5 0.1)
);

blocks
(
    hex (0 1 2 3 4 5 6 7) (90 15 1) simpleGrading (1 1 1)
);

edges ();

boundary
(
    inlet
    {
        type patch;
        faces ((0 4 7 3));
    }
    outlet
    {
        type patch;
        faces ((1 2 6 5));
    }
    walls
    {
        type wall;
        faces
        (
            (0 1 5 4)
            (3 7 6 2)
        );
    }
    frontAndBack
    {
        type empty;
        faces
        (
            (0 3 2 1)
            (4 5 6 7)
        );
    }
);
EOF

cat > "$MESHES_DIR/narrow_pool_3x0.5/description.md" <<'EOF'
# narrow_pool_3x0.5

Narrow channel — 6:1 aspect ratio. Channelized flow with strong wall effects.

- Pool: 3.0 m × 0.5 m × 0.1 m
- Mesh: 90 × 15 × 1 cells = 1350 cells
- Aspect ratio: 6:1 (length:width) — narrow channel

## Expected verdict

With default Q=0.25 m³/s but the pool cross-section is now 0.5 m wide × 1.0 m deep:
inlet velocity = Q / (W × D) = 0.25 / (0.5 × 1.0) = **0.50 m/s**

Compared to juvenile sustained_swim_max of 0.46 m/s — this is RIGHT AT the
threshold. Expected verdict: **marginal**.

This case exercises the verdict logic at the edge of acceptability.

## What this tests

- Verdict logic correctly identifies marginal cases (not just clean pass/fail)
- Cross-section calculation flows through to verdict
- Narrow geometry doesn't break the renderer or biology agent
EOF

# ── pitz_daily_step — backward-facing step (adapted from OpenFOAM tutorial) ───
# Source: OpenFOAM 12 tutorial incompressibleFluid/pitzDailySteady
# Adaptations: combined upperWall + lowerWall into a single 'walls' patch to
# match the FishFlow patch convention. Geometry unchanged.
# This is a CFD VALIDATION geometry, not a fish ladder. Used to verify the
# pipeline produces real recirculation metrics on a benchmarked geometry.
mkdir -p "$MESHES_DIR/pitz_daily_step"
cat > "$MESHES_DIR/pitz_daily_step/blockMeshDict" <<'EOF'
FoamFile
{
    version     2.0;
    format      ascii;
    class       dictionary;
    object      blockMeshDict;
}

// Adapted from OpenFOAM 12 tutorial pitzDailySteady (originally
// $FOAM_TUTORIALS/resources/blockMesh/pitzDaily). upperWall + lowerWall
// merged into a single 'walls' patch for FishFlow patch convention.

convertToMeters 0.001;

vertices
(
    (-20.6 0 -0.5)
    (-20.6 25.4 -0.5)
    (0 -25.4 -0.5)
    (0 0 -0.5)
    (0 25.4 -0.5)
    (206 -25.4 -0.5)
    (206 0 -0.5)
    (206 25.4 -0.5)
    (290 -16.6 -0.5)
    (290 0 -0.5)
    (290 16.6 -0.5)

    (-20.6 0 0.5)
    (-20.6 25.4 0.5)
    (0 -25.4 0.5)
    (0 0 0.5)
    (0 25.4 0.5)
    (206 -25.4 0.5)
    (206 0 0.5)
    (206 25.4 0.5)
    (290 -16.6 0.5)
    (290 0 0.5)
    (290 16.6 0.5)
);

negY
(
    (2 4 1)
    (1 3 0.3)
);

posY
(
    (1 4 2)
    (2 3 4)
    (2 4 0.25)
);

posYR
(
    (2 1 1)
    (1 1 0.25)
);

blocks
(
    hex (0 3 4 1 11 14 15 12)
    (18 30 1)
    simpleGrading (0.5 $posY 1)

    hex (2 5 6 3 13 16 17 14)
    (180 27 1)
    edgeGrading (4 4 4 4 $negY 1 1 $negY 1 1 1 1)

    hex (3 6 7 4 14 17 18 15)
    (180 30 1)
    edgeGrading (4 4 4 4 $posY $posYR $posYR $posY 1 1 1 1)

    hex (5 8 9 6 16 19 20 17)
    (25 27 1)
    simpleGrading (2.5 1 1)

    hex (6 9 10 7 17 20 21 18)
    (25 30 1)
    simpleGrading (2.5 $posYR 1)
);

boundary
(
    inlet
    {
        type patch;
        faces
        (
            (0 1 12 11)
        );
    }
    outlet
    {
        type patch;
        faces
        (
            (8 9 20 19)
            (9 10 21 20)
        );
    }
    walls
    {
        type wall;
        faces
        (
            (0 3 14 11)
            (3 2 13 14)
            (2 5 16 13)
            (5 8 19 16)
            (1 4 15 12)
            (4 7 18 15)
            (7 10 21 18)
        );
    }
    frontAndBack
    {
        type empty;
        faces
        (
            (0 3 4 1)
            (2 5 6 3)
            (3 6 7 4)
            (5 8 9 6)
            (6 9 10 7)
            (11 14 15 12)
            (13 16 17 14)
            (14 17 18 15)
            (16 19 20 17)
            (17 20 21 18)
        );
    }
);
EOF

cat > "$MESHES_DIR/pitz_daily_step/description.md" <<'EOF'
# pitz_daily_step

Backward-facing step — the canonical recirculating-flow CFD validation case.
Adapted from OpenFOAM 12 tutorial `incompressibleFluid/pitzDailySteady`.

- Source geometry: Pitz & Daily 1983 backward-facing step
- Domain: 0.31 m × 0.051 m × 0.001 m (300+ mm long, 50 mm tall, mm-thick z slab)
- Step at x=0 (height ≈ 25 mm)
- Multi-block mesh (5 blocks) with edge-grading for boundary-layer resolution
- Cells: ~12,000 (much denser near the step than our rectangular pools)

## Adaptations from the original tutorial

- `upperWall` + `lowerWall` merged into a single `walls` patch to match
  FishFlow's patch convention (so our Translator-generated BCs apply correctly)
- Geometry unchanged (vertices, blocks, edge grading all identical)

## What this tests

THIS IS NOT A FISH-LADDER GEOMETRY. It's a CFD validation case used to verify
our pipeline produces real recirculation metrics (vorticity, Q-criterion,
TKE) on a benchmarked geometry. The Biology agent's verdict on this case
should be treated with skepticism — the species thresholds were calibrated
for fish ladders, not 50mm-tall channels.

What we DO want to verify:
- foamPostProcess produces non-trivial vorticity values (the recirculation
  zone behind the step has known peak vorticity ~80-120 1/s at typical Re)
- Q-criterion correctly identifies the recirculation zone
- The new metrics make it through the pipeline into the report

## Recommended input

Use `examples/test_cases/pitz_daily.json` — has the matching geometry
parameters (small dimensions, low discharge to keep velocities tame).
EOF

echo "==> Generated test meshes in $MESHES_DIR/"
ls -1 "$MESHES_DIR/"
