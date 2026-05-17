#!/usr/bin/env python3
"""replay_verdict.py — re-score a converged case via the latest verdict engine.

Reads a VTK file + zones.json + species thresholds.json (+ optional input
JSON for user_parameters) and runs the full extractor + verdict pipeline,
including subtask 19b feature detection and rule_kind=feature_predicate
dispatch. Prints a per-driver table.

The replay path is the headline subtask 19b validator: historical assess
JSONs serialize zone-aggregate stats but NOT per-cell velocity arrays, so
re-scoring under the new feature_predicate rules requires the original
VTK. Point this CLI at any `.tmp/pipeline_<ts>/VTK/case_*.vtk` to re-score
that run under the current thresholds without paying for a fresh LLM call.

Usage:
    .venv/bin/python scripts/replay_verdict.py \\
        --vtk    .tmp/pipeline_<ts>/VTK/case_500.vtk \\
        --zones  .tmp/pipeline_<ts>/zones.json \\
        --thresholds knowledge/species/chinook/adult/thresholds.json \\
        [--input examples/<scenario>.json] \\
        [--sim-fidelity 0.7]

`--input` (the user-form JSON that produced the run) supplies
`user_parameters` for jet area-criterion derivation. If you don't pass it,
jet feature detection is skipped (jets need slot_width × water_depth);
pocket detection still runs if thresholds are supplied.
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from fishflow.metrics.extractor import extract_metrics, load_zones_from_json  # noqa: E402
from fishflow.biology.verdict_engine import compute_verdict  # noqa: E402
from fishflow.agents.biology import _metrics_to_dict, _extract_raw_values  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--vtk", required=True, type=Path,
                   help="Path to a converged case_*.vtk file (foamToVTK output)")
    p.add_argument("--zones", required=True, type=Path,
                   help="Path to the run's zones.json sidecar")
    p.add_argument("--thresholds", required=True, type=Path,
                   help="Path to the species/life_stage thresholds.json")
    p.add_argument("--input", type=Path, default=None,
                   help="Optional input JSON (user_parameters → jet area filter)")
    p.add_argument("--sim-fidelity", type=float, default=0.7,
                   help="Simulation-fidelity confidence cap (default 0.7)")
    p.add_argument("--json-out", type=Path, default=None,
                   help="Optional path to write the verdict JSON for downstream tooling")
    args = p.parse_args(argv)

    # Resolve case_dir from VTK path: case_dir/VTK/case_<time>.vtk
    if not args.vtk.is_file():
        print(f"ERROR: VTK file not found: {args.vtk}", file=sys.stderr)
        return 1
    case_dir = args.vtk.parent.parent
    if not (case_dir / "VTK").is_dir():
        print(f"ERROR: VTK file's parent isn't a 'VTK' dir under a case "
              f"({args.vtk}); expected case_dir/VTK/case_<time>.vtk layout",
              file=sys.stderr)
        return 1

    zones = load_zones_from_json(args.zones)
    thresholds = json.loads(args.thresholds.read_text(encoding="utf-8"))

    user_parameters: dict = {}
    if args.input is not None and args.input.is_file():
        in_data = json.loads(args.input.read_text(encoding="utf-8"))
        user_parameters = in_data.get("user_parameters", {})

    # Run extractor with feature detection, then verdict engine
    metrics = extract_metrics(
        case_dir,
        zones=zones,
        thresholds=thresholds,
        user_parameters=user_parameters,
    )
    metrics_dict = _metrics_to_dict(metrics)
    raw_values = _extract_raw_values(metrics)
    verdict = compute_verdict(
        metrics_dict, thresholds, sim_fidelity=args.sim_fidelity,
        raw_values=raw_values,
        user_parameters=user_parameters,   # subtask 28
    )

    # Print summary
    print(f"VTK: {args.vtk}")
    print(f"zones: {[z.name for z in zones]}")
    print(f"thresholds: {args.thresholds}")
    print(f"user_parameters: {user_parameters}")
    print()

    # Subtask 27 (Z1) — strong-resting pockets (lasso detection promoted
    # from render → engine). Empty for species lacking design_max_in_pool.
    pockets = metrics.pockets or ()
    print(f"=== pockets detected (subtask 27): {len(pockets)} total "
          "(ordered entrance→exit by centroid_xy[0]) ===")
    for i, p in enumerate(pockets):
        print(
            f"  pocket {i+1}: centroid=({p.centroid_xy[0]:.3f}, {p.centroid_xy[1]:.3f}) m  "
            f"area={p.area_m2:.4f} m²  min_bbox_dim={p.min_bbox_dim_m:.3f} m  "
            f"V_mean={p.mean_velocity_mps:.4f} m/s  n_cells={p.n_cells}"
        )
    print()

    # Features detected
    features = metrics.features or ()
    print(f"=== features detected: {len(features)} total ===")
    by_type: dict[str, list] = {}
    for f in features:
        by_type.setdefault(f.feature_type, []).append(f)
    for ftype, items in by_type.items():
        valid = [f for f in items if f.validity == "valid"]
        print(f"  {ftype}: {len(valid)}/{len(items)} valid")
        for f in items:
            zone_str = ",".join(f.overlapping_zones) if f.overlapping_zones else "-"
            print(
                f"    [{f.validity:9s}] n_cells={f.n_cells:5d}  "
                f"area={f.area_m2:.3f} m²  diam≈{f.bounding_circle_diameter_m:.3f} m  "
                f"V mean={f.mean:.3f}  p95={f.p95:.3f}  zones=[{zone_str}]"
            )
            if f.invalidity_reason:
                print(f"               → {f.invalidity_reason}")
    print()

    # Verdict
    print(f"=== verdict: {verdict.verdict.upper()} "
          f"(confidence={verdict.confidence}, screening_only={verdict.screening_only}) ===")
    for d in verdict.drivers:
        marker = {"failed": "✗", "marginal": "~", "passed": "✓"}.get(d.status, "?")
        rk = f" [{d.rule_kind}]" if d.rule_kind else ""
        print(
            f"  {marker} [{d.status:8s}] {d.threshold_name:30s}  "
            f"value={d.value:8.4f} {d.units:10s} vs threshold={d.threshold_value} "
            f"margin={d.margin_pct:+7.2f}%  zone={d.zone_name or '<whole>'}"
            f"{rk}"
        )
        print(f"      metric={d.metric}")
        print(f"      location={d.location_hint}")
    if verdict.unassessed_thresholds:
        print()
        print("=== unassessed ===")
        for u in verdict.unassessed_thresholds:
            print(f"  - {u}")

    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(verdict.to_dict(), indent=2))
        print(f"\nWrote: {args.json_out}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
