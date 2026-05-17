"""Verify the case dir carries the source-of-truth geometric descriptors file.

Pre-subtask-47 this script enforced consistency between
``user_parameters.pool_width_m`` and the blockMesh's y-extent. The check
caught the 2026-05-04 incident where the active mesh was the 3×2.5 m
geometry but the input JSON declared ``pool_width=1.5`` — silent physics
distortion.

Subtask 47 (2026-05-15) made the STL the single source of truth for
geometric measurements. ``user_parameters`` no longer carries
``pool_width_m``/``pool_length_m``/``slot_width_m`` (those are STL-measured
and emitted to ``geometric_descriptors.json`` by BYOM preprocess), so the
prior drift class is structurally dead: there is no second source to drift
from.

What's left to verify is presence — every case dir must carry a
``geometric_descriptors.json`` alongside the OpenFOAM dicts so downstream
extractor / verdict / biology consumers can read it. Missing file ⇒
configuration error (smoke_test's mesh step didn't run, or the mesh
override directory lacks a descriptors file).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


class MeshParamMismatchError(RuntimeError):
    """Kept for backwards-compat — callers still catch this name."""


def check_consistency(case_dir: Path, user_parameters: dict | None = None,
                      tolerance_pct: float | None = None) -> dict:
    """Presence check for ``geometric_descriptors.json``.

    The ``user_parameters`` and ``tolerance_pct`` arguments are retained for
    backwards-compat with callers that still pass them; both are ignored.
    """
    del user_parameters, tolerance_pct  # unused since subtask 47
    descriptors_path = case_dir / "geometric_descriptors.json"
    if not descriptors_path.is_file():
        raise MeshParamMismatchError(
            f"Missing {descriptors_path} — subtask 47 made the STL the "
            "source of truth for geometric measurements, and every case "
            "dir must carry a geometric_descriptors.json (BYOM emits it; "
            "templates ship one; smoke_test.sh's mesh step copies it). "
            "Re-run the mesh step or pick a mesh override directory that "
            "carries the file."
        )
    try:
        with descriptors_path.open() as f:
            descriptors = json.load(f)
    except Exception as e:
        raise MeshParamMismatchError(
            f"Failed to parse {descriptors_path}: {e}"
        ) from e
    return {
        "descriptors_path": str(descriptors_path),
        "n_slots": len(descriptors.get("slots") or []),
        "chamber_length_m": descriptors.get("chamber_length_m"),
        "chamber_width_m": descriptors.get("chamber_width_m"),
        "measurement_confidence": descriptors.get("measurement_confidence"),
    }


def main() -> int:
    import argparse
    import os

    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--case", type=Path, required=True,
                   help="OpenFOAM case directory (must contain geometric_descriptors.json)")
    p.add_argument("--input", type=Path, required=False, default=None,
                   help="(legacy; ignored — subtask 47 retired user_parameters drift checks)")
    p.add_argument("--tolerance-pct", type=float, default=None,
                   help="(legacy; ignored)")
    args = p.parse_args()
    del args.input, args.tolerance_pct  # quiet unused-var warnings

    if os.environ.get("FISHFLOW_ALLOW_MESH_MISMATCH") == "1":
        print("    mesh_param_check: SKIPPED (FISHFLOW_ALLOW_MESH_MISMATCH=1)")
        return 0

    try:
        result = check_consistency(args.case)
    except MeshParamMismatchError as e:
        print(f"    mesh_param_check: FAILED — {e}")
        return 1

    print(
        f"    mesh_param_check: OK — geometric_descriptors.json present "
        f"({result['n_slots']} slot(s), chamber "
        f"{result['chamber_length_m']:.3f} × {result['chamber_width_m']:.3f} m, "
        f"confidence {result['measurement_confidence']!r})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
