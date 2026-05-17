"""AWS Lambda entry point for the BYOM preprocessor.

The handler is stateless: it takes an HTTP event carrying a base64-encoded
STL plus user_parameters JSON, calls :func:`byom.preprocess.preprocess_stl`,
and returns the resulting file dict with each value base64-encoded for
HTTP transport.

Deployment is out of subtask 34 v1 scope (no API Gateway / S3 / IAM
scaffolding here); this stub fixes the contract so a future deployment
subtask can wire it up without revisiting the byom package itself.

Expected event payload::

    {
      "stl_b64": "<base64-encoded STL bytes>",
      "user_parameters": { ... },
      "output_name": "byom_case"   # optional, defaults to "byom_case"
    }

Return shape::

    {
      "statusCode": 200,
      "headers": {"Content-Type": "application/json"},
      "body": {
        "files": {
          "system/blockMeshDict": "<base64>",
          "system/snappyHexMeshDict": "<base64>",
          ...
        },
        "metadata": {
          "byom_version": "0.1.0",
          "n_files": 6
        }
      }
    }

Errors return ``statusCode: 400`` with an ``error`` field describing the
failure mode. The Lambda runtime catches uncaught exceptions and returns
its own 500; this handler converts user-facing validation errors to 400.
"""

from __future__ import annotations

import base64
import json
from typing import Any

from byom.preprocess import preprocess_stl
from byom import __version__


def handler(event: dict, context: Any = None) -> dict:
    """AWS Lambda entry point. See module docstring for event shape."""
    # API Gateway can deliver the body as a JSON-encoded string; accept both
    # shapes so the handler is portable to direct-invocation tests.
    if isinstance(event.get("body"), str):
        try:
            payload = json.loads(event["body"])
        except json.JSONDecodeError as exc:
            return _error(400, f"event body is not valid JSON: {exc}")
    else:
        payload = event.get("body") if isinstance(event.get("body"), dict) else event

    stl_b64 = payload.get("stl_b64")
    user_parameters = payload.get("user_parameters")
    output_name = payload.get("output_name", "byom_case")

    if not isinstance(stl_b64, str) or not stl_b64:
        return _error(400, "missing required field: 'stl_b64' (base64 STL bytes)")
    if not isinstance(user_parameters, dict):
        return _error(400, "missing required field: 'user_parameters' (dict)")

    try:
        stl_bytes = base64.b64decode(stl_b64, validate=True)
    except (ValueError, TypeError) as exc:
        return _error(400, f"'stl_b64' is not valid base64: {exc}")

    try:
        files = preprocess_stl(
            stl_bytes, user_parameters=user_parameters, output_name=output_name,
        )
    except Exception as exc:
        # Surface preprocessing failures (bad STL, degenerate geometry, etc.)
        # as 400 — they're user-input problems, not handler bugs.
        return _error(400, f"preprocess failed: {exc}")

    encoded_files = {
        path: base64.b64encode(content).decode("ascii")
        for path, content in files.items()
    }
    body = {
        "files": encoded_files,
        "metadata": {
            "byom_version": __version__,
            "n_files": len(files),
        },
    }
    return {
        "statusCode": 200,
        "headers": {"Content-Type": "application/json"},
        "body": body,
    }


def _error(status: int, message: str) -> dict:
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": {"error": message},
    }
