"""CloudWatch custom-metric emission.

aws.md §6 specifies the metric surface. aws.md §11.2 requires every per-
request metric to carry `species`, `life_stage`, and `scaffold_state`
dimensions so cost dashboards can split audited-vs-scaffold spend.

Called from inside the Fargate pipeline container per step.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

NAMESPACE = "FishFlow/PipelineStep"

Step = Literal["translate", "mesh", "solve", "render", "assess", "report"]


@dataclass(frozen=True)
class RequestTags:
    """Per-request tagging surface — every metric MUST carry these.

    `scaffold_state` is derived from thresholds.json at request-resolve time;
    cost dashboards split traffic by it (aws.md §11.2).
    """

    request_id: str
    species: str
    life_stage: str
    scaffold_state: bool


def emit_wall_clock(step: Step, wall_clock_seconds: float, tags: RequestTags) -> None:
    """Emit per-step wall-clock to CloudWatch with the audit-required dimensions.

    Stub — real implementation calls cloudwatch.put_metric_data. Wired as a
    typed surface so the pipeline entrypoint compiles against the contract
    from day one.
    """
    raise NotImplementedError("Wire to boto3 cloudwatch client during first deploy")


def emit_llm_cost(step: Step, usd: float, tags: RequestTags) -> None:
    raise NotImplementedError


def emit_carbon_intensity(g_co2_per_kwh: float, region: str, tags: RequestTags) -> None:
    """Carbon reading at submit time. Same dimensions so cost + carbon
    dashboards align."""
    raise NotImplementedError
