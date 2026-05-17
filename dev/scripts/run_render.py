#!/usr/bin/env python3
"""run_render.py — Generate PNG plates from a converged OpenFOAM case.

Two-stage:
1. Run `foamToVTK` in the OpenFOAM Docker container to convert case fields → VTK
2. Render PNG plates from the VTK using the fishflow.render module

Usage:
    .venv/bin/python scripts/run_render.py --case <case_dir> [--title "..."]

Outputs to <case_dir>/_plates/. Also writes a structured JSON log to
logs/render/<timestamp>_render.json.

No LLM calls — local compute only.
"""

from __future__ import annotations

import argparse
import datetime
import glob
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from fishflow.render import render_all_plates  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--case", required=True, type=Path,
                   help="Path to converged OpenFOAM case directory")
    p.add_argument("--title", default="",
                   help="Optional title prefix for plates")
    p.add_argument("--vtk-image", default="fishflow/openfoam:12",
                   help="Docker image used to run foamToVTK")
    p.add_argument("--input", type=Path, default=None,
                   help="Optional input JSON (with species/life_stage). Enables "
                        "the fish_compatibility plate and a captioned zone_overlay.")
    p.add_argument("--knowledge", type=Path,
                   default=Path(__file__).parent.parent / "knowledge",
                   help="Path to the knowledge/ directory (used to resolve thresholds.json).")
    args = p.parse_args()

    case_dir = args.case.resolve()
    if not case_dir.is_dir():
        print(f"ERROR: case directory not found: {case_dir}", file=sys.stderr)
        return 1

    print(f"==> Rendering plates for: {case_dir}")

    # Step 1: foamToVTK to convert OpenFOAM fields → VTK.
    # FISHFLOW_NATIVE_OPENFOAM=1 invokes foamToVTK directly (Fargate / inside-the-
    # OpenFOAM-container path, where nested Docker isn't available).
    # Default wraps in docker, mirroring smoke_test.sh's openfoam_exec helper.
    if os.environ.get("FISHFLOW_NATIVE_OPENFOAM") == "1":
        print("    Running foamToVTK natively (latest time only)...")
        rc = subprocess.call(["foamToVTK", "-latestTime"], cwd=str(case_dir))
    else:
        print("    Running foamToVTK in container (latest time only)...")
        rc = subprocess.call([
            "docker", "run", "--rm",
            "-v", f"{case_dir}:/case",
            "-w", "/case",
            args.vtk_image,
            "foamToVTK", "-latestTime",
        ])
    if rc != 0:
        print(f"ERROR: foamToVTK failed with exit {rc}", file=sys.stderr)
        return rc

    # Step 2: locate the VTK file. foamToVTK names it after the case_dir's
    # basename (e.g., VTK/<basename>_<time>.vtk). Patch-subdir files like
    # VTK/inlet/inlet_<time>.vtk live one dir deeper and don't cross-match.
    vtk_files = sorted(glob.glob(str(case_dir / "VTK" / f"{case_dir.name}_*.vtk")))
    if not vtk_files:
        print(f"ERROR: no VTK files found in {case_dir}/VTK/ after foamToVTK",
              file=sys.stderr)
        return 1
    vtk_path = Path(vtk_files[-1])   # use the latest time
    print(f"    VTK source: {vtk_path.name}")

    # Step 3: render plates
    plates_dir = case_dir / "_plates"
    print(f"    Rendering plates → {plates_dir.relative_to(case_dir.parent)}/")

    # Subtask 10 — resolve optional zones.json + thresholds.json + species_label
    zones_json_path = case_dir / "zones.json" if (case_dir / "zones.json").is_file() else None
    thresholds_json_path: Path | None = None
    species_label = ""
    user_parameters: dict = {}
    thresholds_dict: dict | None = None
    if args.input is not None and args.input.is_file():
        try:
            input_data = json.loads(args.input.read_text(encoding="utf-8"))
            species_name = input_data.get("species", "chinook")
            life_stage = input_data.get("life_stage", "juvenile")
            species_label = f"{life_stage} {species_name}".strip()
            user_parameters = input_data.get("user_parameters", {}) or {}
            candidate = args.knowledge / "species" / species_name / life_stage / "thresholds.json"
            if candidate.is_file():
                thresholds_json_path = candidate
                thresholds_dict = json.loads(candidate.read_text(encoding="utf-8"))
            else:
                print(f"    WARNING: thresholds.json not found at {candidate}; "
                      "fish_compatibility plate will be skipped.", file=sys.stderr)
        except Exception as e:
            print(f"    WARNING: could not parse {args.input}: {e}; "
                  "skipping species-aware plates.", file=sys.stderr)

    # Subtask 21 — detect features once for Slate A's overlay. Backwards-
    # compatible: when thresholds/user_parameters aren't available the call
    # produces an empty list and Slate A renders the legacy zone-only view.
    features: list = []
    if thresholds_dict and user_parameters:
        try:
            from fishflow.metrics.extractor import extract_metrics, load_zones_from_json
            import dataclasses as _dc
            zones_for_features = (
                load_zones_from_json(zones_json_path) if zones_json_path else []
            )
            metrics = extract_metrics(
                case_dir, zones=zones_for_features,
                thresholds=thresholds_dict, user_parameters=user_parameters,
            )
            features = [_dc.asdict(f) for f in (metrics.features or ())]
            if features:
                print(f"    Detected {len(features)} feature(s) for Slate A overlay")
        except Exception as e:
            print(f"    WARNING: feature detection for Slate A failed: {e}; "
                  "Slate A will fall back to zone-only.", file=sys.stderr)

    plates = render_all_plates(
        vtk_path, plates_dir, title_prefix=args.title,
        zones_json_path=zones_json_path,
        thresholds_json_path=thresholds_json_path,
        species_label=species_label,
        features=features or None,
    )

    # Summary
    summary = _build_summary(case_dir, vtk_path, plates, args.title)
    _print_summary(summary)

    log_dir = Path(__file__).parent.parent / "logs" / "render"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_prefix = os.environ.get("FISHFLOW_RUN_TIMESTAMP") or summary["timestamp"]
    log_path = log_dir / f"{log_prefix}_render.json"
    log_path.write_text(json.dumps(summary, indent=2))
    print(f"\n==> Run log: {log_path}")
    return 0


def _build_summary(case_dir: Path, vtk_path: Path, plates, title_prefix: str) -> dict:
    return {
        "timestamp": datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H%M%SZ"),
        "step": "render",
        "run_type": "render_cli",
        "input": {
            "case_dir": str(case_dir),
            "vtk_source": str(vtk_path),
            "title_prefix": title_prefix,
        },
        "plates": {
            "velocity_contour": str(plates.velocity_contour),
            "velocity_with_streamlines": str(plates.velocity_with_streamlines),
            "tke_contour": str(plates.tke_contour),
        },
        "plate_sizes_bytes": {
            p.name: p.stat().st_size for p in plates.all_paths() if p.exists()
        },
    }


def _print_summary(summary: dict) -> None:
    print()
    print("==> Render summary")
    print(f"    VTK:    {summary['input']['vtk_source']}")
    print(f"    Plates: {len(summary['plate_sizes_bytes'])}")
    for name, size in summary["plate_sizes_bytes"].items():
        print(f"      {name:35s} {size // 1024} KB")


if __name__ == "__main__":
    sys.exit(main())
