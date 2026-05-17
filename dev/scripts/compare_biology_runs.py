#!/usr/bin/env python3
"""Summarize a multi-model Biology comparison run.

Reads logs/comparisons/<timestamp>_<scenario>/{haiku,sonnet,opus}/assess.json
and emits a markdown table comparing verdict, confidence, drivers,
recommendations, and cost across models.

Usage: compare_biology_runs.py <comparison_dir>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def load_run(model_dir: Path) -> dict | None:
    f = model_dir / "assess.json"
    if not f.exists():
        return None
    return json.loads(f.read_text())


def fmt_usd(v) -> str:
    return f"${v:.4f}" if isinstance(v, (int, float)) else "—"


def render(comparison_dir: Path) -> str:
    runs: list[tuple[str, dict]] = []
    for sub in sorted(comparison_dir.iterdir()):
        if not sub.is_dir():
            continue
        data = load_run(sub)
        if data is None:
            continue
        runs.append((sub.name, data))

    if not runs:
        return f"# Comparison\n\nNo assess.json files found in {comparison_dir}.\n"

    out: list[str] = []
    scenario = comparison_dir.name
    out.append(f"# Biology model comparison — {scenario}\n")

    # Header summary table
    out.append("## Summary\n")
    out.append("| Model | Verdict | Confidence | Cost | Tokens | Duration |")
    out.append("|---|---|---:|---:|---:|---:|")
    for label, d in runs:
        v = d.get("verdict", {})
        llm = d.get("llm", {})
        out.append(
            f"| {label} | {v.get('verdict', '—')} | "
            f"{v.get('confidence', '—')} | {fmt_usd(llm.get('cost_usd'))} | "
            f"{llm.get('total_tokens', '—')} | "
            f"{llm.get('duration_seconds', 0):.1f}s |"
        )
    out.append("")

    # Per-model details
    for label, d in runs:
        v = d.get("verdict", {})
        out.append(f"## {label}\n")
        out.append(f"**Summary:** {v.get('summary', '—')}\n")

        drivers = v.get("drivers", [])
        if drivers:
            out.append("### Drivers\n")
            out.append("| Check | Value | Threshold | Status | Margin |")
            out.append("|---|---:|---:|---|---:|")
            for dr in drivers:
                out.append(
                    f"| {dr.get('check', '—')} | "
                    f"{dr.get('value', '—')} {dr.get('units', '')} | "
                    f"{dr.get('threshold_value', '—')} ({dr.get('threshold_name', '')}) | "
                    f"{dr.get('status', '—')} | "
                    f"{dr.get('margin_pct', '—')}% |"
                )
            out.append("")

        recs = v.get("recommendations", [])
        if recs:
            out.append("### Recommendations\n")
            for i, r in enumerate(recs, 1):
                out.append(f"{i}. {r}\n")

        lims = v.get("limitations", [])
        if lims:
            out.append("### Limitations\n")
            for lim in lims:
                out.append(f"- {lim}")
            out.append("")

    # Cross-model diff cues
    out.append("## Cross-model observations\n")
    verdicts = {label: d.get("verdict", {}).get("verdict") for label, d in runs}
    if len(set(verdicts.values())) > 1:
        out.append(f"- **Verdict disagreement:** {verdicts}")
    else:
        out.append(f"- All models agree on verdict: `{next(iter(verdicts.values()))}`")
    confs = {label: d.get("verdict", {}).get("confidence") for label, d in runs}
    out.append(f"- Confidences: {confs}")
    costs = {label: d.get("llm", {}).get("cost_usd") for label, d in runs}
    total = sum(c for c in costs.values() if isinstance(c, (int, float)))
    out.append(f"- Per-model cost: {costs}")
    out.append(f"- **Total comparison cost:** ${total:.4f}\n")

    out.append(
        "## Manual review checklist\n\n"
        "Read each model's recommendations and check:\n"
        "- [ ] Lead-sentence number matches the `Math:` derivation in same recommendation\n"
        "- [ ] Hydraulic direction correct (widening A at fixed V requires MORE Q, not less)\n"
        "- [ ] Driver values trace back to metrics JSON (no fabricated numbers)\n"
        "- [ ] margin_pct sign convention: passed=positive, failed=negative\n"
        "- [ ] Confidence calibrated to actual uncertainty (not artificially high or low)\n"
    )

    return "\n".join(out) + "\n"


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    comparison_dir = Path(sys.argv[1]).resolve()
    if not comparison_dir.is_dir():
        print(f"ERROR: not a directory: {comparison_dir}", file=sys.stderr)
        return 1
    sys.stdout.write(render(comparison_dir))
    return 0


if __name__ == "__main__":
    sys.exit(main())
