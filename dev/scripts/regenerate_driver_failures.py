#!/usr/bin/env python3
"""Regenerate Slate C (driver-failure overlay) from an existing assess JSON +
case directory. No LLM call, no solver run — paid-API-free.

Usage:
    .venv/bin/python scripts/regenerate_driver_failures.py \\
        --case .tmp/pipeline_<ts>/ \\
        --assess logs/assess/<ts>_assess.json \\
        [--output <case>/_plates/driver_failures.png]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from fishflow.render import render_driver_failures  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--case", required=True, type=Path,
                   help="Case directory (must contain VTK/case_*.vtk)")
    p.add_argument("--assess", required=True, type=Path,
                   help="Existing assess JSON log (logs/assess/*.json)")
    p.add_argument("--output", type=Path, default=None,
                   help="Output PNG path (default: <case>/_plates/driver_failures.png)")
    args = p.parse_args()

    summary = json.loads(args.assess.read_text(encoding="utf-8"))
    drivers = summary.get("verdict", {}).get("drivers", [])
    vtk_files = sorted((args.case / "VTK").glob("case_*.vtk"))
    if not vtk_files:
        print(f"ERROR: no VTK files in {args.case}/VTK/", file=sys.stderr)
        return 1
    output = args.output or (args.case / "_plates" / "driver_failures.png")

    result = render_driver_failures(
        vtk_files[-1], drivers, output,
        geometry_name=args.case.name,
    )
    if result is None:
        print("No localizable failed drivers — plate skipped (nothing to render).")
    else:
        print(f"Wrote: {result}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
