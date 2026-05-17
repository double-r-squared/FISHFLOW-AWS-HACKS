"""Fargate task entrypoint — runs the full FishFlow pipeline.

This module is the container's CMD. Receives the request_id via env var
(set by the Router Lambda at `ecs.run_task` time), downloads the request
inputs from S3, runs all six pipeline steps inline, uploads outputs to S3,
then exits.

Per aws.md §1 — this module is a THIN wrapper around the dev/ scripts.
It MUST NOT reimplement business logic. Each step shells out to the dev/
script or imports the dev/ function as appropriate.

Step sequence (single source of truth: dev/scripts/smoke_test.sh):
    1. translate    LLM   ~$0.02   dev/scripts/run_translator.py
    2. mesh         CFD            dev/byom + dev/fishflow/openfoam
    3. solve        CFD            foamRun (incompressibleFluid + kOmegaSST)
    4. render       CFD            foamToVTK + matplotlib plates
    5. assess       LLM   ~$0.05   dev/scripts/run_biology.py
    6. report       Jinja          dev/scripts/run_report.py → PDF

Outputs (S3 keys):
    outputs/<request_id>/report.pdf      ← the user-facing artifact
    outputs/<request_id>/assess.json     ← durable audit trail (aws.md §11.1)
    outputs/<request_id>/_run_meta.json  ← carbon intensity, region, timings

Biology invariants the entrypoint MUST preserve (aws.md §11):
    - assess.json is durable — uploaded to the long-retention outputs/
      prefix, NOT to a case_dir prefix that lifecycle-ages out.
    - CloudWatch metric tags MUST include species, life_stage, scaffold_state.
    - Preserve `_provisional` flags + `_llm_prose_audit` verbatim.
"""
from __future__ import annotations


def main() -> int:
    """Container entrypoint. Returns process exit code."""
    raise NotImplementedError(
        "Pipeline entrypoint stub. Implementation responsibilities: "
        "(1) read REQUEST_ID, INPUT_BUCKET, OUTPUT_BUCKET, REGION env vars; "
        "(2) hydrate OPENROUTER_API_KEY from Secrets Manager; "
        "(3) aws s3 sync s3://<inputs>/<request_id>/ /tmp/work/inputs/; "
        "(4) shell out to dev/scripts/smoke_test.sh --pipeline (or call each "
        "step's dev/ entry function in-process for tighter error handling); "
        "(5) upload report.pdf + assess.json + _run_meta.json to s3://<outputs>/<request_id>/; "
        "(6) emit per-step wall-clock to CloudWatch with species/life_stage/scaffold_state tags."
    )


if __name__ == "__main__":
    raise SystemExit(main())
