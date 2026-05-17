"""S3 helpers shared between Router Lambda + Fargate pipeline + API Lambdas.

Lives in deploy/ — never imports from dev/. Composes with the dev/ pipeline
modules; the dev/ business logic stays oblivious to S3.

v1 bucket layout (single-region, two buckets):

    s3://<input_bucket>/inputs/<request_id>/sketch.stl
    s3://<input_bucket>/inputs/<request_id>/input.json
    s3://<input_bucket>/inputs/<request_id>/_meta.json   (Router-written; carbon reading)

    s3://<output_bucket>/outputs/<request_id>/report.pdf      (user-facing)
    s3://<output_bucket>/outputs/<request_id>/assess.json     (durable audit per aws.md §11.1)
    s3://<output_bucket>/outputs/<request_id>/_run_meta.json  (per-step timings + final carbon footprint)
    s3://<output_bucket>/outputs/<request_id>/_failed         (Fargate-written on pipeline failure)
"""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class S3Layout:
    input_bucket: str
    output_bucket: str

    # --- input bucket keys ---
    def input_stl_key(self, request_id: str) -> str:
        return f"inputs/{request_id}/sketch.stl"

    def input_json_key(self, request_id: str) -> str:
        return f"inputs/{request_id}/input.json"

    def input_meta_key(self, request_id: str) -> str:
        return f"inputs/{request_id}/_meta.json"

    # --- output bucket keys ---
    def report_key(self, request_id: str) -> str:
        return f"outputs/{request_id}/report.pdf"

    def assess_key(self, request_id: str) -> str:
        """Durable per aws.md §11.1 — survives any future input-side lifecycle aging."""
        return f"outputs/{request_id}/assess.json"

    def run_meta_key(self, request_id: str) -> str:
        return f"outputs/{request_id}/_run_meta.json"

    def failed_marker_key(self, request_id: str) -> str:
        return f"outputs/{request_id}/_failed"


def layout_from_env() -> S3Layout:
    return S3Layout(
        input_bucket=os.environ["FISHFLOW_INPUT_BUCKET"],
        output_bucket=os.environ["FISHFLOW_OUTPUT_BUCKET"],
    )
