#!/usr/bin/env python3
"""run_report.py — Generate a PDF report from prior pipeline-step outputs.

Reads:
- The Translator structured JSON   (logs/translate/<ts>_translate.json)
- The Biology structured JSON      (logs/assess/<ts>_assess.json)
- The rendered plates              (<case_dir>/_plates/*.png)

Writes:
- PDF report at <case_dir>/_report/report.pdf
- Intermediate HTML at <case_dir>/_report/report.html (debugging)
- Structured JSON log at logs/report/<timestamp>_report.json

Usage:
    .venv/bin/python scripts/run_report.py --case <case_dir>

By default the script auto-discovers the most recent translator + biology
JSON logs. Pass --translator-json / --biology-json to override.
"""

from __future__ import annotations

import argparse
import datetime
import glob
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from fishflow.report import ReportBuilder, ReportInput  # noqa: E402


REPO_ROOT = Path(__file__).parent.parent


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--case", required=True, type=Path,
                   help="OpenFOAM case directory (contains _plates/)")
    p.add_argument("--translator-json", type=Path, default=None,
                   help="Translator JSON log (default: most recent)")
    p.add_argument("--biology-json", type=Path, default=None,
                   help="Biology JSON log (default: most recent)")
    p.add_argument("--output", type=Path, default=None,
                   help="PDF output path (default: reports/<timestamp>.pdf at repo root)")
    args = p.parse_args()

    case_dir = args.case.resolve()
    if not case_dir.is_dir():
        print(f"ERROR: case directory not found: {case_dir}", file=sys.stderr)
        return 1

    translator_json = args.translator_json or _find_latest_log("translate", "_translate.json")
    biology_json = args.biology_json or _find_latest_log("assess", "_assess.json")
    if translator_json is None:
        print("ERROR: no translator JSON log found in logs/translate/", file=sys.stderr)
        return 1
    if biology_json is None:
        print("ERROR: no biology JSON log found in logs/assess/", file=sys.stderr)
        return 1

    plates_dir = case_dir / "_plates"
    if args.output:
        output_pdf = args.output
    else:
        # Each pipeline run gets its own folder under reports/. Folder name
        # is `<verdict>-<unix_ts>-report`. Verdict prefix lets you filter at
        # a glance: `ls reports/sad-*` shows all failing-design runs.
        # Bundles per-run artifacts (currently report.pdf + report.html;
        # future: cost.pdf, methodology.pdf — see docs/future/multi_doc_reports.md).
        unix_ts = _resolve_unix_timestamp()
        biology_data = json.loads(biology_json.read_text())
        verdict_prefix = _verdict_to_prefix(biology_data)
        output_dir = REPO_ROOT / "reports" / f"{verdict_prefix}-{unix_ts}-report"
        output_pdf = output_dir / "report.pdf"

    print(f"==> Building report")
    print(f"    Case dir:        {case_dir}")
    print(f"    Translator JSON: {translator_json}")
    print(f"    Biology JSON:    {biology_json}")
    print(f"    Plates:          {plates_dir}")
    print(f"    Output:          {output_pdf}")

    # Mesh preview goes alongside the PDF in the same per-run report folder so
    # the topology is reviewable without re-running blockMesh / opening ParaView.
    blockmesh_path = case_dir / "system" / "blockMeshDict"
    if blockmesh_path.exists():
        sys.path.insert(0, str(Path(__file__).parent))
        from preview_mesh import render_mesh_preview  # local script, not a package
        mesh_preview_path = output_pdf.parent / "mesh_preview.png"
        try:
            render_mesh_preview(blockmesh_path, mesh_preview_path)
            print(f"    Mesh preview:    {mesh_preview_path}")
        except Exception as e:
            print(f"    Mesh preview:    SKIPPED ({e})")

    # Pipeline run_timestamp = filename prefix (e.g., 2026-05-16T093115Z)
    # — distinct from the JSON's internal "timestamp" field (which records
    # step completion time, not pipeline start). Used by the report
    # builder to locate matching per-step wall-clock timing files.
    run_timestamp = translator_json.stem.split("_translate")[0]

    input_data = ReportInput(
        translator_json=json.loads(translator_json.read_text()),
        biology_json=json.loads(biology_json.read_text()),
        plates_dir=plates_dir,
        case_dir=case_dir,
        run_timestamp=run_timestamp,
    )

    builder = ReportBuilder()
    output = builder.build(input_data, output_pdf)

    summary = _build_summary(case_dir, translator_json, biology_json, output)
    _print_summary(summary, output)

    log_dir = REPO_ROOT / "logs" / "report"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_prefix = os.environ.get("FISHFLOW_RUN_TIMESTAMP") or summary["timestamp"]
    log_path = log_dir / f"{log_prefix}_report.json"
    log_path.write_text(json.dumps(summary, indent=2))
    print(f"\n==> Run log: {log_path}")
    return 0


def _verdict_to_prefix(biology_data: dict) -> str:
    """Map verdict enum → short prefix for the report folder name.

    fish_friendly      → 'happy'
    marginal           → 'marginal'
    not_fish_friendly  → 'sad'
    anything else      → 'unknown'
    """
    verdict = biology_data.get("verdict", {}).get("verdict", "")
    return {
        "fish_friendly": "happy",
        "marginal": "marginal",
        "not_fish_friendly": "sad",
    }.get(verdict, "unknown")


def _resolve_unix_timestamp() -> int:
    """Get a unix timestamp shared with the rest of the pipeline run when possible.

    If the wrapper set FISHFLOW_RUN_TIMESTAMP (ISO 8601), parse and convert to
    unix seconds so the report folder corresponds to the same run as the logs.
    Otherwise generate a fresh unix timestamp from current time.
    """
    iso = os.environ.get("FISHFLOW_RUN_TIMESTAMP")
    if iso:
        try:
            dt = datetime.datetime.strptime(iso, "%Y-%m-%dT%H%M%SZ").replace(
                tzinfo=datetime.timezone.utc
            )
            return int(dt.timestamp())
        except ValueError:
            pass
    return int(datetime.datetime.now(datetime.timezone.utc).timestamp())


def _find_latest_log(step_dir: str, suffix: str) -> Path | None:
    pattern = str(REPO_ROOT / "logs" / step_dir / f"*{suffix}")
    matches = sorted(glob.glob(pattern))
    return Path(matches[-1]) if matches else None


def _build_summary(case_dir, translator_json, biology_json, output) -> dict:
    return {
        "timestamp": datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H%M%SZ"),
        "step": "report",
        "run_type": "report_cli",
        "input": {
            "case_dir": str(case_dir),
            "translator_json": str(translator_json),
            "biology_json": str(biology_json),
        },
        "output": {
            "pdf": str(output.pdf_path),
            "html": str(output.html_path),
            "n_plates_embedded": output.n_plates_embedded,
            "pdf_size_bytes": output.pdf_path.stat().st_size if output.pdf_path.exists() else 0,
            "cost_summary_usd": output.cost_summary_usd,
        },
    }


def _print_summary(summary, output) -> None:
    out = summary["output"]
    cost = f"${out['cost_summary_usd']:.4f}" if out["cost_summary_usd"] is not None else "n/a"
    print()
    print("==> Report summary")
    print(f"    PDF:               {out['pdf']}")
    print(f"    Size:              {out['pdf_size_bytes'] // 1024} KB")
    print(f"    Plates embedded:   {out['n_plates_embedded']}")
    print(f"    Pipeline cost:     {cost} (LLM only)")


if __name__ == "__main__":
    sys.exit(main())
