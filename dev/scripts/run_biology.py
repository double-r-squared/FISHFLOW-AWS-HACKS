#!/usr/bin/env python3
"""run_biology.py — CLI for invoking the Biology agent on a converged case.

Reads metrics from the converged time directory of an OpenFOAM case, hands
them to the Biology agent with the species/life_stage thresholds, and emits
a structured verdict.

Usage:
    .venv/bin/python scripts/run_biology.py \\
        --case /path/to/converged/case \\
        --input examples/sample_input.json \\
        [--species chinook] [--life-stage juvenile|adult]

Same provider auto-detection as run_translator.py — picks up OPENROUTER_API_KEY
or ANTHROPIC_API_KEY from env / .env.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import find_dotenv, load_dotenv  # noqa: E402

load_dotenv(find_dotenv(), override=False)

from fishflow.agents.biology import BiologyAgent  # noqa: E402
from fishflow.knowledge.loader import KnowledgeLoader  # noqa: E402
from fishflow.llm import get_provider  # noqa: E402


def _auto_detect_provider() -> str:
    if explicit := os.environ.get("FISHFLOW_DEFAULT_PROVIDER"):
        return explicit
    if os.environ.get("OPENROUTER_API_KEY"):
        return "openrouter"
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "claude"
    raise RuntimeError(
        "No LLM credentials found. Set OPENROUTER_API_KEY or ANTHROPIC_API_KEY."
    )


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--case", required=True, type=Path,
                   help="Path to converged OpenFOAM case directory")
    p.add_argument("--input", required=True, type=Path,
                   help="JSON file with user_parameters, design_question, "
                        "species, life_stage (same format as run_translator)")
    p.add_argument("--knowledge", type=Path,
                   default=Path(__file__).parent.parent / "knowledge",
                   help="Path to the knowledge/ directory")
    p.add_argument("--provider", default=None,
                   help="LLM provider (default: auto-detect)")
    p.add_argument("--model", default=os.environ.get("FISHFLOW_DEFAULT_MODEL"),
                   help="Override model identifier")
    p.add_argument("--species", default=None,
                   help="Override species (default: from input JSON)")
    p.add_argument("--life-stage", default=None,
                   help="Override life stage (default: from input JSON)")
    args = p.parse_args()

    with args.input.open() as f:
        input_data = json.load(f)

    species_name = args.species or input_data.get("species", "chinook")
    life_stage = getattr(args, "life_stage", None) or input_data.get("life_stage", "juvenile")
    user_parameters = input_data["user_parameters"]
    design_question = input_data["design_question"]

    provider_name = args.provider or _auto_detect_provider()
    provider_kwargs = {"model": args.model} if args.model else {}
    llm = get_provider(provider_name, **provider_kwargs)
    loader = KnowledgeLoader(args.knowledge)
    agent = BiologyAgent(
        llm=llm,
        loader=loader,
        species_name=species_name,
        life_stage=life_stage,
    )

    print(f"==> Calling {provider_name}/{llm.model_name} for biology assessment "
          f"({species_name}/{life_stage}) on {args.case}")
    verdict = agent.assess(args.case, user_parameters, design_question)

    # Subtask 13 — deterministic recommendation arithmetic. If the LLM emitted
    # structured intents (list of dicts), run them through Python to compute
    # parameter targets + envelope checks. Falls back to LLM-emitted text when
    # parsing fails.
    template_name = input_data.get("template")
    template_obj = None
    if template_name:
        try:
            template_obj = loader.load_template(template_name)
        except Exception as e:
            print(f"WARNING: could not load template {template_name!r} for "
                  f"recommendation arithmetic: {e}", file=sys.stderr)
    _apply_recommendation_arithmetic(
        verdict, user_parameters, template_obj,
        species_thresholds=agent.species.thresholds,
    )

    summary = _build_summary(provider_name, verdict, species_name, life_stage,
                             user_parameters, design_question, args.case)
    _print_summary(summary, verdict)

    log_dir = _resolve_log_dir()
    log_dir.mkdir(parents=True, exist_ok=True)
    log_prefix = os.environ.get("FISHFLOW_RUN_TIMESTAMP") or summary["timestamp"]
    log_path = log_dir / f"{log_prefix}_assess.json"
    log_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\n==> Run log: {log_path}")

    # Subtask 11 — Slate C — render the driver-failure overlay co-located with
    # assess output. Render runs before assess in the pipeline (so render_all_plates
    # can't see the verdict), but the biology runner has both the case dir and the
    # finalized driver list; one extra render call here keeps verdict-conditional
    # rendering close to the data it needs.
    try:
        # Subtask 21: pass detected features through so feature_predicate
        # driver failures can be highlighted spatially in Slate C.
        features = summary.get("metrics", {}).get("features") or None
        _render_driver_failures_plate(
            args.case, summary["verdict"]["drivers"], features=features,
        )
    except Exception as e:
        print(f"WARNING: driver_failures plate not rendered: {e}", file=sys.stderr)

    return 0


def _apply_recommendation_arithmetic(verdict, user_parameters, template_obj,
                                     species_thresholds: dict | None = None) -> None:
    """Resolve any structured `parameter_change` intents in `verdict.recommendations`.

    Mutates `verdict.recommendations` in place: dicts are replaced with the
    Python-composed text; legacy list[str] passes through. Warnings are appended
    to `verdict.limitations` with a greppable prefix.

    Subtask 14: also threads species thresholds through so the shadow verdict
    on projected metrics fires for each parameter_change intent.
    """
    from fishflow.biology.recommendation_arithmetic import compose_recommendations

    recs = list(verdict.recommendations or [])
    if not recs:
        return
    has_structured = any(isinstance(r, dict) for r in recs)
    if not has_structured:
        return  # legacy free-form path — keep unchanged

    if template_obj is None or not getattr(template_obj, "geometry_metadata", None):
        # Greppable string per the subtask's graceful-degradation rule.
        msg = ("recommendation arithmetic falling back to LLM text "
               "(no template / no geometry_metadata available)")
        print(f"WARNING: {msg}", file=sys.stderr)
        verdict.limitations.append(msg)
        # Drop dict entries — they're not user-facing prose. Keep strings.
        verdict.recommendations = [r for r in recs if isinstance(r, str)]
        return

    try:
        # Build a metrics-shaped dict from the verdict's `metrics` CaseMetrics.
        from fishflow.agents.biology import _metrics_to_dict
        metrics_dict = _metrics_to_dict(verdict.metrics)
        # String entries pass through as-is; dicts go through the arithmetic.
        passthrough = [r for r in recs if isinstance(r, str)]
        intents = [r for r in recs if isinstance(r, dict)]

        # Subtask 14: re-derive the actual driver list from the engine so the
        # shadow verdict diffs against the same dataclass shape it produces
        # for the projection. Cheap — pure deterministic compute.
        actual_drivers = None
        if species_thresholds:
            from fishflow.biology.verdict_engine import compute_verdict
            actual = compute_verdict(
                metrics_dict, species_thresholds,
                sim_fidelity=verdict.sim_fidelity,
            )
            actual_drivers = list(actual.drivers)

        composed, results, advisories = compose_recommendations(
            intents, user_parameters, metrics_dict,
            template_obj.geometry_metadata,
            thresholds=species_thresholds or {},
            actual_verdict_drivers=actual_drivers,
            sim_fidelity=verdict.sim_fidelity,
        )
        verdict.recommendations = composed + passthrough
        for warn in advisories:
            verdict.limitations.append(f"recommendation arithmetic warning: {warn}")
    except Exception as e:
        msg = (f"recommendation arithmetic falling back to LLM text "
               f"(unhandled error: {e})")
        print(f"WARNING: {msg}", file=sys.stderr)
        verdict.limitations.append(msg)
        # Drop dict entries (un-rendered) and keep any plain strings.
        verdict.recommendations = [r for r in recs if isinstance(r, str)]


def _render_driver_failures_plate(case_dir: Path, drivers: list,
                                  features: list | None = None) -> None:
    from fishflow.render import render_driver_failures
    case_dir = Path(case_dir).resolve()
    vtk_dir = case_dir / "VTK"
    if not vtk_dir.is_dir():
        print("    (driver_failures: no VTK/ — render step hasn't run; skipping)")
        return
    vtk_files = sorted(vtk_dir.glob(f"{case_dir.name}_*.vtk"))
    if not vtk_files:
        print("    (driver_failures: no VTK case files in VTK/; skipping)")
        return
    plates_dir = case_dir / "_plates"
    output = plates_dir / "driver_failures.png"
    result = render_driver_failures(
        vtk_files[-1], drivers, output,
        geometry_name=case_dir.name,
        features=features,
    )
    if result is None:
        print("    (driver_failures: no localizable failed drivers; plate skipped)")
    else:
        print(f"    Driver-failure plate: {result}")


def _metrics_summary(metrics) -> dict:
    """Serialize all populated CaseMetrics fields for the audit log.

    Whatever extract_metrics returned non-None gets surfaced. This must NOT
    be a stale subset — the audit trail in assess.json depends on completeness
    so a reader can verify any value the Biology agent cited.
    """
    out = {"time_step": metrics.time_step}
    optional_keys = (
        "velocity_magnitude", "turbulent_kinetic_energy",
        "omega", "nut", "pressure",
        "vorticity_magnitude", "q_criterion",
    )
    for key in optional_keys:
        value = getattr(metrics, key, None)
        if value is not None:
            d = dataclasses.asdict(value)
            d.pop("values", None)  # heavy per-cell array; kept out of audit JSON
            out[key] = d
    # Per-zone metrics (Phase A2). Empty dict when no zones.json was found.
    if getattr(metrics, "zones", None):
        zones_out: dict = {}
        for zone_name, field_dict in metrics.zones.items():
            zones_out[zone_name] = {}
            for field_name, fs in field_dict.items():
                d = dataclasses.asdict(fs)
                d.pop("values", None)
                zones_out[zone_name][field_name] = d
        out["zones"] = zones_out
    # Subtask 19b — surface detected features (low_velocity_pocket /
    # high_velocity_jet). Strip the heavy per-cell `values` tuple from the
    # audit JSON; per-feature stats + extent + zone overlap + validity remain.
    features = getattr(metrics, "features", None)
    if features:
        feat_out = []
        for f in features:
            d = dataclasses.asdict(f)
            d.pop("values", None)
            d.pop("cell_indices", None)   # also heavy
            feat_out.append(d)
        out["features"] = feat_out
    # Subtask 27 (Z1) pockets — strip heavy cell_indices.
    # Subtask 36: emit the key even when the list is empty (mirrors the
    # `_metrics_to_dict` change). An empty pockets list means the lasso
    # ran and found nothing; downstream tooling reading the assess JSON
    # should see that signal rather than infer "extractor didn't run" from
    # the key's absence.
    pockets = getattr(metrics, "pockets", None)
    if pockets is not None:
        pocket_out = []
        for p in pockets:
            d = dataclasses.asdict(p)
            d.pop("cell_indices", None)
            pocket_out.append(d)
        out["pockets"] = pocket_out
    # Subtask 29 (Z3) — per-patch metrics for outlet_attraction etc.
    # Strip the heavy per-cell `values` tuple inside each FieldStats; the
    # patch stats themselves stay so the audit trail can verify any number
    # the verdict cited.
    patches = getattr(metrics, "patches", None)
    if patches:
        patches_out: dict = {}
        for name, ps in patches.items():
            d = dataclasses.asdict(ps)
            for fname, fdict in (d.get("fields") or {}).items():
                if isinstance(fdict, dict):
                    fdict.pop("values", None)
            patches_out[name] = d
        out["patches"] = patches_out
    return out


def _build_summary(provider_name, verdict, species_name, life_stage,
                   user_parameters, design_question, case_dir):
    return {
        "timestamp": datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H%M%SZ"),
        "step": "assess",
        "run_type": "biology_cli",
        "input": {
            "species": species_name,
            "life_stage": life_stage,
            "user_parameters": user_parameters,
            "design_question": design_question,
            "case_dir": str(case_dir),
        },
        "llm": {
            "provider": provider_name,
            "model": verdict.model,
            "input_tokens": verdict.input_tokens,
            "output_tokens": verdict.output_tokens,
            "total_tokens": verdict.input_tokens + verdict.output_tokens,
            "cost_usd": verdict.cost_usd,
            "duration_seconds": verdict.duration_seconds,
            "stop_reason": verdict.stop_reason,
        },
        "metrics": _metrics_summary(verdict.metrics),
        "verdict": {
            "verdict": verdict.verdict,
            "screening_only": verdict.screening_only,
            "confidence": verdict.confidence,
            "sim_fidelity": verdict.sim_fidelity,
            "drivers": verdict.drivers,
            "unassessed_thresholds": verdict.unassessed_thresholds,
            "recommendations": verdict.recommendations,
            "limitations": verdict.limitations,
            "summary": verdict.summary,
            # Subtask 30: source-citation drift scan over LLM prose. Always
            # serialized when the scan ran so consumers can distinguish
            # "scan ran, found nothing" from "scan didn't run".
            "_llm_prose_audit": verdict.llm_prose_audit,
        },
    }


def _print_summary(summary, verdict):
    llm = summary["llm"]
    metrics = summary["metrics"]
    cost = f"${llm['cost_usd']:.4f}" if llm["cost_usd"] is not None else "unknown"
    duration = f"{llm['duration_seconds']:.1f}s" if llm["duration_seconds"] else "n/a"
    print()
    print("==> Run summary")
    print(f"    Provider:   {llm['provider']}")
    print(f"    Model:      {llm['model']}")
    print(f"    Tokens:     {llm['input_tokens']} in / {llm['output_tokens']} out / "
          f"{llm['total_tokens']} total")
    print(f"    Cost:       {cost}")
    print(f"    Duration:   {duration}")
    print()
    print("==> CFD metrics extracted")
    print(f"    Time step:  {metrics['time_step']}")
    print(f"    |U|:        max={metrics['velocity_magnitude']['max']:.4f} m/s, "
          f"mean={metrics['velocity_magnitude']['mean']:.4f}")
    print(f"    k:          max={metrics['turbulent_kinetic_energy']['max']:.4e}, "
          f"mean={metrics['turbulent_kinetic_energy']['mean']:.4e}")
    if "vorticity_magnitude" in metrics:
        v = metrics["vorticity_magnitude"]
        print(f"    |ω|:        max={v['max']:.3f} 1/s, mean={v['mean']:.3f}")
    if "q_criterion" in metrics:
        q = metrics["q_criterion"]
        print(f"    Q:          max={q['max']:.3e}, mean={q['mean']:.3e}")
    print()
    print(f"==> Verdict: {verdict.verdict.upper()}"
          + (f"  (screening_only)" if verdict.screening_only else ""))
    print(f"    Confidence: {verdict.confidence:.2f}")
    print()
    if verdict.summary:
        print(f"    Summary: {verdict.summary}")
    print()
    if verdict.drivers:
        print(f"    Drivers ({len(verdict.drivers)}):")
        for d in verdict.drivers:
            status_marker = {"passed": "✓", "marginal": "~", "failed": "✗"}.get(d.get("status"), "?")
            print(f"      {status_marker} {d.get('check')}: {d.get('metric')}={d.get('value')} "
                  f"vs {d.get('threshold_name')}={d.get('threshold_value')} "
                  f"[{d.get('threshold_source')}]")
    if verdict.recommendations:
        print(f"\n    Recommendations:")
        for r in verdict.recommendations:
            print(f"      - {r}")
    if verdict.limitations:
        print(f"\n    Limitations:")
        for l in verdict.limitations:
            print(f"      - {l}")


def _resolve_log_dir() -> Path:
    """logs/assess/ — per-step folder (Biology agent runs in the assess step)."""
    return Path(__file__).parent.parent / "logs" / "assess"


if __name__ == "__main__":
    sys.exit(main())
