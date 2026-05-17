"""POST /requests — issues a presigned S3 PUT URL pair for client upload.

The client uploads sketch.stl and input.json directly to S3 via presigned
URLs (not through API Gateway), because STL files can exceed API Gateway's
10 MB payload limit.

Request body:
    {"species": "chinook", "life_stage": "adult"}    (used to validate
    species exists before issuing the URL; full input.json validation
    happens server-side at pipeline start)

Response (202 Accepted):
    {
        "request_id": "<uuid>",
        "stl_upload_url": "<presigned PUT URL, 15-min TTL>",
        "input_json_upload_url": "<presigned PUT URL, 15-min TTL>",
        "result_url": "/requests/<id>/result"
    }

The Router Lambda fires when the .stl upload completes — input.json MUST
already be present at that point, otherwise the pipeline fails fast.
"""
from __future__ import annotations


def lambda_handler(event: dict, context) -> dict:
    raise NotImplementedError("upload-url handler stub — see deploy/api/contract.yaml")
