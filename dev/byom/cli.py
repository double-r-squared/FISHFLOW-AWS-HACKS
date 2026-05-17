"""BYOM CLI — local wrapper around :func:`byom.preprocess.preprocess_stl`.

Usage:

    python -m byom.cli \
        --stl path/to/sketch.stl \
        --water-depth 1.0 \
        --slope-pct 5.0 --discharge 0.75 \
        --biological-pool-count 2 \
        --output meshes/byom_case/

After it runs, the output directory is a valid mesh case consumable by
``scripts/smoke_test.sh --pipeline --mesh meshes/<name>``. The CLI is
filesystem-aware (writes the preprocess dict to disk); the underlying
:func:`preprocess_stl` is pure (no FS side effects) so the same code
path drives the Lambda handler.

Subtask 47: geometric parameters (slot width, pool length, pool width)
are NOT CLI flags — they're measured from the STL itself and recorded
in ``geometric_descriptors.json`` alongside the mesh. ``--pool-count``
is renamed to ``--biological-pool-count`` to make explicit that this is
the user's biological grouping (one "pool" = one fish-resting compartment
between two baffles), not a geometric count.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from byom.preprocess import (
    NZ_3D_DEFAULT,
    Z_THICKNESS_3D_DEFAULT,
    preprocess_stl,
)


def _build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="byom.cli",
        description="STL → OpenFOAM case directory preprocessor (BYOM v1).",
    )
    p.add_argument(
        "--stl", required=True, type=Path,
        help="Path to the user-supplied STL file (binary or ASCII, in meters).",
    )
    p.add_argument(
        "--output", required=True, type=Path,
        help="Output directory. Will be created if it doesn't exist; will "
        "overwrite existing case files at the same paths.",
    )
    p.add_argument("--water-depth", type=float, required=True,
                   help="Water depth in meters.")
    p.add_argument("--slope-pct", type=float, required=True,
                   help="Slope percentage (e.g. 5.0 for 5%%).")
    p.add_argument("--discharge", type=float, required=True,
                   help="Discharge in m³/s.")
    p.add_argument(
        "--biological-pool-count", type=int, required=True,
        help="Biological pool count — number of fish-resting compartments "
        "between baffles. Renamed from --pool-count in subtask 47 to make "
        "explicit this is a biological grouping, not a geometric count. "
        "Geometric slot/pool measurements come from the STL itself.",
    )
    p.add_argument(
        "--output-name", type=str, default=None,
        help="Optional name embedded in description.md. Defaults to the "
        "basename of --output.",
    )
    p.add_argument(
        "--no-snap", action="store_true",
        help="Skip snappyHexMesh integration. The case runs blockMesh-only "
        "on the padded fluid box. v1 escape hatch — useful when the snap "
        "chain fails on a pathological STL.",
    )
    p.add_argument(
        "--topology", choices=("auto", "chamber", "obstacles"),
        default="auto",
        help="STL topology: `auto` (default — classify via volume / bbox "
        "ratio), `chamber` (STL interior is the fluid region — the "
        "natural CAD-export workflow; v2 path), or `obstacles` (STL is "
        "scattered baffles inside a fluid box; v1 path).",
    )
    p.add_argument(
        "--z-thickness-3d", type=float, default=None,
        help=(
            "Chamber mode only — z extent of the temporary 3D mesh "
            "snappy operates on. Larger gives snap more freedom but "
            f"increases cell count. Default (None) auto-derives from "
            f"--cells-per-m as {NZ_3D_DEFAULT} / cells_per_m so the "
            "temporary 3D mesh has 1:1:1 cell aspect ratio."
        ),
    )
    p.add_argument(
        "--nz-3d", type=int, default=NZ_3D_DEFAULT,
        help=(
            "Chamber mode only — number of z-layers in the temporary "
            f"3D mesh. Default {NZ_3D_DEFAULT}."
        ),
    )
    p.add_argument(
        "--cells-per-m", type=float, default=None,
        help=(
            "Background mesh resolution (cells per meter in xy). "
            "Applies to both chamber and obstacles modes. Default "
            "(None) keeps the v4 acceptance baseline (40). "
            "Recommended values: 40 = screening (~20k cells, ~30s "
            "solve); 80 = refined (~80k cells, ~2 min solve, smoother "
            "walls); 100 = publication (~125k cells, ~3-5 min solve)."
        ),
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = _build_arg_parser().parse_args(argv)
    stl_path = Path(args.stl)
    if not stl_path.is_file():
        print(f"ERROR: STL not found: {stl_path}", file=sys.stderr)
        return 1
    output_dir = Path(args.output)
    output_name = args.output_name or output_dir.name or "byom_case"

    user_parameters = {
        "water_depth_m": args.water_depth,
        "slope_pct": args.slope_pct,
        "discharge_cms": args.discharge,
        "biological_pool_count": args.biological_pool_count,
    }

    result = preprocess_stl(
        stl_path.read_bytes(),
        user_parameters=user_parameters,
        output_name=output_name,
        snap=not args.no_snap,
        topology=args.topology,
        z_thickness_3d=args.z_thickness_3d,
        nz_3d=args.nz_3d,
        cells_per_m=args.cells_per_m,
    )

    output_dir.mkdir(parents=True, exist_ok=True)
    for rel_path, contents in sorted(result.items()):
        target = output_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(contents)
        print(f"  wrote {target} ({len(contents)} bytes)")

    print(f"\nBYOM case ready at: {output_dir}")
    print(f"Next step: scripts/smoke_test.sh --pipeline --mesh {output_dir} -y --step solve")
    return 0


if __name__ == "__main__":
    sys.exit(main())
