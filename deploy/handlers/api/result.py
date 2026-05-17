"""GET /requests/{request_id}/result — verdict + presigned report URL.

Returns 200 once the Fargate task has uploaded report.pdf + assess.json to
s3://<outputs>/<request_id>/. Returns 409 if the pipeline is still running
(client should poll). Returns 5xx on pipeline failure.

aws.md §11.4: 200 for ALL three verdict states (FISH_FRIENDLY / MARGINAL /
NOT_FISH_FRIENDLY). Do not collapse MARGINAL into a 4xx.

Implementation: HEAD s3://<outputs>/<request_id>/report.pdf —
  - present + assess.json present → 200 + parse assess.json verdict + presign URL
  - report.pdf absent + _run_meta.json present but no _failed marker → 409 (still running)
  - _failed marker present → 5xx with the failure message
  - neither → 404 (unknown request_id)
"""
from __future__ import annotations


def lambda_handler(event: dict, context) -> dict:
    raise NotImplementedError("result handler stub — see deploy/api/contract.yaml")
