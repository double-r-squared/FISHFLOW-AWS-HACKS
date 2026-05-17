#!/usr/bin/env python3
"""run_translator.py — CLI for invoking the Translator agent.

Reads user parameters from a JSON file, runs the Translator agent against
Claude, writes the resulting case files to disk, and optionally tries to
mesh and run the case via the Docker OpenFOAM container.

Usage:
    export ANTHROPIC_API_KEY=...
    python scripts/run_translator.py \\
        --input examples/sample_input.json \\
        --output /tmp/generated_case \\
        [--validate]    # run blockMesh + foamRun in container

Example input file (JSON; subtask 47 schema):
{
  "user_parameters": {
    "water_depth_m": 1.0,
    "discharge_cms": 0.25,
    "slope_pct": 5.0,
    "biological_pool_count": 1
  },
  "design_question": "Will the recirculation zone trap juvenile Chinook?",
  "template": "vertical_slot",
  "species": "chinook",
  "life_stage": "juvenile"
}
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

# Make the package importable when running directly from the repo
sys.path.insert(0, str(Path(__file__).parent.parent))

# Auto-load .env from the repo root so users don't have to export keys manually
from dotenv import find_dotenv, load_dotenv  # noqa: E402

load_dotenv(find_dotenv(), override=False)

from fishflow.agents.translator import TranslatorAgent  # noqa: E402
from fishflow.knowledge.loader import KnowledgeLoader  # noqa: E402
from fishflow.llm import get_provider  # noqa: E402


def _auto_detect_provider() -> str:
    """Pick a default provider based on which credential is available.

    Order: explicit FISHFLOW_DEFAULT_PROVIDER → OpenRouter (cheaper, has Claude
    models too) → Anthropic direct → error if neither is set.
    """
    if explicit := os.environ.get("FISHFLOW_DEFAULT_PROVIDER"):
        return explicit
    if os.environ.get("OPENROUTER_API_KEY"):
        return "openrouter"
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "claude"
    raise RuntimeError(
        "No LLM credentials found. Set OPENROUTER_API_KEY or ANTHROPIC_API_KEY "
        "in your environment or .env file. See .env.example."
    )


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--input", required=True, type=Path,
                   help="JSON file with user_parameters and design_question")
    p.add_argument("--output", required=True, type=Path,
                   help="Directory to write generated case files into")
    p.add_argument("--knowledge", type=Path,
                   default=Path(__file__).parent.parent / "knowledge",
                   help="Path to the knowledge/ directory")
    p.add_argument("--provider", default=None,
                   help="LLM provider (default: auto-detect from env — prefers openrouter)")
    p.add_argument("--model", default=os.environ.get("FISHFLOW_DEFAULT_MODEL"),
                   help="Override model identifier (default: provider default or "
                        "FISHFLOW_DEFAULT_MODEL env var)")
    p.add_argument("--validate", action="store_true",
                   help="After writing files, run blockMesh + foamRun in Docker")
    p.add_argument(
        "--mesh", type=Path, default=None,
        help="Optional mesh override directory (BYOM-generated case dir or "
        "alternate meshes/<template> dir). When set, the translator reads "
        "geometric_descriptors.json from this directory. Otherwise the "
        "translator falls back to knowledge/templates/<template>/"
        "geometric_descriptors.json (subtask 47).",
    )
    args = p.parse_args()

    # 1. Load input
    with args.input.open() as f:
        input_data = json.load(f)

    user_parameters = input_data["user_parameters"]
    design_question = input_data["design_question"]
    template_name = input_data.get("template", "vertical_slot")
    species_name = input_data.get("species", "chinook")
    life_stage = input_data.get("life_stage", "juvenile")

    # Subtask 47: load STL-measured geometric descriptors. Prefer the mesh
    # override (BYOM-generated cases drop geometric_descriptors.json beside
    # the OpenFOAM dicts); fall back to the template's hand-authored copy.
    from fishflow.geometry.slot_detection import (  # noqa: E402
        load_geometric_descriptors,
        to_json_dict,
    )
    if args.mesh is not None:
        descriptors_dir = args.mesh
    else:
        descriptors_dir = args.knowledge / "templates" / template_name
    geometric_descriptors = to_json_dict(load_geometric_descriptors(descriptors_dir))

    # 2. Set up agent
    provider_name = args.provider or _auto_detect_provider()
    provider_kwargs = {"model": args.model} if args.model else {}
    llm = get_provider(provider_name, **provider_kwargs)
    loader = KnowledgeLoader(args.knowledge)
    agent = TranslatorAgent(
        llm=llm,
        loader=loader,
        template_name=template_name,
        species_name=species_name,
        life_stage=life_stage,
    )

    # 3. Run
    print(f"==> Calling {provider_name}/{llm.model_name} for "
          f"template={template_name} species={species_name} life_stage={life_stage}")
    result = agent.translate(user_parameters, design_question, geometric_descriptors)

    # 4. Write files
    args.output.mkdir(parents=True, exist_ok=True)
    for relpath, contents in result.case_files.items():
        out_path = args.output / relpath
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(contents, encoding="utf-8")

    # Save reasoning + raw response for debugging
    (args.output / "_translator_reasoning.txt").write_text(result.reasoning, encoding="utf-8")
    (args.output / "_translator_raw_response.json").write_text(result.raw_response, encoding="utf-8")

    # 5. Optional validation
    validation = {"blockmesh": "skipped", "foamrun": "skipped"}
    rc = 0
    if args.validate:
        print("\n==> Validating: running blockMesh in container")
        rc = _run_in_container(args.output, "blockMesh")
        validation["blockmesh"] = "success" if rc == 0 else "failed"
        if rc == 0:
            print("\n==> Validating: running foamRun -solver incompressibleFluid")
            rc = _run_in_container(args.output, "foamRun", "-solver", "incompressibleFluid")
            validation["foamrun"] = "success" if rc == 0 else "failed"

    # 6. Run summary — printed AND written as structured JSON for later analysis
    summary = _build_summary(
        provider_name=provider_name,
        result=result,
        input_data=input_data,
        output_dir=args.output,
        validation=validation,
    )
    _print_summary(summary, result)

    log_dir = _resolve_log_dir()
    log_dir.mkdir(parents=True, exist_ok=True)
    # If a pipeline parent set FISHFLOW_RUN_TIMESTAMP, both Translator and
    # Biology JSON logs share the same prefix so they group cleanly.
    log_prefix = os.environ.get("FISHFLOW_RUN_TIMESTAMP") or summary["timestamp"]
    log_path = log_dir / f"{log_prefix}_translate.json"
    log_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\n==> Run log: {log_path}")

    if args.validate and validation["blockmesh"] != "success":
        print("    blockMesh FAILED — stopping validation")
    elif args.validate and validation["foamrun"] != "success":
        print("    foamRun FAILED")
    elif args.validate:
        print("==> Validation succeeded.")

    return rc


def _build_summary(provider_name, result, input_data, output_dir, validation):
    """Structured run record for later analysis."""
    import datetime
    return {
        "timestamp": datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H%M%SZ"),
        "step": "translate",
        "run_type": "translator_cli",
        "input": {
            "template": input_data.get("template", "vertical_slot"),
            "species": input_data.get("species", "chinook"),
            "life_stage": input_data.get("life_stage", "juvenile"),
            "user_parameters": input_data["user_parameters"],
            "design_question": input_data["design_question"],
        },
        "llm": {
            "provider": provider_name,
            "model": result.model,
            "input_tokens": result.input_tokens,
            "output_tokens": result.output_tokens,
            "total_tokens": result.input_tokens + result.output_tokens,
            "cost_usd": result.cost_usd,
            "duration_seconds": result.duration_seconds,
            "stop_reason": result.stop_reason,
        },
        "translator": {
            "files_generated": len(result.case_files),
            "files": sorted(result.case_files.keys()),
            "reasoning": result.reasoning,
        },
        "validation": validation,
        "output_dir": str(output_dir),
    }


def _print_summary(summary, result):
    """Human-readable run summary."""
    llm = summary["llm"]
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
    print(f"    Stop:       {llm['stop_reason']}")
    print(f"    Files:      {summary['translator']['files_generated']} generated")
    print(f"    Validation: blockMesh={summary['validation']['blockmesh']}, "
          f"foamRun={summary['validation']['foamrun']}")

    if result.reasoning:
        snippet = result.reasoning[:300]
        print(f"\n    Reasoning excerpt: {snippet}")
        if len(result.reasoning) > 300:
            print(f"    ... (full text in {summary['output_dir']}/_translator_reasoning.txt)")


def _resolve_log_dir() -> Path:
    """logs/translate/ — per-step folder (organized by pipeline step name)."""
    return Path(__file__).parent.parent / "logs" / "translate"


def _run_in_container(case_dir: Path, *cmd: str) -> int:
    """Run a command inside the fishflow/openfoam:12 container with case_dir mounted.

    FISHFLOW_NATIVE_OPENFOAM=1 invokes the OpenFOAM utility directly with
    cwd=case_dir (Fargate / inside-the-OpenFOAM-container path, where nested
    Docker isn't available). Mirrors run_render.py's gate.
    """
    case_dir = case_dir.resolve()
    if os.environ.get("FISHFLOW_NATIVE_OPENFOAM") == "1":
        return subprocess.call(list(cmd), cwd=str(case_dir))
    docker_cmd = [
        "docker", "run", "--rm",
        "-v", f"{case_dir}:/case",
        "-w", "/case",
        "fishflow/openfoam:12",
        *cmd,
    ]
    return subprocess.call(docker_cmd)


if __name__ == "__main__":
    sys.exit(main())
