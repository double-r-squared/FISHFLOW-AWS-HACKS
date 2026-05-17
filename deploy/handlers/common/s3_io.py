"""S3 helpers — boto3-backed download + upload for the Fargate pipeline.

Two buckets per v1 layout:
    s3://<input_bucket>/inputs/<request_id>/{sketch.stl, input.json, _meta.json}
    s3://<output_bucket>/outputs/<request_id>/{report.pdf, assess.json, _run_meta.json, _failed?}
"""
from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class S3Layout:
    input_bucket: str
    output_bucket: str

    def input_stl_key(self, request_id: str) -> str:
        return f"inputs/{request_id}/sketch.stl"

    def input_json_key(self, request_id: str) -> str:
        return f"inputs/{request_id}/input.json"

    def input_meta_key(self, request_id: str) -> str:
        return f"inputs/{request_id}/_meta.json"

    def report_key(self, request_id: str) -> str:
        return f"outputs/{request_id}/report.pdf"

    def assess_key(self, request_id: str) -> str:
        """Durable per aws.md §11.1 — long-retention prefix."""
        return f"outputs/{request_id}/assess.json"

    def run_meta_key(self, request_id: str) -> str:
        return f"outputs/{request_id}/_run_meta.json"

    def failed_marker_key(self, request_id: str) -> str:
        return f"outputs/{request_id}/_failed"

    def status_key(self, request_id: str) -> str:
        """Per-step progress sidecar (subtask 14). Overwritten on each
        step boundary by the Fargate pipeline entrypoint; read by the
        result endpoint when responding 409 (pipeline still running)."""
        return f"outputs/{request_id}/_status.json"


def layout_from_env() -> S3Layout:
    return S3Layout(
        input_bucket=os.environ["INPUT_BUCKET"],
        output_bucket=os.environ["OUTPUT_BUCKET"],
    )


def download_input_bundle(
    layout: S3Layout,
    request_id: str,
    dest_dir: Path,
    *,
    s3_client: Any = None,
) -> dict[str, Path]:
    """Download the three input artifacts to dest_dir/.

    Returns mapping {"stl": <path>, "input_json": <path>, "meta_json": <path>}.
    _meta.json is OPTIONAL — if missing, the entry maps to None and the
    caller decides whether the run can proceed (v1: yes, with carbon
    intensity defaulted).
    """
    s3 = s3_client or boto3.client(
        "s3",
        region_name=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION"),
    )
    dest_dir.mkdir(parents=True, exist_ok=True)

    targets = {
        "stl": (layout.input_stl_key(request_id), dest_dir / "sketch.stl", True),
        "input_json": (layout.input_json_key(request_id), dest_dir / "input.json", True),
        "meta_json": (layout.input_meta_key(request_id), dest_dir / "_meta.json", False),
    }
    result: dict[str, Path | None] = {}
    for name, (key, path, required) in targets.items():
        try:
            s3.download_file(layout.input_bucket, key, str(path))
            result[name] = path
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") in ("404", "NoSuchKey"):
                if required:
                    raise FileNotFoundError(
                        f"required input missing: s3://{layout.input_bucket}/{key}"
                    ) from e
                result[name] = None
            else:
                raise
    return result  # type: ignore[return-value]


def load_input_meta(meta_path: Path | None) -> dict:
    """Parse _meta.json or return defaults for the MVP.

    MVP defaults match the spec's hardcoded ElectricityMap zone:
    US-NW-BPAT @ 180 gCO2/kWh.
    """
    if meta_path is None or not meta_path.exists():
        return {
            "carbon_intensity_gco2_per_kwh": 180.0,
            "zone": "US-NW-BPAT",
            "region": "us-west-2",
        }
    with meta_path.open() as f:
        return json.load(f)


def upload_outputs(
    layout: S3Layout,
    request_id: str,
    *,
    report_pdf: Path,
    assess_json: Path,
    run_meta_json: Path,
    s3_client: Any = None,
) -> dict[str, str]:
    """Upload the three success artifacts. Returns mapping name → s3 key."""
    s3 = s3_client or boto3.client(
        "s3",
        region_name=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION"),
    )
    uploads = {
        "report.pdf": (report_pdf, layout.report_key(request_id), "application/pdf"),
        "assess.json": (assess_json, layout.assess_key(request_id), "application/json"),
        "_run_meta.json": (
            run_meta_json,
            layout.run_meta_key(request_id),
            "application/json",
        ),
    }
    keys: dict[str, str] = {}
    for name, (src, key, content_type) in uploads.items():
        if not src.exists():
            raise FileNotFoundError(f"expected output missing: {src}")
        s3.upload_file(
            str(src),
            layout.output_bucket,
            key,
            ExtraArgs={"ContentType": content_type},
        )
        keys[name] = key
    return keys


def upload_failure_marker(
    layout: S3Layout,
    request_id: str,
    *,
    error_message: str,
    s3_client: Any = None,
) -> str:
    """Drop a `_failed` marker so the result endpoint can return 5xx."""
    s3 = s3_client or boto3.client(
        "s3",
        region_name=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION"),
    )
    key = layout.failed_marker_key(request_id)
    body = json.dumps({"error_message": error_message}).encode("utf-8")
    s3.put_object(
        Bucket=layout.output_bucket,
        Key=key,
        Body=body,
        ContentType="application/json",
    )
    return key


def write_status(
    layout: S3Layout,
    request_id: str,
    *,
    current_step: str | None,
    step_index: int,
    step_count: int,
    steps: list[dict],
    s3_client: Any = None,
) -> bool:
    """Write _status.json sidecar to S3 (subtask 14 health-ping).

    Best-effort: returns True on success, False on write failure. Pipeline
    correctness trumps progress visibility — callers should NOT raise on
    a False return; just log and continue.

    `current_step` may be None on the initial "all pending" pre-step
    write or on the final "all complete" post-pipeline write.
    """
    s3 = s3_client or boto3.client(
        "s3",
        region_name=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION"),
    )
    payload = {
        "current_step": current_step,
        "step_index": step_index,
        "step_count": step_count,
        "steps": steps,
    }
    try:
        s3.put_object(
            Bucket=layout.output_bucket,
            Key=layout.status_key(request_id),
            Body=json.dumps(payload, indent=2).encode("utf-8"),
            ContentType="application/json",
        )
        return True
    except Exception as exc:
        logger.warning("_status.json write failed for %s: %s", request_id, exc)
        return False


def read_status(
    layout: S3Layout,
    request_id: str,
    *,
    s3_client: Any = None,
) -> dict | None:
    """Read _status.json from S3. Returns None if not yet written or
    on any read error — caller (the result endpoint) treats both as
    'no progress block available yet'."""
    s3 = s3_client or boto3.client(
        "s3",
        region_name=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION"),
    )
    try:
        obj = s3.get_object(
            Bucket=layout.output_bucket,
            Key=layout.status_key(request_id),
        )
        return json.loads(obj["Body"].read())
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") in ("NoSuchKey", "404", "NotFound"):
            return None
        logger.warning("_status.json read error for %s: %s", request_id, e)
        return None
    except Exception as exc:
        logger.warning("_status.json parse error for %s: %s", request_id, exc)
        return None
