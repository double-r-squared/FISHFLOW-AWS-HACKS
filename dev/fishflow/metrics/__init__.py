"""Metric extraction from converged OpenFOAM cases.

Reads OpenFOAM field files (ASCII format) and computes summary statistics
for the Biology agent. Pure Python + numpy — no OpenFOAM utilities required
at extraction time, which keeps the agent lightweight enough to run in
Lambda later without the OpenFOAM container in scope.
"""

from fishflow.metrics.extractor import (
    CaseMetrics,
    FieldStats,
    extract_metrics,
    find_latest_time,
)

__all__ = ["CaseMetrics", "FieldStats", "extract_metrics", "find_latest_time"]
