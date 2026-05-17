"""POST /requests — issues a presigned S3 PUT URL pair for client upload.

The client uploads sketch.stl and input.json directly to S3 via presigned
URLs (not through API Gateway), because STL files can exceed API Gateway's
10 MB payload limit. Contract:
    deploy/api/contract.yaml — UploadRequest + UploadResponse schemas.

Trigger ordering contract (HANDOFF.md + contract.yaml): the client
uploads input.json first, then sketch.stl. The .stl arrival triggers the
Router Lambda (subtask 07), which then reads the sibling input.json.
"""
from __future__ import annotations

import json
import logging
import os
import uuid
from typing import Any

import boto3

# Two import styles: relative for local pytest (deploy.handlers.api package
# context); absolute for the Lambda bundle (CodeUri=../handlers/api/ ships
# species_catalog.py as a sibling top-level module).
try:
    from . import species_catalog  # type: ignore[import]
except ImportError:  # Lambda runtime
    import species_catalog  # type: ignore[import]

logger = logging.getLogger()
logger.setLevel(logging.INFO)

PRESIGNED_TTL_SECONDS = 900  # 15 min, per deploy/api/contract.yaml
CORS_HEADERS = {
    "content-type": "application/json",
    # HttpApi v2 with CorsConfiguration adds CORS headers at the gateway
    # layer; including them in the Lambda response is belt-and-suspenders.
    "access-control-allow-origin": "*",
}


def _region() -> str:
    return os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-west-2"


def _input_bucket() -> str:
    # Inherited from SAM Globals.Function.Environment.Variables.
    return os.environ.get("FISHFLOW_INPUT_BUCKET") or os.environ["INPUT_BUCKET"]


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


def _parse_body(event: dict) -> dict | None:
    """HttpApi v2 wraps the body in a string (possibly base64). Returns
    parsed dict, or None for invalid/missing payloads (caller returns 400)."""
    raw = event.get("body")
    if raw is None:
        return None
    if event.get("isBase64Encoded"):
        import base64
        try:
            raw = base64.b64decode(raw).decode("utf-8")
        except Exception:
            return None
    if not isinstance(raw, str):
        return None
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def lambda_handler(event: dict, context, *, s3_client: Any = None) -> dict:
    body = _parse_body(event)
    if body is None:
        return _error(400, "INVALID_BODY", "Request body must be JSON object")

    species = body.get("species")
    life_stage = body.get("life_stage")
    if not isinstance(species, str) or not species:
        return _error(400, "MISSING_FIELD", "Required field: species")
    if not isinstance(life_stage, str) or not life_stage:
        return _error(400, "MISSING_FIELD", "Required field: life_stage")

    if not species_catalog.is_supported(species, life_stage):
        return _error(
            400,
            "UNSUPPORTED_SPECIES",
            f"species/life_stage combination not supported: {species}/{life_stage}",
            species=species,
            life_stage=life_stage,
        )

    s3 = s3_client or boto3.client("s3", region_name=_region())
    request_id = str(uuid.uuid4())
    bucket = _input_bucket()
    stl_key = f"inputs/{request_id}/sketch.stl"
    input_json_key = f"inputs/{request_id}/input.json"

    # Sign both URLs with ContentType=application/octet-stream so the client's
    # PUT can send a matching Content-Type header — required because browser
    # XHR auto-adds a Content-Type based on Blob.type, and S3 validates the
    # signature against canonical-request fields INCLUDING content-type. If
    # signed without ContentType but client sends one, S3 returns 403
    # SignatureDoesNotMatch. Subtask 11 surfaced this for curl (fixed there
    # by suppressing Content-Type); the browser fix is to sign + send a
    # matching value. application/octet-stream is the safe choice for both
    # files (S3 stores raw bytes; the type label is just metadata).
    try:
        stl_url = s3.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": bucket,
                "Key": stl_key,
                "ContentType": "application/octet-stream",
            },
            ExpiresIn=PRESIGNED_TTL_SECONDS,
        )
        input_json_url = s3.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": bucket,
                "Key": input_json_key,
                "ContentType": "application/octet-stream",
            },
            ExpiresIn=PRESIGNED_TTL_SECONDS,
        )
    except Exception as exc:
        logger.exception("presigned URL generation failed: %s", exc)
        return _error(500, "PRESIGN_FAILED", "Could not generate upload URLs")

    response_body = {
        "request_id": request_id,
        "stl_upload_url": stl_url,
        "input_json_upload_url": input_json_url,
        "result_url": f"/requests/{request_id}/result",
        "expires_in_seconds": PRESIGNED_TTL_SECONDS,
    }
    logger.info(
        "reserved request_id=%s species=%s life_stage=%s",
        request_id,
        species,
        life_stage,
    )
    return _json_response(202, response_body)
