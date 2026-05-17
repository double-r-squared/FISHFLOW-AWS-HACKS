"""Fargate pipeline entrypoint.

Container CMD. Reads request_id + S3 bucket names from env, downloads the
request inputs, shells out to `bash dev/scripts/smoke_test.sh --pipeline …`
with `FISHFLOW_NATIVE_OPENFOAM=1` so OpenFOAM utilities run directly off
PATH (no nested Docker), uploads outputs to S3, emits CloudWatch metrics,
exits.

Step sequencing is owned by `dev/scripts/smoke_test.sh` (HANDOFF.md §10
single source of truth). This module never duplicates it.
"""
from __future__ import annotations

import argparse
import datetime
import json
import logging
import os
import shlex
import shutil
import subprocess
import sys
import time
import traceback
from dataclasses import dataclass
from pathlib import Path

from ..common import metrics as cw_metrics
from ..common import s3_io
from ..common.metrics import RequestTags
from ..common.secrets import LLM_ENV_VAR, get_openrouter_key

logger = logging.getLogger("fishflow.pipeline")

# Inside the container (set by Dockerfile):
#   /opt/fishflow              dev/ install (read-only image layer)
#   /opt/fishflow/.tmp         symlink → /tmp/.fishflow/.tmp       writable
#   /opt/fishflow/logs         symlink → /tmp/.fishflow/logs       writable
#   /opt/fishflow/reports      symlink → /tmp/.fishflow/reports    writable
FISHFLOW_DEV_ROOT = Path(os.environ.get("FISHFLOW_DEV_ROOT", "/opt/fishflow"))
WORK_ROOT = Path(os.environ.get("FISHFLOW_WORK_ROOT", "/tmp/.fishflow/work"))
SCRATCH_DIRS = ("logs", "reports", ".tmp")

OPENFOAM_BASHRC = "/opt/openfoam12/etc/bashrc"
SMOKE_TEST_SH = "scripts/smoke_test.sh"

# Six top-level pipeline steps (subtask 14 health-ping granularity).
# Single source of truth across the entrypoint + status emission +
# smoke_test.sh's --step / --from argument set.
STEP_NAMES: tuple[str, ...] = (
    "translate", "mesh", "solve", "render", "assess", "report",
)

# v1 MVP only supports `template: "vertical_slot"` (per deploy/api/contract.yaml).
# All vertical-slot fixtures are chamber-mode (closed-shell baffles inside a
# pool). BYOM's `auto` topology misclassifies sketch-2.stl, returning no slots
# and breaking translate's mixing-length derivation. v2: derive topology from
# the input.json `template` field when more templates land.
TEMPLATE_TO_BYOM_TOPOLOGY = {
    "vertical_slot": "chamber",
}
BYOM_TOPOLOGY_FALLBACK = "chamber"


@dataclass(frozen=True)
class RunEnv:
    request_id: str
    input_bucket: str
    output_bucket: str
    region: str

    @classmethod
    def from_environ(cls) -> "RunEnv":
        missing = [
            v
            for v in ("REQUEST_ID", "INPUT_BUCKET", "OUTPUT_BUCKET", "AWS_REGION")
            if not os.environ.get(v)
        ]
        if missing:
            raise SystemExit(f"missing required env vars: {missing}")
        return cls(
            request_id=os.environ["REQUEST_ID"],
            input_bucket=os.environ["INPUT_BUCKET"],
            output_bucket=os.environ["OUTPUT_BUCKET"],
            region=os.environ["AWS_REGION"],
        )


def ensure_scratch_dirs() -> None:
    """Symlinks bake into the image at /opt/fishflow/{.tmp,logs,reports} →
    /tmp/.fishflow/{.tmp,logs,reports}. Symlink targets must exist."""
    for sub in SCRATCH_DIRS:
        (Path("/tmp/.fishflow") / sub).mkdir(parents=True, exist_ok=True)
    WORK_ROOT.mkdir(parents=True, exist_ok=True)


def load_scaffold_state(species: str, life_stage: str) -> bool:
    """Read dev/knowledge/species/<species>/<life_stage>/thresholds.json
    and return the `_scaffold_state` flag. Defaults to False if missing."""
    thresholds_path = (
        FISHFLOW_DEV_ROOT
        / "knowledge"
        / "species"
        / species
        / life_stage
        / "thresholds.json"
    )
    if not thresholds_path.exists():
        logger.warning("thresholds.json missing for %s/%s; defaulting scaffold_state=False",
                       species, life_stage)
        return False
    try:
        with thresholds_path.open() as f:
            data = json.load(f)
        return bool(data.get("_scaffold_state", False))
    except Exception as exc:
        logger.warning("failed to read scaffold_state from %s: %s", thresholds_path, exc)
        return False


def run_byom_preprocess(
    *,
    stl_path: Path,
    user_parameters: dict,
    output_dir: Path,
    topology: str = BYOM_TOPOLOGY_FALLBACK,
) -> int:
    """Shell out to `python3 -m byom.cli` to turn the raw STL into a
    smoke_test.sh-consumable mesh directory.

    smoke_test.sh's mesh step expects `<mesh_dir>/system/blockMeshDict`
    + `<mesh_dir>/system/snappyHexMeshDict` + `<mesh_dir>/constant/triSurface/*.stl`
    — i.e., a BYOM-preprocessed case dir, not a bare STL. This wrapper
    runs the preprocessing as a deterministic pre-step so the rest of
    the pipeline matches the local-dev workflow exactly.
    """
    cmd = [
        "python3", "-m", "byom.cli",
        "--stl", str(stl_path),
        "--output", str(output_dir),
        "--water-depth", str(user_parameters["water_depth_m"]),
        "--slope-pct", str(user_parameters["slope_pct"]),
        "--discharge", str(user_parameters["discharge_cms"]),
        "--biological-pool-count", str(user_parameters["biological_pool_count"]),
        "--topology", topology,
    ]
    logger.info("invoking byom.cli: %s", " ".join(cmd))
    proc = subprocess.run(cmd, cwd=str(FISHFLOW_DEV_ROOT), check=False)
    return proc.returncode


def _utc_now_iso() -> str:
    return datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def initial_steps_state() -> list[dict]:
    """Build the steps[] list for the first _status.json write (all pending)."""
    return [
        {
            "name": name,
            "status": "pending",
            "started_at": None,
            "completed_at": None,
            "duration_s": None,
        }
        for name in STEP_NAMES
    ]


def _smoke_env(openrouter_key: str) -> dict:
    env = os.environ.copy()
    # Subtask 19: keep the OpenRouter key in env even on the Bedrock
    # path. smoke_test.sh's preflight requires at least one of
    # OPENROUTER_API_KEY / ANTHROPIC_API_KEY before invoking any step
    # — passing the OpenRouter key satisfies that without us editing
    # the bash check. Provider selection is steered by
    # FISHFLOW_DEFAULT_PROVIDER below; OpenRouter is the fallback if
    # the user (or a future incident) flips the env var.
    env[LLM_ENV_VAR] = openrouter_key
    env["FISHFLOW_NATIVE_OPENFOAM"] = "1"
    # Subtask 19: default provider is Bedrock (us-west-2). Honors any
    # caller override (e.g., the task-def env carries 'bedrock' but a
    # smoke harness can set 'openrouter' for rollback). Without the
    # caller setting it, default to Bedrock here too so a manual local
    # `python -m deploy.handlers.pipeline.run` doesn't silently use
    # OpenRouter when the user wanted Bedrock.
    env.setdefault("FISHFLOW_DEFAULT_PROVIDER", "bedrock")
    env.setdefault(
        "FISHFLOW_DEFAULT_MODEL",
        "anthropic.claude-sonnet-4-5-20250929-v1:0",
    )
    return env


def run_smoke_test_step(
    *,
    step: str,
    is_first: bool,
    input_json: Path,
    mesh_dir: Path,
    openrouter_key: str,
) -> int:
    """Invoke `bash smoke_test.sh --pipeline` for ONE step.

    is_first=True  → no `--from`, smoke_test.sh creates a new case_dir
                     under .tmp/pipeline_<ts>/.
    is_first=False → passes `--from <step>` so smoke_test.sh reuses the
                     most-recent case_dir (the one the first call created).

    `FISHFLOW_NATIVE_OPENFOAM=1` triggers the openfoam_exec helper
    (subtask 01) to skip Docker. OpenFOAM env is sourced inline via the
    same bash -c invocation.

    Per-step bash invocations cost ~1-2s startup overhead each (OF env
    sourcing + smoke_test.sh init) — ~12s total across 6 steps. Trade-off
    accepted for the per-step status-emission boundary (subtask 14).
    """
    args = ["--pipeline"]
    if is_first:
        args += ["--step", step]
    else:
        args += ["--from", step, "--step", step]
    args += ["--input", str(input_json), "--mesh", str(mesh_dir), "-y"]
    inner_cmd = (
        f"source {shlex.quote(OPENFOAM_BASHRC)} && "
        f"exec bash {shlex.quote(SMOKE_TEST_SH)} "
        + " ".join(shlex.quote(a) for a in args)
    )
    logger.info(
        "step=%s is_first=%s invoking: %s",
        step, is_first, inner_cmd,
    )
    proc = subprocess.run(
        ["bash", "-c", inner_cmd],
        env=_smoke_env(openrouter_key),
        cwd=str(FISHFLOW_DEV_ROOT),
        check=False,
    )
    return proc.returncode


def run_pipeline_with_status(
    *,
    layout: "s3_io.S3Layout",
    request_id: str,
    input_json: Path,
    mesh_dir: Path,
    openrouter_key: str,
) -> int:
    """Run all 6 steps in order, emitting _status.json to S3 at each
    boundary (subtask 14). Returns 0 on full success; first step's exit
    code on failure (remaining steps stay 'pending' in the final status).

    Status writes are best-effort — failures are logged but never raise
    (spec: pipeline correctness trumps progress visibility).
    """
    steps = initial_steps_state()
    step_count = len(STEP_NAMES)

    # Initial: all pending; current_step=None signals "starting up".
    s3_io.write_status(
        layout, request_id,
        current_step=None, step_index=0, step_count=step_count, steps=steps,
    )

    for idx, step in enumerate(STEP_NAMES):
        # Mark this step running.
        started_iso = _utc_now_iso()
        started_mono = time.monotonic()
        steps[idx]["status"] = "running"
        steps[idx]["started_at"] = started_iso
        s3_io.write_status(
            layout, request_id,
            current_step=step, step_index=idx, step_count=step_count, steps=steps,
        )

        rc = run_smoke_test_step(
            step=step,
            is_first=(idx == 0),
            input_json=input_json,
            mesh_dir=mesh_dir,
            openrouter_key=openrouter_key,
        )

        duration_s = round(time.monotonic() - started_mono, 1)
        completed_iso = _utc_now_iso()

        if rc != 0:
            steps[idx]["status"] = "failed"
            steps[idx]["completed_at"] = completed_iso
            steps[idx]["duration_s"] = duration_s
            s3_io.write_status(
                layout, request_id,
                current_step=step, step_index=idx, step_count=step_count, steps=steps,
            )
            return rc

        steps[idx]["status"] = "complete"
        steps[idx]["completed_at"] = completed_iso
        steps[idx]["duration_s"] = duration_s
        s3_io.write_status(
            layout, request_id,
            current_step=step, step_index=idx, step_count=step_count, steps=steps,
        )

    # Final: all complete; current_step=None signals "post-pipeline".
    # Useful for debuggability even though the 200 response path doesn't
    # consume the status sidecar.
    s3_io.write_status(
        layout, request_id,
        current_step=None, step_index=step_count, step_count=step_count, steps=steps,
    )
    return 0


def find_latest_outputs() -> tuple[Path | None, Path | None]:
    """Locate the report.pdf + assess.json the pipeline just wrote.

    Returns (report_pdf_path, assess_json_path). Either may be None if
    the pipeline failed before producing it.
    """
    reports_root = FISHFLOW_DEV_ROOT / "reports"
    assess_root = FISHFLOW_DEV_ROOT / "logs" / "assess"

    latest_report: Path | None = None
    if reports_root.exists():
        candidates = sorted(
            (p for p in reports_root.glob("*/report.pdf") if p.is_file()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        latest_report = candidates[0] if candidates else None

    latest_assess: Path | None = None
    if assess_root.exists():
        candidates = sorted(
            (p for p in assess_root.glob("*_assess.json") if p.is_file()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        latest_assess = candidates[0] if candidates else None

    return latest_report, latest_assess


def collect_step_timings() -> dict[str, float]:
    """Read all per-step timing JSONs the smoke_test wrote.

    Returns {step: wall_clock_seconds} for whichever steps completed.
    Missing files are silently omitted — the metric just isn't emitted
    for that step.
    """
    timings: dict[str, float] = {}
    logs_root = FISHFLOW_DEV_ROOT / "logs"
    if not logs_root.exists():
        return timings
    for step in ("translate", "mesh", "solve", "render", "assess", "report"):
        step_dir = logs_root / step
        if not step_dir.exists():
            continue
        files = sorted(
            step_dir.glob("*_timing.json"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if not files:
            continue
        try:
            with files[0].open() as f:
                data = json.load(f)
            if isinstance(data.get("wall_clock_seconds"), (int, float)):
                timings[step] = float(data["wall_clock_seconds"])
        except Exception as exc:
            logger.warning("could not parse %s: %s", files[0], exc)
    return timings


def collect_llm_costs() -> dict[str, float]:
    """Read translate + assess log JSONs and pull llm.cost_usd from each.

    Returns {step: cost_usd} for whichever LLM steps produced a cost.
    Missing or unparseable logs are silently omitted (the LLM provider
    may return cost_usd=None — that's not an error, just unknown).
    """
    costs: dict[str, float] = {}
    logs_root = FISHFLOW_DEV_ROOT / "logs"
    for step, log_suffix in (("translate", "_translate.json"), ("assess", "_assess.json")):
        step_dir = logs_root / step
        if not step_dir.exists():
            continue
        files = sorted(
            (p for p in step_dir.glob(f"*{log_suffix}") if "_timing" not in p.name),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if not files:
            continue
        try:
            with files[0].open() as f:
                data = json.load(f)
            cost = (data.get("llm") or {}).get("cost_usd")
            if isinstance(cost, (int, float)):
                costs[step] = float(cost)
        except Exception as exc:
            logger.warning("could not parse LLM cost from %s: %s", files[0], exc)
    return costs


def extract_verdict_summary(assess_json_path: Path | None) -> dict:
    """Pull the verdict + confidence + scaffold/provisional flags from
    assess.json for the _run_meta.json payload. Pass-through of values
    only — no rewriting per aws.md §11.6."""
    if assess_json_path is None or not assess_json_path.exists():
        return {}
    try:
        with assess_json_path.open() as f:
            data = json.load(f)
    except Exception as exc:
        logger.warning("could not parse %s: %s", assess_json_path, exc)
        return {}

    verdict_block = data.get("verdict") or {}
    return {
        "verdict": verdict_block.get("verdict"),
        "confidence": verdict_block.get("confidence"),
        "scaffold_state": verdict_block.get("scaffold_state"),
        "drivers_count": len(verdict_block.get("drivers") or []),
        "provisional_drivers_count": sum(
            1
            for d in (verdict_block.get("drivers") or [])
            if d.get("_provisional")
        ),
    }


def build_run_meta(
    *,
    run_env: RunEnv,
    input_meta: dict,
    timings: dict[str, float],
    llm_costs: dict[str, float],
    verdict_summary: dict,
    total_run_seconds: float,
) -> dict:
    return {
        "request_id": run_env.request_id,
        "region": run_env.region,
        "zone": input_meta.get("zone", "US-NW-BPAT"),
        "carbon_intensity_gco2_per_kwh": input_meta.get(
            "carbon_intensity_gco2_per_kwh"
        ),
        "total_run_seconds": total_run_seconds,
        "step_timings_seconds": timings,
        "llm_costs_usd": llm_costs,
        "llm_cost_total_usd": sum(llm_costs.values()) if llm_costs else None,
        "verdict_summary": verdict_summary,
    }


def emit_all_metrics(
    *,
    tags: RequestTags,
    timings: dict[str, float],
    llm_costs: dict[str, float],
    input_meta: dict,
    run_env: RunEnv,
) -> None:
    for step, seconds in timings.items():
        cw_metrics.emit_wall_clock(step, seconds, tags)  # type: ignore[arg-type]
    for step, usd in llm_costs.items():
        cw_metrics.emit_llm_cost(step, usd, tags)  # type: ignore[arg-type]
    carbon = input_meta.get("carbon_intensity_gco2_per_kwh")
    if carbon is not None:
        cw_metrics.emit_carbon_intensity(float(carbon), run_env.region, tags)


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )
    parser = argparse.ArgumentParser(prog="fishflow.pipeline.run")
    parser.add_argument(
        "--keep-scratch",
        action="store_true",
        help="Skip cleanup of /tmp/.fishflow/work/<request_id>/. Diagnostic only.",
    )
    args = parser.parse_args()

    try:
        run_env = RunEnv.from_environ()
    except SystemExit as exc:
        logger.error("env validation failed: %s", exc)
        return 2

    layout = s3_io.S3Layout(
        input_bucket=run_env.input_bucket,
        output_bucket=run_env.output_bucket,
    )

    ensure_scratch_dirs()
    work_dir = WORK_ROOT / run_env.request_id

    start_total = time.monotonic()
    try:
        # 1. Hydrate OpenRouter key from Secrets Manager.
        try:
            openrouter_key = get_openrouter_key()
        except Exception as exc:
            raise RuntimeError(f"could not hydrate OpenRouter secret: {exc}") from exc

        # 2. Download inputs.
        downloaded = s3_io.download_input_bundle(layout, run_env.request_id, work_dir)
        input_json_path = downloaded["input_json"]
        # 3. Parse input.json for species / life_stage.
        with input_json_path.open() as f:
            input_data = json.load(f)
        species = input_data.get("species", "chinook")
        life_stage = input_data.get("life_stage", "adult")
        # 4. Read _meta.json (or MVP defaults).
        input_meta = s3_io.load_input_meta(downloaded.get("meta_json"))
        # 5. scaffold_state lookup from thresholds.json — never overridden by anything else.
        scaffold_state = load_scaffold_state(species, life_stage)

        tags = RequestTags(
            request_id=run_env.request_id,
            species=species,
            life_stage=life_stage,
            scaffold_state=scaffold_state,
        )

        # 6. BYOM preprocessing — turn sketch.stl into a mesh directory
        #    smoke_test.sh can consume. (Spec gap: spec assumed --mesh
        #    could be the raw STL dir; smoke_test.sh actually needs the
        #    BYOM-preprocessed case structure.)
        byom_case_dir = work_dir / "byom_case"
        template = input_data.get("template", "vertical_slot")
        byom_topology = TEMPLATE_TO_BYOM_TOPOLOGY.get(template, BYOM_TOPOLOGY_FALLBACK)
        byom_rc = run_byom_preprocess(
            stl_path=downloaded["stl"],
            user_parameters=input_data["user_parameters"],
            output_dir=byom_case_dir,
            topology=byom_topology,
        )
        if byom_rc != 0:
            raise RuntimeError(f"byom.cli exited {byom_rc}")

        # 7. Run smoke_test.sh step-by-step, emitting _status.json
        #    sidecar to S3 at each boundary (subtask 14 health-pings).
        exit_code = run_pipeline_with_status(
            layout=layout,
            request_id=run_env.request_id,
            input_json=input_json_path,
            mesh_dir=byom_case_dir,
            openrouter_key=openrouter_key,
        )
        if exit_code != 0:
            raise RuntimeError(f"smoke_test.sh step exited {exit_code}")

        # 7. Locate outputs the pipeline wrote.
        report_pdf, assess_json = find_latest_outputs()
        if report_pdf is None:
            raise RuntimeError("pipeline succeeded but no report.pdf was produced")
        if assess_json is None:
            raise RuntimeError("pipeline succeeded but no assess.json was produced")

        # 8. Build + write _run_meta.json.
        timings = collect_step_timings()
        llm_costs = collect_llm_costs()
        verdict_summary = extract_verdict_summary(assess_json)
        total_run_seconds = time.monotonic() - start_total
        run_meta = build_run_meta(
            run_env=run_env,
            input_meta=input_meta,
            timings=timings,
            llm_costs=llm_costs,
            verdict_summary=verdict_summary,
            total_run_seconds=total_run_seconds,
        )
        run_meta_path = work_dir / "_run_meta.json"
        run_meta_path.write_text(json.dumps(run_meta, indent=2))

        # 9. Upload outputs.
        s3_io.upload_outputs(
            layout,
            run_env.request_id,
            report_pdf=report_pdf,
            assess_json=assess_json,
            run_meta_json=run_meta_path,
        )

        # 10. Emit metrics (failures inside emit are logged but never re-raised).
        emit_all_metrics(
            tags=tags,
            timings=timings,
            llm_costs=llm_costs,
            input_meta=input_meta,
            run_env=run_env,
        )

        logger.info(
            "pipeline complete request_id=%s verdict=%s total_seconds=%.1f",
            run_env.request_id,
            verdict_summary.get("verdict"),
            total_run_seconds,
        )
        return 0

    except Exception as exc:
        tb = traceback.format_exc()
        logger.error("pipeline FAILED: %s\n%s", exc, tb)
        # Drop a failure marker so the result endpoint can return 5xx.
        try:
            s3_io.upload_failure_marker(
                layout,
                run_env.request_id,
                error_message=str(exc)[:1000],
            )
        except Exception as marker_exc:
            logger.error("also failed to write failure marker: %s", marker_exc)
        # Structured last-line error log so CloudWatch alarms can grep it.
        sys.stderr.write(
            "FISHFLOW_PIPELINE_FAILED "
            + json.dumps({"request_id": run_env.request_id, "error": str(exc)[:500]})
            + "\n"
        )
        return 1
    finally:
        if not args.keep_scratch and work_dir.exists():
            try:
                shutil.rmtree(work_dir)
            except Exception as exc:
                logger.warning("scratch cleanup failed: %s", exc)


if __name__ == "__main__":
    raise SystemExit(main())
