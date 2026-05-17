"""GET /requests/{request_id}/result — verdict + presigned report URL.

State machine (per deploy/api/contract.yaml + aws.md §11.4):
  200 — pipeline completed, all three outputs present; return verdict + presigned URLs
        (FISH_FRIENDLY / MARGINAL / NOT_FISH_FRIENDLY all return 200)
  409 — pipeline still running (inputs present, outputs missing, no _failed)
  500 — pipeline failed (_failed marker present in outputs prefix)
  404 — unknown request_id (no inputs AND no outputs AND no _failed)
  400 — malformed request_id (not a UUID)

Preserves `_provisional` markers in driver `location_hint` strings
verbatim (HANDOFF.md §6 contract). Preserves `scaffold_state` on the
top-level response.
"""
from __future__ import annotations

import json
import logging
import os
import uuid
from typing import Any

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger()
logger.setLevel(logging.INFO)

DOWNLOAD_TTL_SECONDS = 3600  # 1 hour; per contract for report.pdf + assess.json
CORS_HEADERS = {
    "content-type": "application/json",
    "access-control-allow-origin": "*",
}


def _region() -> str:
    return os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-west-2"


def _input_bucket() -> str:
    return os.environ.get("FISHFLOW_INPUT_BUCKET") or os.environ["INPUT_BUCKET"]


def _output_bucket() -> str:
    return os.environ.get("FISHFLOW_OUTPUT_BUCKET") or os.environ["OUTPUT_BUCKET"]


def _json_response(status_code: int, body: dict) -> dict:
    return {
        "statusCode": status_code,
        "headers": CORS_HEADERS,
        "body": json.dumps(body),
    }


def _error(status_code: int, error_code: str, message: str, **details) -> dict:
    body: dict = {"error_code": error_code, "message": message}
    if details:
        body["details"] = details
    return _json_response(status_code, body)


def _validate_uuid(s: str) -> bool:
    try:
        uuid.UUID(s)
        return True
    except (ValueError, AttributeError, TypeError):
        return False


def _s3_object_exists(s3: Any, bucket: str, key: str) -> bool:
    try:
        s3.head_object(Bucket=bucket, Key=key)
        return True
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
            return False
        raise


def _s3_read_json(s3: Any, bucket: str, key: str) -> dict:
    obj = s3.get_object(Bucket=bucket, Key=key)
    return json.loads(obj["Body"].read())


def _try_read_json(s3: Any, bucket: str, key: str) -> dict | None:
    """Best-effort JSON read. Returns None if the key is missing OR the
    bytes don't parse — used by the 409 path to assemble nullable
    progress/carbon blocks without raising on early-poll absence."""
    try:
        return _s3_read_json(s3, bucket, key)
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
            return None
        logger.warning("S3 read error on s3://%s/%s: %s", bucket, key, e)
        return None
    except Exception as exc:
        logger.warning("JSON parse error on s3://%s/%s: %s", bucket, key, exc)
        return None


# Field names match what subtask 16 will write into _meta.json when the
# real ElectricityMap HTTP client lands. Today the Router writes a
# subset (region, zone, carbon_intensity_gco2_per_kwh) — the missing
# fields default per the table below so the FE always sees the same shape.
_CARBON_FIELD_DEFAULTS: dict[str, Any] = {
    "region": "us-west-2",
    "zone": "US-NW-BPAT",
    "carbon_intensity_gco2_per_kwh": None,
    "carbon_data_stale": True,  # True until subtask 16's live client says otherwise
    "power_breakdown": None,
    "renewable_pct": None,
    "fossil_free_pct": None,
    "carbon_data_datetime": None,
}


def _build_carbon_block(meta: dict | None) -> dict | None:
    """Map the Router's `_meta.json` to the carbon-card shape the FE
    binds against. Returns None if `_meta.json` hasn't been written yet
    (very-early poll, pre-Router) — FE handles the sub-state."""
    if meta is None:
        return None
    return {
        field: meta.get(field, default)
        for field, default in _CARBON_FIELD_DEFAULTS.items()
    }


def _build_progress_block(status: dict | None) -> dict | None:
    """Pass-through of the pipeline's _status.json. Returns None if not
    yet written (very-early poll before the first step boundary)."""
    if status is None:
        return None
    return {
        "current_step": status.get("current_step"),
        "step_index": status.get("step_index"),
        "step_count": status.get("step_count"),
        "steps": status.get("steps") or [],
    }


def _build_request_result(
    *,
    request_id: str,
    assess_data: dict,
    run_meta: dict,
    report_url: str,
    assess_url: str,
) -> dict:
    """Map dev/ assess.json + _run_meta.json onto the RequestResult schema.

    Preserves `_provisional` markers in driver location_hint verbatim
    (per HANDOFF.md §6). Maps dev/'s verdict labels (not_fish_friendly,
    marginal, fish_friendly) to the contract's enum
    (NOT_FISH_FRIENDLY / MARGINAL / FISH_FRIENDLY).
    """
    verdict_block = assess_data.get("verdict") or {}
    raw_verdict = verdict_block.get("verdict") or ""
    verdict_upper = raw_verdict.upper()

    drivers_out = []
    for d in verdict_block.get("drivers") or []:
        loc_hint = d.get("location_hint") or ""
        driver_dict = {
            "rule": d.get("threshold_name") or d.get("check") or "unknown",
            "status": (d.get("status") or "").upper(),
            "location_hint": loc_hint,
        }
        # Optional fields when present
        if "measured_value" in d:
            driver_dict["measured_value"] = d["measured_value"]
        if "threshold" in d:
            driver_dict["threshold"] = d["threshold"]
        # Surfacing convention per HANDOFF.md §6: provisional asterisk lives
        # in the location_hint string. Expose as a structured boolean too so
        # the contract's `_provisional` field is populated (subtask 05+06+07
        # all flagged the _run_meta counter for the same upgrade).
        driver_dict["_provisional"] = "provisional" in loc_hint.lower()
        drivers_out.append(driver_dict)

    return {
        "request_id": request_id,
        "verdict": verdict_upper if verdict_upper in (
            "FISH_FRIENDLY", "MARGINAL", "NOT_FISH_FRIENDLY"
        ) else raw_verdict,
        "confidence": verdict_block.get("confidence"),
        "scaffold_state": assess_data.get("scaffold_state"),
        "drivers": drivers_out,
        "report_url": report_url,
        "assess_url": assess_url,
        "region": run_meta.get("region", "us-west-2"),
        # Subtask 18: `zone` propagates from _meta.json (Router-written) →
        # _run_meta.json → top-level RequestResult. FE carbon card reads
        # `result.zone` directly instead of inferring from `region`.
        # Nullable for pre-subtask-18 runs where _run_meta lacked the field.
        "zone": run_meta.get("zone"),
        "carbon_intensity_g_co2_per_kwh": run_meta.get("carbon_intensity_gco2_per_kwh"),
        "run_seconds": run_meta.get("total_run_seconds"),
    }


def lambda_handler(event: dict, context, *, s3_client: Any = None) -> dict:
    path_params = event.get("pathParameters") or {}
    request_id = path_params.get("request_id")
    if not request_id or not _validate_uuid(request_id):
        return _error(
            400,
            "INVALID_REQUEST_ID",
            "request_id must be a valid UUID",
            request_id=request_id,
        )

    s3 = s3_client or boto3.client("s3", region_name=_region())
    input_bucket = _input_bucket()
    output_bucket = _output_bucket()

    failed_key = f"outputs/{request_id}/_failed"
    report_key = f"outputs/{request_id}/report.pdf"
    assess_key = f"outputs/{request_id}/assess.json"
    meta_key = f"outputs/{request_id}/_run_meta.json"
    input_marker_key = f"inputs/{request_id}/input.json"

    # 1. Cheapest negative: check _failed marker.
    try:
        if _s3_object_exists(s3, output_bucket, failed_key):
            try:
                failed_payload = _s3_read_json(s3, output_bucket, failed_key)
                error_msg = failed_payload.get("error_message") or "pipeline failed"
            except Exception:
                error_msg = "pipeline failed (failure marker not parseable)"
            return _error(
                500, "PIPELINE_FAILED", error_msg, request_id=request_id
            )
    except ClientError as e:
        logger.exception("S3 HeadObject failed on _failed: %s", e)
        return _error(500, "S3_ERROR", "Could not check failure marker")

    # 2. Check for all three success artifacts.
    try:
        have_report = _s3_object_exists(s3, output_bucket, report_key)
        have_assess = _s3_object_exists(s3, output_bucket, assess_key)
        have_meta = _s3_object_exists(s3, output_bucket, meta_key)
    except ClientError as e:
        logger.exception("S3 HeadObject failed on outputs: %s", e)
        return _error(500, "S3_ERROR", "Could not check outputs")

    if have_report and have_assess and have_meta:
        try:
            assess_data = _s3_read_json(s3, output_bucket, assess_key)
            run_meta = _s3_read_json(s3, output_bucket, meta_key)
        except Exception as exc:
            logger.exception("could not read outputs JSON: %s", exc)
            return _error(500, "S3_ERROR", "Could not read result payload")

        try:
            report_url = s3.generate_presigned_url(
                "get_object",
                Params={"Bucket": output_bucket, "Key": report_key},
                ExpiresIn=DOWNLOAD_TTL_SECONDS,
            )
            assess_url = s3.generate_presigned_url(
                "get_object",
                Params={"Bucket": output_bucket, "Key": assess_key},
                ExpiresIn=DOWNLOAD_TTL_SECONDS,
            )
        except Exception as exc:
            logger.exception("presigned GET URL generation failed: %s", exc)
            return _error(500, "PRESIGN_FAILED", "Could not generate download URLs")

        return _json_response(
            200,
            _build_request_result(
                request_id=request_id,
                assess_data=assess_data,
                run_meta=run_meta,
                report_url=report_url,
                assess_url=assess_url,
            ),
        )

    # 3. Outputs missing → check inputs for the 404-vs-409 distinction.
    try:
        have_input = _s3_object_exists(s3, input_bucket, input_marker_key)
    except ClientError as e:
        logger.exception("S3 HeadObject failed on inputs: %s", e)
        return _error(500, "S3_ERROR", "Could not check inputs")

    if have_input:
        # Enrich 409 with progress (from outputs/_status.json) + carbon
        # (from inputs/_meta.json) per subtask 14. Both blocks are
        # nullable — FE handles sub-states for early polls.
        status_key = f"outputs/{request_id}/_status.json"
        meta_for_carbon_key = f"inputs/{request_id}/_meta.json"
        status_doc = _try_read_json(s3, output_bucket, status_key)
        meta_doc = _try_read_json(s3, input_bucket, meta_for_carbon_key)
        running_body = {
            "error_code": "PIPELINE_RUNNING",
            "message": "Pipeline is still running; poll again",
            "details": {"request_id": request_id},
            "progress": _build_progress_block(status_doc),
            "carbon": _build_carbon_block(meta_doc),
        }
        return _json_response(409, running_body)

    return _error(
        404, "REQUEST_NOT_FOUND", "Unknown request_id", request_id=request_id
    )
