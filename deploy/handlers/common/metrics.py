"""CloudWatch custom-metric emission.

aws.md §6 + §11.2: every per-request metric MUST carry `species`,
`life_stage`, and `scaffold_state` dimensions so cost dashboards can
split audited-vs-scaffold spend.

Failure to emit a metric is logged but NEVER fails the pipeline run —
the user-facing artifact (report.pdf + assess.json) is what matters.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Literal

import boto3

logger = logging.getLogger(__name__)

NAMESPACE = "FishFlow/PipelineStep"

Step = Literal["translate", "mesh", "solve", "render", "assess", "report"]


@dataclass(frozen=True)
class RequestTags:
    request_id: str
    species: str
    life_stage: str
    scaffold_state: bool


def _base_dimensions(tags: RequestTags) -> list[dict[str, str]]:
    return [
        {"Name": "Species", "Value": tags.species},
        {"Name": "LifeStage", "Value": tags.life_stage},
        {"Name": "ScaffoldState", "Value": "true" if tags.scaffold_state else "false"},
    ]


def _emit(metrics: list[dict], *, cw_client: Any = None) -> None:
    import os
    cw = cw_client or boto3.client(
        "cloudwatch",
        region_name=os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION"),
    )
    try:
        cw.put_metric_data(Namespace=NAMESPACE, MetricData=metrics)
    except Exception as exc:
        logger.warning("CloudWatch put_metric_data failed: %s", exc)


def emit_wall_clock(
    step: Step,
    wall_clock_seconds: float,
    tags: RequestTags,
    *,
    cw_client: Any = None,
) -> None:
    dimensions = _base_dimensions(tags) + [{"Name": "Step", "Value": step}]
    _emit(
        [
            {
                "MetricName": "WallClockSeconds",
                "Dimensions": dimensions,
                "Value": float(wall_clock_seconds),
                "Unit": "Seconds",
            }
        ],
        cw_client=cw_client,
    )


def emit_llm_cost(
    step: Step,
    usd: float,
    tags: RequestTags,
    *,
    cw_client: Any = None,
) -> None:
    dimensions = _base_dimensions(tags) + [{"Name": "Step", "Value": step}]
    _emit(
        [
            {
                "MetricName": "LlmCostUsd",
                "Dimensions": dimensions,
                "Value": float(usd),
                "Unit": "None",
            }
        ],
        cw_client=cw_client,
    )


def emit_carbon_intensity(
    g_co2_per_kwh: float,
    region: str,
    tags: RequestTags,
    *,
    cw_client: Any = None,
) -> None:
    dimensions = _base_dimensions(tags) + [{"Name": "Region", "Value": region}]
    _emit(
        [
            {
                "MetricName": "CarbonIntensityGramsPerKwh",
                "Dimensions": dimensions,
                "Value": float(g_co2_per_kwh),
                "Unit": "None",
            }
        ],
        cw_client=cw_client,
    )
