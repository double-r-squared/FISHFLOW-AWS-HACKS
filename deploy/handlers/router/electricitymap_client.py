"""ElectricityMap API client — pure-stdlib HTTP for the Router Lambda.

Why this file lives under `deploy/handlers/router/` (instead of `deploy/scheduler/`):
SAM bundles each Lambda's CodeUri directory + its siblings. RouterFunction's
CodeUri is `../handlers/router/`, so dropping the client here gets it into
the Lambda bundle without adding a layer or restructuring CodeUri.

Why stdlib `urllib` (not `httpx`):
- `httpx` is in `dev/pyproject.toml` (subtask 03) but isn't on the Router
  Lambda's Python path (CodeUri bundle is just `router/`; no pip-install
  step). Adding it would mean a Lambda layer or a packaging-time
  pip-install — overkill for two tiny GET calls.
- `urllib` is in the Python 3.11 stdlib that comes with the Lambda runtime.
  Two methods, ~120 LOC total, no transitive deps.

Endpoints (verified empirically against the live API on 2026-05-17):
  GET https://api.electricitymap.org/v3/carbon-intensity/latest?zone=<zone>
  GET https://api.electricitymap.org/v3/power-breakdown/latest?zone=<zone>

Auth: header `auth-token: <api_key>`.

The free-tier key currently in `fishflow/electricitymap/api_key` returns
sandbox data (the response carries `"_disclaimer": "SANDBOX MODE..."` and
`"estimationMethod": "SANDBOX_MODE_DATA"`). The CLIENT doesn't care
sandbox-vs-live: it just propagates whatever the API returns.
"""
from __future__ import annotations

import json
import logging
import socket
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

logger = logging.getLogger(__name__)

BASE_URL = "https://api.electricitymap.org"


class ElectricityMapError(Exception):
    """Any HTTP / parse / timeout / missing-field failure from the API.

    Caller (the Router) catches this single class and falls back to the
    hardcoded carbon block + `carbon_data_stale: true`. Pipeline never
    hard-fails on a third-party API blip.
    """


@dataclass(frozen=True)
class CarbonIntensityPoint:
    zone: str
    carbon_intensity_gco2_per_kwh: float
    datetime_iso: str
    is_estimated: bool


@dataclass(frozen=True)
class PowerBreakdown:
    zone: str
    # Normalized to percentages summing to ~100 (each source's share of
    # the zone's *consumption* — not production, since we care about
    # what the Fargate workload actually pulls from the grid).
    source_breakdown_pct: dict[str, float]
    renewable_pct: float | None
    fossil_free_pct: float | None
    datetime_iso: str
    is_estimated: bool


def _check_sandbox_mode(data: dict, zone: str) -> None:
    """Raise ElectricityMapError if the API returned SANDBOX-MODE test data
    (subtask 18). The free-tier key returns realistic shape but wrong
    values; we want the Router to fall through to the regional-baseline
    stub so the demo shows realistic numbers.

    Signal markers (set by ElectricityMap on sandbox responses):
      - `_disclaimer` key present (with the "SANDBOX MODE" string)
      - `estimationMethod == "SANDBOX_MODE_DATA"`
    """
    if data.get("_disclaimer") or data.get("estimationMethod") == "SANDBOX_MODE_DATA":
        raise ElectricityMapError(
            f"sandbox-mode response detected for zone {zone!r}"
        )


def _request(path: str, *, api_key: str, timeout: float) -> dict:
    """One GET, all failures normalized to ElectricityMapError.

    Wraps urllib's six distinct exception classes (HTTPError, URLError,
    timeout, socket.gaierror, etc.) into a single class the caller
    branches on once.
    """
    url = BASE_URL + path
    req = urllib.request.Request(url, headers={"auth-token": api_key})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200)
            if status >= 400:
                raise ElectricityMapError(f"HTTP {status}")
            body = resp.read()
    except urllib.error.HTTPError as e:
        raise ElectricityMapError(f"HTTP {e.code}: {e.reason}") from e
    except urllib.error.URLError as e:
        raise ElectricityMapError(f"URLError: {e.reason}") from e
    except (socket.timeout, TimeoutError) as e:
        raise ElectricityMapError("timeout") from e
    except Exception as e:
        raise ElectricityMapError(f"unexpected: {type(e).__name__}: {e}") from e
    try:
        return json.loads(body)
    except json.JSONDecodeError as e:
        raise ElectricityMapError(f"bad JSON: {e}") from e


def latest_carbon_intensity(
    zone: str, *, api_key: str, timeout: float = 5.0
) -> CarbonIntensityPoint:
    """GET /v3/carbon-intensity/latest?zone={zone}.

    Returns a dataclass with the four fields the Router writes into
    `_meta.json`. Raises ElectricityMapError on any failure.
    """
    path = f"/v3/carbon-intensity/latest?zone={urllib.parse.quote(zone)}"
    data = _request(path, api_key=api_key, timeout=timeout)
    _check_sandbox_mode(data, zone)
    try:
        return CarbonIntensityPoint(
            zone=data["zone"],
            carbon_intensity_gco2_per_kwh=float(data["carbonIntensity"]),
            datetime_iso=data["datetime"],
            is_estimated=bool(data.get("isEstimated", False)),
        )
    except (KeyError, TypeError, ValueError) as e:
        raise ElectricityMapError(f"missing/bad field: {e}") from e


def latest_power_breakdown(
    zone: str, *, api_key: str, timeout: float = 5.0
) -> PowerBreakdown:
    """GET /v3/power-breakdown/latest?zone={zone}.

    Source breakdown is normalized from `powerConsumptionBreakdown` (MW
    per source) to percentages. Null entries and negative-or-zero sources
    are dropped; remaining MW values are divided by their sum × 100.
    """
    path = f"/v3/power-breakdown/latest?zone={urllib.parse.quote(zone)}"
    data = _request(path, api_key=api_key, timeout=timeout)
    _check_sandbox_mode(data, zone)
    try:
        raw_mw = data.get("powerConsumptionBreakdown") or {}
        positive_mw = {
            source: float(value)
            for source, value in raw_mw.items()
            if isinstance(value, (int, float)) and value > 0
        }
        total = sum(positive_mw.values())
        breakdown_pct = (
            {source: round(mw / total * 100, 2) for source, mw in positive_mw.items()}
            if total > 0
            else {}
        )
        return PowerBreakdown(
            zone=data["zone"],
            source_breakdown_pct=breakdown_pct,
            renewable_pct=(
                float(data["renewablePercentage"])
                if data.get("renewablePercentage") is not None
                else None
            ),
            fossil_free_pct=(
                float(data["fossilFreePercentage"])
                if data.get("fossilFreePercentage") is not None
                else None
            ),
            datetime_iso=data["datetime"],
            is_estimated=bool(data.get("isEstimated", False)),
        )
    except (KeyError, TypeError, ValueError) as e:
        raise ElectricityMapError(f"missing/bad field: {e}") from e
