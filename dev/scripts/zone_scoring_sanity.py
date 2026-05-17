#!/usr/bin/env python3
"""Sanity check for subtask 08 — adult-life-stage zone-scoped scoring.

No paid API call, no solver run: builds synthetic per-zone metrics matching
the kind of values a chamfered-pair adult chinook scenario would produce,
runs them through the verdict engine, and prints the result. Demonstrates
that adult fish_friendly verdicts are now achievable when the geometry
provides the right zonal split (entrance high-velocity, pool body low-velocity)
— the architectural conflict that previously made adult assessment impossible.

Usage:  .venv/bin/python scripts/zone_scoring_sanity.py
"""
from __future__ import annotations

import json
from pathlib import Path

from fishflow.biology.verdict_engine import compute_verdict


THRESHOLDS = json.loads(
    (Path(__file__).resolve().parent.parent
     / "knowledge/species/chinook/adult/thresholds.json").read_text()
)


def _field(min_v, max_v, mean_v, p95_v, p99_v):
    return {
        "min": min_v, "max": max_v, "mean": mean_v,
        "p50": mean_v, "p90": p95_v * 0.9,
        "p95": p95_v, "p99": p99_v,
        "n_cells": 1000, "is_uniform": False,
    }


def _scenario(label: str, entrance_vmean: float, pool_vmean: float,
              with_zones: bool = True):
    metrics = {
        "velocity_magnitude": _field(0.0, 1.6, 0.5, 1.2, 1.5),
        "turbulent_kinetic_energy": _field(1e-6, 0.05, 0.005, 0.02, 0.03),
        "vorticity_magnitude": _field(1e-5, 8.0, 1.5, 4.0, 6.0),
    }
    if with_zones:
        metrics["zones"] = {
            "entrance": {"velocity_magnitude": _field(
                0.0, entrance_vmean * 1.4, entrance_vmean,
                entrance_vmean * 1.2, entrance_vmean * 1.3,
            )},
            "pool_body": {"velocity_magnitude": _field(
                0.0, pool_vmean * 1.5, pool_vmean,
                pool_vmean * 1.2, pool_vmean * 1.3,
            )},
        }
    v = compute_verdict(metrics, THRESHOLDS, sim_fidelity=0.7)
    print(f"\n=== {label} ===")
    print(f"  verdict:           {v.verdict}")
    print(f"  confidence:        {v.confidence}  (screening_only={v.screening_only})")
    print(f"  drivers:")
    for d in v.drivers:
        zone = f"  zone={d.zone_name}" if d.zone_name else "  zone=<whole-domain>"
        print(f"    [{d.status:8s}] {d.threshold_name:30s} "
              f"value={d.value:8.4f}  margin={d.margin_pct:+7.2f}%{zone}")
    if v.unassessed_thresholds:
        print(f"  unassessed:")
        for u in v.unassessed_thresholds:
            print(f"    - {u}")


if __name__ == "__main__":
    # Geometry that "works" for adults: high entrance velocity (above 1.2),
    # low pool velocity (below 0.6). This was architecturally impossible to
    # express before subtask 08 — whole-domain mean conflict made one of the
    # rules always fail.
    _scenario("Adult chinook on chamfered pair — entrance OK, pool OK",
              entrance_vmean=1.4, pool_vmean=0.4)

    # Geometry that fails attraction (entrance too quiet)
    _scenario("Adult chinook — entrance too low",
              entrance_vmean=0.3, pool_vmean=0.4)

    # Geometry that fails resting (pool body too fast)
    _scenario("Adult chinook — pool body too fast",
              entrance_vmean=1.4, pool_vmean=0.9)

    # No zones declared at all → adult rules unassessed (the engine refuses to
    # silently fall back to whole-domain, which would be biologically wrong).
    _scenario("Adult chinook — mesh has no zones.json",
              entrance_vmean=0.0, pool_vmean=0.0, with_zones=False)
