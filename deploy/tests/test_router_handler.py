"""Unit tests for deploy.handlers.router.handler.

Uses moto for S3 + unittest.mock for ECS (moto's ECS support varies; for
the Router's narrow needs — RunTask + failures shape — a MagicMock is
simpler than maintaining a moto-ecs fixture).
"""
from __future__ import annotations

import json
import os
from unittest.mock import MagicMock

import boto3
import pytest

from deploy.handlers.router import handler as router

moto = pytest.importorskip("moto")
mock_aws = moto.mock_aws


REGION = "us-west-2"
INPUT_BUCKET = "test-fishflow-inputs"


def _s3_event(bucket: str = INPUT_BUCKET, key: str = "inputs/test-001/sketch.stl") -> dict:
    return {
        "Records": [
            {
                "eventVersion": "2.1",
                "eventSource": "aws:s3",
                "awsRegion": REGION,
                "eventName": "ObjectCreated:Put",
                "s3": {
                    "bucket": {"name": bucket, "arn": f"arn:aws:s3:::{bucket}"},
                    "object": {"key": key, "size": 5084},
                },
            }
        ]
    }


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("AWS_REGION", REGION)
    monkeypatch.setenv("FISHFLOW_ECS_CLUSTER", "fishflow-dev-pipeline")
    monkeypatch.setenv("FISHFLOW_TASK_DEFINITION", "fishflow-dev-pipeline")
    monkeypatch.setenv("FISHFLOW_ECS_SUBNETS", "subnet-a,subnet-b,subnet-c,subnet-d")
    monkeypatch.setenv("FISHFLOW_ECS_SECURITY_GROUP", "sg-default")


@pytest.fixture
def staged_input(env):
    """Yields an S3 client with input.json pre-staged under inputs/test-001/."""
    with mock_aws():
        s3 = boto3.client("s3", region_name=REGION)
        s3.create_bucket(
            Bucket=INPUT_BUCKET,
            CreateBucketConfiguration={"LocationConstraint": REGION},
        )
        s3.put_object(
            Bucket=INPUT_BUCKET,
            Key="inputs/test-001/input.json",
            Body=json.dumps(
                {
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
            ).encode("utf-8"),
        )
        yield s3


def _ecs_mock(task_arn: str = "arn:aws:ecs:us-west-2:226996537797:task/cluster/abc") -> MagicMock:
    m = MagicMock()
    m.run_task.return_value = {
        "tasks": [{"taskArn": task_arn, "lastStatus": "PROVISIONING"}],
        "failures": [],
    }
    return m


# -- parse_request_id ------------------------------------------------------

def test_parse_request_id_happy_path() -> None:
    assert router._parse_request_id("inputs/smoke-router-01/sketch.stl") == "smoke-router-01"


def test_parse_request_id_unquotes_plus_encoded_keys() -> None:
    # S3 event keys arrive URL-encoded with `+` for spaces. The handler
    # unquotes_plus to recover the original.
    assert router._parse_request_id("inputs/req+with+spaces/sketch.stl") == "req with spaces"


def test_parse_request_id_returns_none_for_non_trigger_keys() -> None:
    for bad_key in [
        "inputs/req-001/input.json",       # not the trigger file
        "inputs/req-001/_meta.json",       # sidecar, not trigger
        "outputs/req-001/report.pdf",      # wrong prefix
        "inputs/req-001/extra/sketch.stl", # too deep
        "sketch.stl",                      # not under inputs/
        "",                                # empty
    ]:
        assert router._parse_request_id(bad_key) is None, f"{bad_key!r} should be ignored"


# -- happy path: full lambda_handler ---------------------------------------

def test_lambda_handler_happy_path_writes_meta_and_launches_task(
    staged_input,
) -> None:
    ecs = _ecs_mock("arn:aws:ecs:us-west-2:226996537797:task/cluster/launched-1")
    result = router.lambda_handler(
        _s3_event(), context=None, s3_client=staged_input, ecs_client=ecs
    )
    # 1. Response shape
    assert result["status"] == "launched"
    assert result["statusCode"] == 202
    assert result["requestId"] == "test-001"
    assert result["taskArn"].endswith("launched-1")

    # 2. _meta.json was written. With no live key (moto has no real
    # Secrets Manager + ElectricityMap), the SECONDARY stub tier fires
    # for BPAT (known zone) → 138 gCO₂/kWh from ZONE_BASELINES, not the
    # tertiary 180 hardcoded value. Carbon_data_stale stays False because
    # stub data is curated, not degraded (subtask 18).
    meta_obj = staged_input.get_object(
        Bucket=INPUT_BUCKET, Key="inputs/test-001/_meta.json"
    )
    meta = json.loads(meta_obj["Body"].read())
    assert meta["carbon_intensity_gco2_per_kwh"] == 138.0
    assert meta["carbon_data_stale"] is False
    assert meta["zone"] == "US-NW-BPAT"
    assert meta["region"] == "us-west-2"
    assert meta["species"] == "chinook"
    assert meta["life_stage"] == "adult"

    # 3. ecs.run_task called with right shape
    ecs.run_task.assert_called_once()
    kwargs = ecs.run_task.call_args.kwargs
    assert kwargs["cluster"] == "fishflow-dev-pipeline"
    assert kwargs["taskDefinition"] == "fishflow-dev-pipeline"
    assert kwargs["launchType"] == "FARGATE"
    awsvpc = kwargs["networkConfiguration"]["awsvpcConfiguration"]
    assert awsvpc["subnets"] == ["subnet-a", "subnet-b", "subnet-c", "subnet-d"]
    assert awsvpc["securityGroups"] == ["sg-default"]
    assert awsvpc["assignPublicIp"] == "ENABLED"
    overrides = kwargs["overrides"]["containerOverrides"][0]
    assert overrides["name"] == "pipeline"
    env_pairs = {e["name"]: e["value"] for e in overrides["environment"]}
    assert env_pairs == {"REQUEST_ID": "test-001"}


# -- missing input.json ----------------------------------------------------

def test_lambda_handler_missing_input_json_returns_error_without_launching(
    env,
) -> None:
    with mock_aws():
        s3 = boto3.client("s3", region_name=REGION)
        s3.create_bucket(
            Bucket=INPUT_BUCKET,
            CreateBucketConfiguration={"LocationConstraint": REGION},
        )
        # NOTE: deliberately no input.json staged.
        ecs = _ecs_mock()
        result = router.lambda_handler(
            _s3_event(), context=None, s3_client=s3, ecs_client=ecs
        )
        assert result["status"] == "error"
        assert result["statusCode"] == 400
        assert result["requestId"] == "test-001"
        assert "input.json" in result["error"]
        ecs.run_task.assert_not_called()


# -- malformed event -------------------------------------------------------

def test_lambda_handler_skips_records_without_bucket_or_key(env) -> None:
    ecs = _ecs_mock()
    result = router.lambda_handler(
        {"Records": [{"s3": {"object": {}}}]},  # no bucket name
        context=None,
        s3_client=MagicMock(),
        ecs_client=ecs,
    )
    assert result["status"] == "skipped"
    assert result["reason"] == "malformed_event"
    ecs.run_task.assert_not_called()


def test_lambda_handler_skips_non_trigger_keys(env, staged_input) -> None:
    # An input.json upload should NOT trigger a task launch.
    ecs = _ecs_mock()
    result = router.lambda_handler(
        _s3_event(key="inputs/test-001/input.json"),
        context=None,
        s3_client=staged_input,
        ecs_client=ecs,
    )
    assert result["status"] == "skipped"
    assert result["reason"] == "non_trigger_key"
    ecs.run_task.assert_not_called()


def test_lambda_handler_handles_empty_records_list(env) -> None:
    ecs = _ecs_mock()
    result = router.lambda_handler(
        {"Records": []}, context=None, s3_client=MagicMock(), ecs_client=ecs
    )
    assert result["status"] == "skipped"
    assert result["reason"] == "no_records"


# -- idempotency -----------------------------------------------------------

def test_lambda_handler_idempotent_retrigger_relaunches_task(staged_input) -> None:
    """A second sketch.stl upload for the same request_id re-launches the
    task. The new run overwrites prior outputs at the same prefix —
    intentional behavior for "user retried the submission" semantics."""
    ecs = _ecs_mock("arn:aws:ecs:us-west-2:226996537797:task/cluster/relaunched")
    # First invocation
    r1 = router.lambda_handler(
        _s3_event(), context=None, s3_client=staged_input, ecs_client=ecs
    )
    assert r1["status"] == "launched"
    # Second invocation (same key) — should still launch
    r2 = router.lambda_handler(
        _s3_event(), context=None, s3_client=staged_input, ecs_client=ecs
    )
    assert r2["status"] == "launched"
    assert ecs.run_task.call_count == 2


# -- ecs.run_task failure propagation --------------------------------------

def test_lambda_handler_propagates_ecs_failures(staged_input) -> None:
    ecs = MagicMock()
    ecs.run_task.return_value = {
        "tasks": [],
        "failures": [{"arn": "n/a", "reason": "RESOURCE:CPU", "detail": "out of capacity"}],
    }
    with pytest.raises(RuntimeError, match="failures"):
        router.lambda_handler(
            _s3_event(), context=None, s3_client=staged_input, ecs_client=ecs
        )


# -- subtask 16: live ElectricityMap + graceful fallback in _meta.json ----

def test_meta_json_has_live_carbon_block_on_success(
    monkeypatch, staged_input
) -> None:
    """When ElectricityMap responds, _meta.json carries the live values
    and `carbon_data_stale: False`. Mocks both client calls + the SM
    fetch to avoid any real HTTP/AWS in the unit test."""
    from deploy.handlers.router import electricitymap_client as emap
    live_intensity = emap.CarbonIntensityPoint(
        zone="US-NW-BPAT",
        carbon_intensity_gco2_per_kwh=143.7,
        datetime_iso="2026-05-17T09:00:00.000Z",
        is_estimated=False,
    )
    live_breakdown = emap.PowerBreakdown(
        zone="US-NW-BPAT",
        source_breakdown_pct={"hydro": 62.3, "wind": 18.5, "gas": 12.1},
        renewable_pct=80.8,
        fossil_free_pct=92.4,
        datetime_iso="2026-05-17T09:00:00.000Z",
        is_estimated=False,
    )
    monkeypatch.setattr(router, "_get_electricitymap_key", lambda sm_client=None: "fake-key")
    monkeypatch.setattr(emap, "latest_carbon_intensity",
                        lambda zone, *, api_key, timeout=5.0: live_intensity)
    monkeypatch.setattr(emap, "latest_power_breakdown",
                        lambda zone, *, api_key, timeout=5.0: live_breakdown)
    ecs = _ecs_mock()
    router.lambda_handler(_s3_event(), context=None, s3_client=staged_input, ecs_client=ecs)
    obj = staged_input.get_object(
        Bucket=INPUT_BUCKET, Key="inputs/test-001/_meta.json"
    )
    meta = json.loads(obj["Body"].read())
    assert meta["carbon_intensity_gco2_per_kwh"] == 143.7
    assert meta["zone"] == "US-NW-BPAT"
    assert meta["region"] == "us-west-2"
    assert meta["power_breakdown"] == {"hydro": 62.3, "wind": 18.5, "gas": 12.1}
    assert meta["renewable_pct"] == 80.8
    assert meta["fossil_free_pct"] == 92.4
    assert meta["carbon_data_datetime"] == "2026-05-17T09:00:00.000Z"
    assert meta["carbon_data_stale"] is False
    # Subtask 14's species/life_stage still present
    assert meta["species"] == "chinook"
    assert meta["life_stage"] == "adult"


def test_meta_json_falls_back_to_hardcoded_when_live_and_stub_both_fail(
    monkeypatch, staged_input
) -> None:
    """When BOTH live + stub raise (e.g., live HTTP 500 AND stub doesn't
    know the zone), the TERTIARY hardcoded fallback fires + carbon_data_stale: True.
    The Router STILL launches the Fargate task — pipeline correctness trumps
    carbon-data freshness."""
    from deploy.handlers.router import electricitymap_client as emap
    from deploy.handlers.router import electricitymap_stub

    def _raise(*args, **kwargs):
        raise emap.ElectricityMapError("simulated HTTP 500")

    monkeypatch.setattr(router, "_get_electricitymap_key", lambda sm_client=None: "fake-key")
    monkeypatch.setattr(emap, "latest_carbon_intensity", _raise)
    monkeypatch.setattr(emap, "latest_power_breakdown", _raise)
    # Empty out stub's ZONE_BASELINES so BPAT is also unknown → stub
    # rejects too → hardcoded tertiary fires.
    monkeypatch.setattr(electricitymap_stub, "ZONE_BASELINES", {})
    ecs = _ecs_mock()
    result = router.lambda_handler(
        _s3_event(), context=None, s3_client=staged_input, ecs_client=ecs
    )
    # Task STILL launched
    assert result["status"] == "launched"
    obj = staged_input.get_object(
        Bucket=INPUT_BUCKET, Key="inputs/test-001/_meta.json"
    )
    meta = json.loads(obj["Body"].read())
    # Fallback values per the hardcoded MVP defaults
    assert meta["carbon_intensity_gco2_per_kwh"] == 180
    assert meta["zone"] == "US-NW-BPAT"
    assert meta["region"] == "us-west-2"
    assert meta["power_breakdown"] is None
    assert meta["renewable_pct"] is None
    assert meta["fossil_free_pct"] is None
    assert meta["carbon_data_datetime"] is None
    assert meta["carbon_data_stale"] is True


def test_meta_json_falls_back_when_secrets_manager_raises(
    monkeypatch, staged_input
) -> None:
    """If the Router can't even fetch the API key (Secrets Manager
    error / IAM gap), still fall back through stub → hardcoded."""
    def _bad_key(sm_client=None):
        raise RuntimeError("ResourceNotFoundException")
    monkeypatch.setattr(router, "_get_electricitymap_key", _bad_key)
    ecs = _ecs_mock()
    result = router.lambda_handler(
        _s3_event(), context=None, s3_client=staged_input, ecs_client=ecs
    )
    assert result["status"] == "launched"
    obj = staged_input.get_object(
        Bucket=INPUT_BUCKET, Key="inputs/test-001/_meta.json"
    )
    meta = json.loads(obj["Body"].read())
    # Live failed (no key) → stub fires for BPAT → enriched values + NOT stale
    # (subtask 18 — stub provides realistic data, not a degraded marker)
    assert meta["carbon_data_stale"] is False
    assert meta["carbon_intensity_gco2_per_kwh"] == 138.0  # BPAT baseline
    assert meta["renewable_pct"] == 78.0


# -- subtask 18: three-tier fallback chain (live → stub → hardcoded) -----

def test_live_success_skips_stub(monkeypatch, staged_input) -> None:
    """When the live API returns valid non-sandbox data, the stub is
    never called. _meta.json carries the live values."""
    from deploy.handlers.router import electricitymap_client as emap
    from deploy.handlers.router import electricitymap_stub
    live_intensity = emap.CarbonIntensityPoint(
        zone="US-NW-BPAT",
        carbon_intensity_gco2_per_kwh=142.5,
        datetime_iso="2026-05-17T10:00:00Z",
        is_estimated=False,
    )
    live_breakdown = emap.PowerBreakdown(
        zone="US-NW-BPAT",
        source_breakdown_pct={"hydro": 80.0, "wind": 20.0},
        renewable_pct=100.0,
        fossil_free_pct=100.0,
        datetime_iso="2026-05-17T10:00:00Z",
        is_estimated=False,
    )
    monkeypatch.setattr(router, "_get_electricitymap_key", lambda sm_client=None: "real-key")
    monkeypatch.setattr(emap, "latest_carbon_intensity",
                        lambda zone, *, api_key, timeout=5.0: live_intensity)
    monkeypatch.setattr(emap, "latest_power_breakdown",
                        lambda zone, *, api_key, timeout=5.0: live_breakdown)
    stub_was_called = {"intensity": False, "breakdown": False}

    def _stub_intensity_should_not_fire(zone, **_):
        stub_was_called["intensity"] = True
        return live_intensity
    def _stub_breakdown_should_not_fire(zone, **_):
        stub_was_called["breakdown"] = True
        return live_breakdown
    monkeypatch.setattr(electricitymap_stub, "latest_carbon_intensity",
                        _stub_intensity_should_not_fire)
    monkeypatch.setattr(electricitymap_stub, "latest_power_breakdown",
                        _stub_breakdown_should_not_fire)

    ecs = _ecs_mock()
    router.lambda_handler(_s3_event(), context=None, s3_client=staged_input, ecs_client=ecs)
    obj = staged_input.get_object(Bucket=INPUT_BUCKET, Key="inputs/test-001/_meta.json")
    meta = json.loads(obj["Body"].read())
    assert meta["carbon_intensity_gco2_per_kwh"] == 142.5  # live value
    assert meta["renewable_pct"] == 100.0
    assert meta["carbon_data_stale"] is False
    # Stub never fired
    assert stub_was_called["intensity"] is False
    assert stub_was_called["breakdown"] is False


def test_sandbox_response_falls_through_to_stub(monkeypatch, staged_input) -> None:
    """Live API returns sandbox-mode data → client raises → stub fires
    with BPAT baseline → _meta.json shows curated stub values + carbon_data_stale: false."""
    from deploy.handlers.router import electricitymap_client as emap

    def _sandbox_raise(zone, **_):
        raise emap.ElectricityMapError(f"sandbox-mode response detected for zone {zone!r}")

    monkeypatch.setattr(router, "_get_electricitymap_key", lambda sm_client=None: "sandbox-key")
    monkeypatch.setattr(emap, "latest_carbon_intensity", _sandbox_raise)
    monkeypatch.setattr(emap, "latest_power_breakdown", _sandbox_raise)
    ecs = _ecs_mock()
    router.lambda_handler(_s3_event(), context=None, s3_client=staged_input, ecs_client=ecs)
    obj = staged_input.get_object(Bucket=INPUT_BUCKET, Key="inputs/test-001/_meta.json")
    meta = json.loads(obj["Body"].read())
    # Stub fires with BPAT baseline values
    assert meta["carbon_intensity_gco2_per_kwh"] == 138.0
    assert meta["zone"] == "US-NW-BPAT"
    assert meta["renewable_pct"] == 78.0
    assert meta["fossil_free_pct"] == 92.0
    assert meta["power_breakdown"]["hydro"] == 71.2
    # carbon_data_stale FALSE — stub data is curated, not degraded
    assert meta["carbon_data_stale"] is False


# Note: the "live+stub both fail → hardcoded fires" 3-tier traversal is
# covered by test_meta_json_falls_back_to_hardcoded_when_live_and_stub_both_fail
# above (updated post-subtask-18 to exercise the full chain).
