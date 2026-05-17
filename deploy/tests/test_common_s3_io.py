"""Unit tests for deploy.handlers.common.s3_io.

Uses moto to mock S3. All tests are offline; nothing hits real AWS.
"""
from __future__ import annotations

import json
from pathlib import Path

import boto3
import pytest

from deploy.handlers.common import s3_io

moto = pytest.importorskip("moto")
mock_aws = moto.mock_aws


REGION = "us-west-2"
INPUT_BUCKET = "test-fishflow-inputs"
OUTPUT_BUCKET = "test-fishflow-outputs"
REQUEST_ID = "unit-test-001"


@pytest.fixture
def layout() -> s3_io.S3Layout:
    return s3_io.S3Layout(input_bucket=INPUT_BUCKET, output_bucket=OUTPUT_BUCKET)


@pytest.fixture
def staged_inputs(tmp_path: Path):
    """Yields a moto-mocked S3 with sketch.stl + input.json + _meta.json
    staged under inputs/<REQUEST_ID>/."""
    with mock_aws():
        s3 = boto3.client("s3", region_name=REGION)
        s3.create_bucket(
            Bucket=INPUT_BUCKET,
            CreateBucketConfiguration={"LocationConstraint": REGION},
        )
        s3.create_bucket(
            Bucket=OUTPUT_BUCKET,
            CreateBucketConfiguration={"LocationConstraint": REGION},
        )

        stl_bytes = b"solid stub\nendsolid stub\n"
        input_payload = {
            "user_parameters": {
                "water_depth_m": 1.0,
                "discharge_cms": 0.5,
                "slope_pct": 5.0,
                "biological_pool_count": 1,
            },
            "design_question": "test",
            "template": "vertical_slot",
            "species": "chinook",
            "life_stage": "adult",
        }
        meta_payload = {
            "carbon_intensity_gco2_per_kwh": 180,
            "zone": "US-NW-BPAT",
            "region": REGION,
        }
        s3.put_object(
            Bucket=INPUT_BUCKET,
            Key=f"inputs/{REQUEST_ID}/sketch.stl",
            Body=stl_bytes,
        )
        s3.put_object(
            Bucket=INPUT_BUCKET,
            Key=f"inputs/{REQUEST_ID}/input.json",
            Body=json.dumps(input_payload).encode("utf-8"),
        )
        s3.put_object(
            Bucket=INPUT_BUCKET,
            Key=f"inputs/{REQUEST_ID}/_meta.json",
            Body=json.dumps(meta_payload).encode("utf-8"),
        )
        yield s3


# -- key-builder tests -----------------------------------------------------

def test_input_keys_match_v1_layout(layout: s3_io.S3Layout) -> None:
    assert layout.input_stl_key("abc") == "inputs/abc/sketch.stl"
    assert layout.input_json_key("abc") == "inputs/abc/input.json"
    assert layout.input_meta_key("abc") == "inputs/abc/_meta.json"


def test_output_keys_match_durable_prefix(layout: s3_io.S3Layout) -> None:
    # aws.md §11.1 — assess.json lives under outputs/ (long-retention),
    # NOT under any case_dir prefix that lifecycle-ages out.
    assert layout.report_key("abc") == "outputs/abc/report.pdf"
    assert layout.assess_key("abc") == "outputs/abc/assess.json"
    assert layout.run_meta_key("abc") == "outputs/abc/_run_meta.json"
    assert layout.failed_marker_key("abc") == "outputs/abc/_failed"


def test_layout_from_env(monkeypatch) -> None:
    monkeypatch.setenv("INPUT_BUCKET", "in")
    monkeypatch.setenv("OUTPUT_BUCKET", "out")
    layout = s3_io.layout_from_env()
    assert layout.input_bucket == "in"
    assert layout.output_bucket == "out"


# -- download tests --------------------------------------------------------

def test_download_input_bundle_pulls_all_three(
    staged_inputs, layout: s3_io.S3Layout, tmp_path: Path
) -> None:
    result = s3_io.download_input_bundle(
        layout, REQUEST_ID, tmp_path, s3_client=staged_inputs
    )
    assert set(result) == {"stl", "input_json", "meta_json"}
    assert result["stl"].read_bytes().startswith(b"solid stub")
    assert json.loads(result["input_json"].read_text())["species"] == "chinook"


def test_download_input_bundle_raises_if_required_missing(
    staged_inputs, layout: s3_io.S3Layout, tmp_path: Path
) -> None:
    # Delete the STL — it's required, so download should raise.
    staged_inputs.delete_object(
        Bucket=INPUT_BUCKET, Key=f"inputs/{REQUEST_ID}/sketch.stl"
    )
    with pytest.raises(FileNotFoundError):
        s3_io.download_input_bundle(
            layout, REQUEST_ID, tmp_path, s3_client=staged_inputs
        )


def test_download_input_bundle_tolerates_missing_meta(
    staged_inputs, layout: s3_io.S3Layout, tmp_path: Path
) -> None:
    # _meta.json is optional — its absence should not raise.
    staged_inputs.delete_object(
        Bucket=INPUT_BUCKET, Key=f"inputs/{REQUEST_ID}/_meta.json"
    )
    result = s3_io.download_input_bundle(
        layout, REQUEST_ID, tmp_path, s3_client=staged_inputs
    )
    assert result["meta_json"] is None
    assert result["stl"].exists()
    assert result["input_json"].exists()


def test_load_input_meta_uses_mvp_defaults_when_absent(tmp_path: Path) -> None:
    defaults = s3_io.load_input_meta(None)
    assert defaults["zone"] == "US-NW-BPAT"
    assert defaults["region"] == "us-west-2"
    assert defaults["carbon_intensity_gco2_per_kwh"] == 180.0


def test_load_input_meta_parses_real_file(tmp_path: Path) -> None:
    meta = tmp_path / "_meta.json"
    meta.write_text(
        json.dumps({"carbon_intensity_gco2_per_kwh": 42.0, "zone": "X", "region": "Y"})
    )
    loaded = s3_io.load_input_meta(meta)
    assert loaded["zone"] == "X"
    assert loaded["carbon_intensity_gco2_per_kwh"] == 42.0


# -- upload tests ----------------------------------------------------------

def test_upload_outputs_writes_all_three(
    staged_inputs, layout: s3_io.S3Layout, tmp_path: Path
) -> None:
    report = tmp_path / "report.pdf"
    assess = tmp_path / "assess.json"
    run_meta = tmp_path / "_run_meta.json"
    report.write_bytes(b"%PDF-1.4 stub")
    assess.write_text(json.dumps({"verdict": {"verdict": "FISH_FRIENDLY"}}))
    run_meta.write_text(json.dumps({"total_run_seconds": 12.3}))

    keys = s3_io.upload_outputs(
        layout,
        REQUEST_ID,
        report_pdf=report,
        assess_json=assess,
        run_meta_json=run_meta,
        s3_client=staged_inputs,
    )

    assert keys == {
        "report.pdf": f"outputs/{REQUEST_ID}/report.pdf",
        "assess.json": f"outputs/{REQUEST_ID}/assess.json",
        "_run_meta.json": f"outputs/{REQUEST_ID}/_run_meta.json",
    }
    # Verify the bytes landed.
    obj = staged_inputs.get_object(
        Bucket=OUTPUT_BUCKET, Key=f"outputs/{REQUEST_ID}/report.pdf"
    )
    assert obj["Body"].read() == b"%PDF-1.4 stub"


def test_upload_outputs_raises_on_missing_local_file(
    staged_inputs, layout: s3_io.S3Layout, tmp_path: Path
) -> None:
    with pytest.raises(FileNotFoundError):
        s3_io.upload_outputs(
            layout,
            REQUEST_ID,
            report_pdf=tmp_path / "missing.pdf",
            assess_json=tmp_path / "missing.json",
            run_meta_json=tmp_path / "missing_meta.json",
            s3_client=staged_inputs,
        )


def test_upload_failure_marker_writes_structured_body(
    staged_inputs, layout: s3_io.S3Layout
) -> None:
    key = s3_io.upload_failure_marker(
        layout,
        REQUEST_ID,
        error_message="solver diverged",
        s3_client=staged_inputs,
    )
    assert key == f"outputs/{REQUEST_ID}/_failed"
    obj = staged_inputs.get_object(Bucket=OUTPUT_BUCKET, Key=key)
    body = json.loads(obj["Body"].read())
    assert body["error_message"] == "solver diverged"


# -- subtask 14: _status.json sidecar -----------------------------------

def _sample_steps() -> list[dict]:
    return [
        {"name": "translate", "status": "complete", "started_at": "2026-05-17T06:00:00Z", "completed_at": "2026-05-17T06:00:28Z", "duration_s": 28.0},
        {"name": "mesh",      "status": "complete", "started_at": "2026-05-17T06:00:28Z", "completed_at": "2026-05-17T06:00:53Z", "duration_s": 25.0},
        {"name": "solve",     "status": "running",  "started_at": "2026-05-17T06:00:53Z", "completed_at": None, "duration_s": None},
        {"name": "render",    "status": "pending",  "started_at": None, "completed_at": None, "duration_s": None},
        {"name": "assess",    "status": "pending",  "started_at": None, "completed_at": None, "duration_s": None},
        {"name": "report",    "status": "pending",  "started_at": None, "completed_at": None, "duration_s": None},
    ]


def test_status_key_is_outputs_prefix(layout: s3_io.S3Layout) -> None:
    assert layout.status_key("abc") == "outputs/abc/_status.json"


def test_write_status_round_trip(staged_inputs, layout: s3_io.S3Layout) -> None:
    steps = _sample_steps()
    ok = s3_io.write_status(
        layout, "rt-001",
        current_step="solve", step_index=2, step_count=6, steps=steps,
        s3_client=staged_inputs,
    )
    assert ok is True
    got = s3_io.read_status(layout, "rt-001", s3_client=staged_inputs)
    assert got is not None
    assert got["current_step"] == "solve"
    assert got["step_index"] == 2
    assert got["step_count"] == 6
    assert len(got["steps"]) == 6
    assert got["steps"][0]["name"] == "translate"
    assert got["steps"][2]["status"] == "running"


def test_read_status_returns_none_when_missing(
    staged_inputs, layout: s3_io.S3Layout
) -> None:
    assert s3_io.read_status(layout, "never-written", s3_client=staged_inputs) is None


def test_write_status_returns_false_on_s3_failure() -> None:
    """write_status is best-effort — must NOT raise on S3 errors; just
    return False so the pipeline keeps going."""
    from unittest.mock import MagicMock
    failing_client = MagicMock()
    failing_client.put_object.side_effect = RuntimeError("S3 down")
    ok = s3_io.write_status(
        s3_io.S3Layout(input_bucket="x", output_bucket="y"),
        "rid",
        current_step="solve", step_index=2, step_count=6, steps=_sample_steps(),
        s3_client=failing_client,
    )
    assert ok is False
