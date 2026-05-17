"""Unit tests for deploy.handlers.common.metrics.

Don't need moto here — assert directly on the put_metric_data call args
by mocking the boto client. CloudWatch dimensions are the load-bearing
thing to verify (aws.md §11.2).
"""
from __future__ import annotations

from unittest.mock import MagicMock

from deploy.handlers.common import metrics


def _tags(**overrides) -> metrics.RequestTags:
    defaults = dict(
        request_id="req-001",
        species="chinook",
        life_stage="adult",
        scaffold_state=False,
    )
    defaults.update(overrides)
    return metrics.RequestTags(**defaults)


def test_emit_wall_clock_carries_required_dimensions() -> None:
    cw = MagicMock()
    metrics.emit_wall_clock("solve", 30.5, _tags(), cw_client=cw)

    cw.put_metric_data.assert_called_once()
    kwargs = cw.put_metric_data.call_args.kwargs
    assert kwargs["Namespace"] == metrics.NAMESPACE
    md = kwargs["MetricData"]
    assert len(md) == 1
    point = md[0]
    assert point["MetricName"] == "WallClockSeconds"
    assert point["Value"] == 30.5
    assert point["Unit"] == "Seconds"
    dim_names = {d["Name"] for d in point["Dimensions"]}
    # aws.md §11.2 mandatory dimensions + the Step dimension
    assert dim_names == {"Species", "LifeStage", "ScaffoldState", "Step"}


def test_emit_wall_clock_scaffold_state_serialized_as_string() -> None:
    cw = MagicMock()
    metrics.emit_wall_clock("translate", 1.0, _tags(scaffold_state=True), cw_client=cw)
    point = cw.put_metric_data.call_args.kwargs["MetricData"][0]
    scaffold_dim = next(d for d in point["Dimensions"] if d["Name"] == "ScaffoldState")
    assert scaffold_dim["Value"] == "true"


def test_emit_llm_cost_carries_step_and_dimensions() -> None:
    cw = MagicMock()
    metrics.emit_llm_cost("assess", 0.05, _tags(), cw_client=cw)
    point = cw.put_metric_data.call_args.kwargs["MetricData"][0]
    assert point["MetricName"] == "LlmCostUsd"
    assert point["Value"] == 0.05
    dim_names = {d["Name"] for d in point["Dimensions"]}
    assert dim_names == {"Species", "LifeStage", "ScaffoldState", "Step"}


def test_emit_carbon_intensity_uses_region_dimension() -> None:
    cw = MagicMock()
    metrics.emit_carbon_intensity(180.0, "us-west-2", _tags(), cw_client=cw)
    point = cw.put_metric_data.call_args.kwargs["MetricData"][0]
    assert point["MetricName"] == "CarbonIntensityGramsPerKwh"
    assert point["Value"] == 180.0
    dim_names = {d["Name"] for d in point["Dimensions"]}
    # No Step dimension here; Region replaces it
    assert dim_names == {"Species", "LifeStage", "ScaffoldState", "Region"}


def test_emit_silently_swallows_cloudwatch_errors() -> None:
    cw = MagicMock()
    cw.put_metric_data.side_effect = RuntimeError("CW down")
    # Should not raise — the pipeline run.py spec says metrics failures
    # log but never fail the run.
    metrics.emit_wall_clock("solve", 30.0, _tags(), cw_client=cw)
