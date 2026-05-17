"""Unit tests for deploy.handlers.api.result (GET /requests/{id}/result)."""
from __future__ import annotations

import json
import uuid
from urllib.parse import urlparse

import boto3
import pytest

from deploy.handlers.api import result

moto = pytest.importorskip("moto")
mock_aws = moto.mock_aws

REGION = "us-west-2"
INPUT_BUCKET = "test-fishflow-inputs"
OUTPUT_BUCKET = "test-fishflow-outputs"


def _event(request_id: str) -> dict:
    return {
        "version": "2.0",
        "routeKey": "GET /requests/{request_id}/result",
        "rawPath": f"/requests/{request_id}/result",
        "pathParameters": {"request_id": request_id},
        "requestContext": {"http": {"method": "GET", "path": f"/requests/{request_id}/result"}},
    }


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("AWS_REGION", REGION)
    monkeypatch.setenv("INPUT_BUCKET", INPUT_BUCKET)
    monkeypatch.setenv("OUTPUT_BUCKET", OUTPUT_BUCKET)


@pytest.fixture
def s3_buckets(env):
    with mock_aws():
        s3 = boto3.client("s3", region_name=REGION)
        for b in (INPUT_BUCKET, OUTPUT_BUCKET):
            s3.create_bucket(
                Bucket=b, CreateBucketConfiguration={"LocationConstraint": REGION}
            )
        yield s3


def _stage_inputs(s3, request_id: str) -> None:
    s3.put_object(
        Bucket=INPUT_BUCKET,
        Key=f"inputs/{request_id}/input.json",
        Body=b'{"species":"chinook","life_stage":"adult"}',
    )


def _stage_outputs(
    s3,
    request_id: str,
    *,
    assess_data: dict | None = None,
    run_meta: dict | None = None,
) -> None:
    s3.put_object(
        Bucket=OUTPUT_BUCKET,
        Key=f"outputs/{request_id}/report.pdf",
        Body=b"%PDF-1.4 stub",
    )
    s3.put_object(
        Bucket=OUTPUT_BUCKET,
        Key=f"outputs/{request_id}/assess.json",
        Body=json.dumps(assess_data or _default_assess()).encode("utf-8"),
    )
    s3.put_object(
        Bucket=OUTPUT_BUCKET,
        Key=f"outputs/{request_id}/_run_meta.json",
        Body=json.dumps(run_meta or _default_run_meta()).encode("utf-8"),
    )


def _default_assess() -> dict:
    return {
        "scaffold_state": None,
        "verdict": {
            "verdict": "not_fish_friendly",
            "confidence": 0.3,
            "screening_only": True,
            "drivers": [
                {
                    "threshold_name": "pocket_count_minimum",
                    "status": "passed",
                    "location_hint": "(*threshold provisional, pending source review)",
                },
                {
                    "threshold_name": "outlet_attraction",
                    "status": "failed",
                    "location_hint": "Outlet patch 'outlet' fails: 1.79 < 2.40 m/s",
                },
            ],
        },
    }


def _default_run_meta() -> dict:
    return {
        "request_id": "stub",
        "region": "us-west-2",
        "zone": "US-NW-BPAT",
        "carbon_intensity_gco2_per_kwh": 180,
        "total_run_seconds": 120.6,
    }


# -- subtask 18: zone field on 200 RequestResult -------------------------

def test_result_200_includes_zone_from_run_meta(s3_buckets) -> None:
    """When _run_meta.json has `zone`, the 200 response includes it
    at top-level so the FE carbon card reads result.zone directly."""
    rid = _rid()
    _stage_outputs(s3_buckets, rid)  # uses _default_run_meta which has zone
    resp = result.lambda_handler(_event(rid), context=None, s3_client=s3_buckets)
    body = json.loads(resp["body"])
    assert body["zone"] == "US-NW-BPAT"


def test_result_200_zone_null_when_run_meta_missing_zone(s3_buckets) -> None:
    """Pre-subtask-18 _run_meta.json may not have `zone`. The 200
    response includes `zone: null` rather than omitting the field."""
    rid = _rid()
    run_meta = _default_run_meta()
    run_meta.pop("zone")  # simulate pre-subtask-18 _run_meta shape
    _stage_outputs(s3_buckets, rid, run_meta=run_meta)
    resp = result.lambda_handler(_event(rid), context=None, s3_client=s3_buckets)
    body = json.loads(resp["body"])
    assert "zone" in body
    assert body["zone"] is None


def _rid() -> str:
    return str(uuid.uuid4())


# -- happy path: 200 with full RequestResult -------------------------------

def test_result_200_when_all_outputs_present(s3_buckets) -> None:
    rid = _rid()
    _stage_outputs(s3_buckets, rid)
    resp = result.lambda_handler(_event(rid), context=None, s3_client=s3_buckets)
    assert resp["statusCode"] == 200
    body = json.loads(resp["body"])
    assert body["request_id"] == rid
    # verdict label upper-cased per contract enum
    assert body["verdict"] == "NOT_FISH_FRIENDLY"
    assert body["confidence"] == 0.3
    assert body["scaffold_state"] is None
    assert len(body["drivers"]) == 2
    # presigned GET URLs against the output bucket
    for url_key in ("report_url", "assess_url"):
        url = body[url_key]
        assert urlparse(url).scheme in ("http", "https")
        assert OUTPUT_BUCKET in url
    assert body["region"] == "us-west-2"
    assert body["carbon_intensity_g_co2_per_kwh"] == 180
    assert body["run_seconds"] == 120.6


def test_result_preserves_provisional_marker_in_location_hint(s3_buckets) -> None:
    """HANDOFF.md §6: asterisks in location_hint are the surfacing
    convention for `_provisional`. Must pass through verbatim."""
    rid = _rid()
    _stage_outputs(s3_buckets, rid)
    resp = result.lambda_handler(_event(rid), context=None, s3_client=s3_buckets)
    body = json.loads(resp["body"])
    prov_driver = next(d for d in body["drivers"] if d["rule"] == "pocket_count_minimum")
    # Asterisk preserved verbatim
    assert "(*threshold provisional" in prov_driver["location_hint"]
    # Plus the structured boolean
    assert prov_driver["_provisional"] is True
    # Non-provisional driver: no boolean flag set
    other = next(d for d in body["drivers"] if d["rule"] == "outlet_attraction")
    assert other["_provisional"] is False


def test_result_propagates_scaffold_state_when_true(s3_buckets) -> None:
    rid = _rid()
    assess = _default_assess()
    assess["scaffold_state"] = True
    _stage_outputs(s3_buckets, rid, assess_data=assess)
    resp = result.lambda_handler(_event(rid), context=None, s3_client=s3_buckets)
    body = json.loads(resp["body"])
    assert body["scaffold_state"] is True


# -- 409: still running -----------------------------------------------------

def test_result_409_when_inputs_present_outputs_missing(s3_buckets) -> None:
    rid = _rid()
    _stage_inputs(s3_buckets, rid)
    # No outputs staged.
    resp = result.lambda_handler(_event(rid), context=None, s3_client=s3_buckets)
    assert resp["statusCode"] == 409
    body = json.loads(resp["body"])
    assert body["error_code"] == "PIPELINE_RUNNING"
    # Subtask 14: progress + carbon blocks are present in 409 (both
    # null here because neither _status.json nor _meta.json were staged).
    assert body["progress"] is None
    assert body["carbon"] is None


# -- subtask 14: 409 enrichment with progress + carbon -----------------

def _stage_status(s3, rid: str, *, current_step="solve", step_index=2) -> None:
    steps = [
        {"name": "translate", "status": "complete", "started_at": "2026-05-17T06:00:00Z", "completed_at": "2026-05-17T06:00:28Z", "duration_s": 28.0},
        {"name": "mesh",      "status": "complete", "started_at": "2026-05-17T06:00:28Z", "completed_at": "2026-05-17T06:00:53Z", "duration_s": 25.0},
        {"name": "solve",     "status": "running",  "started_at": "2026-05-17T06:00:53Z", "completed_at": None, "duration_s": None},
        {"name": "render",    "status": "pending",  "started_at": None, "completed_at": None, "duration_s": None},
        {"name": "assess",    "status": "pending",  "started_at": None, "completed_at": None, "duration_s": None},
        {"name": "report",    "status": "pending",  "started_at": None, "completed_at": None, "duration_s": None},
    ]
    s3.put_object(
        Bucket=OUTPUT_BUCKET,
        Key=f"outputs/{rid}/_status.json",
        Body=json.dumps({
            "current_step": current_step,
            "step_index": step_index,
            "step_count": 6,
            "steps": steps,
        }).encode("utf-8"),
    )


def _stage_meta(s3, rid: str, *, carbon_intensity=180) -> None:
    s3.put_object(
        Bucket=INPUT_BUCKET,
        Key=f"inputs/{rid}/_meta.json",
        Body=json.dumps({
            "carbon_intensity_gco2_per_kwh": carbon_intensity,
            "zone": "US-NW-BPAT",
            "region": "us-west-2",
            "species": "chinook",
            "life_stage": "adult",
        }).encode("utf-8"),
    )


def test_result_409_includes_progress_when_status_present(s3_buckets) -> None:
    rid = _rid()
    _stage_inputs(s3_buckets, rid)
    _stage_status(s3_buckets, rid, current_step="solve", step_index=2)
    resp = result.lambda_handler(_event(rid), context=None, s3_client=s3_buckets)
    assert resp["statusCode"] == 409
    body = json.loads(resp["body"])
    prog = body["progress"]
    assert prog is not None
    assert prog["current_step"] == "solve"
    assert prog["step_index"] == 2
    assert prog["step_count"] == 6
    assert len(prog["steps"]) == 6
    assert prog["steps"][2]["status"] == "running"


def test_result_409_includes_carbon_when_meta_present(s3_buckets) -> None:
    rid = _rid()
    _stage_inputs(s3_buckets, rid)
    _stage_meta(s3_buckets, rid, carbon_intensity=180)
    resp = result.lambda_handler(_event(rid), context=None, s3_client=s3_buckets)
    body = json.loads(resp["body"])
    carbon = body["carbon"]
    assert carbon is not None
    # Router-populated fields pass through verbatim
    assert carbon["region"] == "us-west-2"
    assert carbon["zone"] == "US-NW-BPAT"
    assert carbon["carbon_intensity_gco2_per_kwh"] == 180
    # Subtask 16's-to-be-filled fields default sensibly today
    assert carbon["carbon_data_stale"] is True  # hardcoded → stale
    assert carbon["power_breakdown"] is None
    assert carbon["renewable_pct"] is None
    assert carbon["fossil_free_pct"] is None
    assert carbon["carbon_data_datetime"] is None


def test_result_409_with_both_blocks_present(s3_buckets) -> None:
    rid = _rid()
    _stage_inputs(s3_buckets, rid)
    _stage_status(s3_buckets, rid, current_step="render", step_index=3)
    _stage_meta(s3_buckets, rid)
    resp = result.lambda_handler(_event(rid), context=None, s3_client=s3_buckets)
    body = json.loads(resp["body"])
    assert body["error_code"] == "PIPELINE_RUNNING"
    assert body["progress"]["current_step"] == "render"
    assert body["carbon"]["zone"] == "US-NW-BPAT"


def test_result_409_carbon_uses_defaults_when_meta_partial(s3_buckets) -> None:
    """Router writes minimal _meta.json; carbon block fills missing fields with defaults."""
    rid = _rid()
    _stage_inputs(s3_buckets, rid)
    s3_buckets.put_object(
        Bucket=INPUT_BUCKET,
        Key=f"inputs/{rid}/_meta.json",
        Body=json.dumps({  # Only Router-populated fields
            "carbon_intensity_gco2_per_kwh": 180,
            "zone": "US-NW-BPAT",
            "region": "us-west-2",
        }).encode("utf-8"),
    )
    resp = result.lambda_handler(_event(rid), context=None, s3_client=s3_buckets)
    body = json.loads(resp["body"])
    carbon = body["carbon"]
    # Present fields pass through; missing fields use defaults
    assert carbon["carbon_intensity_gco2_per_kwh"] == 180
    assert carbon["carbon_data_stale"] is True
    assert carbon["power_breakdown"] is None


# -- 404: unknown -----------------------------------------------------------

def test_result_404_when_no_inputs_no_outputs(s3_buckets) -> None:
    rid = _rid()
    # Nothing staged anywhere.
    resp = result.lambda_handler(_event(rid), context=None, s3_client=s3_buckets)
    assert resp["statusCode"] == 404
    body = json.loads(resp["body"])
    assert body["error_code"] == "REQUEST_NOT_FOUND"


# -- 500: pipeline failed ---------------------------------------------------

def test_result_500_when_failed_marker_present(s3_buckets) -> None:
    rid = _rid()
    _stage_inputs(s3_buckets, rid)
    s3_buckets.put_object(
        Bucket=OUTPUT_BUCKET,
        Key=f"outputs/{rid}/_failed",
        Body=json.dumps({"error_message": "smoke_test.sh exited 1"}).encode("utf-8"),
    )
    resp = result.lambda_handler(_event(rid), context=None, s3_client=s3_buckets)
    assert resp["statusCode"] == 500
    body = json.loads(resp["body"])
    assert body["error_code"] == "PIPELINE_FAILED"
    assert body["message"] == "smoke_test.sh exited 1"


def test_result_500_when_failed_marker_present_takes_precedence(s3_buckets) -> None:
    """Even if all three outputs happen to coexist with a _failed marker
    (e.g., partial output from a previous run + a fresh failure), _failed
    takes precedence — the most recent state was a failure."""
    rid = _rid()
    _stage_outputs(s3_buckets, rid)  # full success outputs
    s3_buckets.put_object(
        Bucket=OUTPUT_BUCKET,
        Key=f"outputs/{rid}/_failed",
        Body=json.dumps({"error_message": "retroactive failure"}).encode("utf-8"),
    )
    resp = result.lambda_handler(_event(rid), context=None, s3_client=s3_buckets)
    assert resp["statusCode"] == 500


# -- 400: bad request_id ----------------------------------------------------

def test_result_400_on_non_uuid_request_id(s3_buckets) -> None:
    resp = result.lambda_handler(
        _event("not-a-uuid"), context=None, s3_client=s3_buckets
    )
    assert resp["statusCode"] == 400
    body = json.loads(resp["body"])
    assert body["error_code"] == "INVALID_REQUEST_ID"


def test_result_400_on_missing_path_param(s3_buckets) -> None:
    bad_event = {"version": "2.0", "pathParameters": {}}
    resp = result.lambda_handler(bad_event, context=None, s3_client=s3_buckets)
    assert resp["statusCode"] == 400


# -- partial output (some files missing) treated as 409 --------------------

def test_result_409_when_only_some_outputs_present(s3_buckets) -> None:
    """If report.pdf landed but assess.json hasn't yet (Fargate task
    mid-upload), treat as still-running, not as 200 with partial data."""
    rid = _rid()
    _stage_inputs(s3_buckets, rid)
    s3_buckets.put_object(
        Bucket=OUTPUT_BUCKET, Key=f"outputs/{rid}/report.pdf", Body=b"%PDF"
    )
    # assess.json + _run_meta.json deliberately missing.
    resp = result.lambda_handler(_event(rid), context=None, s3_client=s3_buckets)
    assert resp["statusCode"] == 409


# -- CORS header preservation ---------------------------------------------

def test_result_includes_cors_header(s3_buckets) -> None:
    rid = _rid()
    _stage_outputs(s3_buckets, rid)
    resp = result.lambda_handler(_event(rid), context=None, s3_client=s3_buckets)
    assert resp["headers"]["access-control-allow-origin"] == "*"
