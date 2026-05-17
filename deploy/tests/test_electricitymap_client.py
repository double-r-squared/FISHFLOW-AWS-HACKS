"""Unit tests for deploy.handlers.router.electricitymap_client.

Mocks urllib.request.urlopen with a context-managed fake response. All
failures get normalized to ElectricityMapError — the Router catches one
class.
"""
from __future__ import annotations

import json
import socket
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError, URLError

import pytest

from deploy.handlers.router import electricitymap_client as emap


def _fake_response(body: dict, status: int = 200) -> MagicMock:
    """Build a context-manager-compatible mock for urllib.request.urlopen."""
    resp = MagicMock()
    resp.status = status
    resp.read.return_value = json.dumps(body).encode("utf-8")
    resp.__enter__ = lambda s: s
    resp.__exit__ = lambda *args: False
    return resp


def _carbon_payload(**overrides) -> dict:
    base = {
        "zone": "US-NW-BPAT",
        "carbonIntensity": 30,
        "datetime": "2026-05-17T09:00:00.000Z",
        "isEstimated": True,
    }
    base.update(overrides)
    return base


def _breakdown_payload(**overrides) -> dict:
    base = {
        "zone": "US-NW-BPAT",
        "datetime": "2026-05-17T09:00:00.000Z",
        "powerConsumptionBreakdown": {
            "hydro": 4111, "wind": 952, "nuclear": 423,
            "coal": 50, "biomass": 33, "gas": 23, "oil": 6,
            "geothermal": 0, "solar": 0, "unknown": 38,
        },
        "renewablePercentage": 77,
        "fossilFreePercentage": 98,
        "isEstimated": True,
    }
    base.update(overrides)
    return base


# -- happy paths ------------------------------------------------------------

def test_latest_carbon_intensity_happy_path() -> None:
    with patch("urllib.request.urlopen", return_value=_fake_response(_carbon_payload())):
        point = emap.latest_carbon_intensity("US-NW-BPAT", api_key="k", timeout=2.0)
    assert point.zone == "US-NW-BPAT"
    assert point.carbon_intensity_gco2_per_kwh == 30.0
    assert point.datetime_iso == "2026-05-17T09:00:00.000Z"
    assert point.is_estimated is True


def test_latest_power_breakdown_normalizes_mw_to_percentages() -> None:
    """Per-source values come back as MW from ElectricityMap; the client
    normalizes to percentages (sum ≈ 100, sources with 0/null dropped)."""
    with patch("urllib.request.urlopen", return_value=_fake_response(_breakdown_payload())):
        breakdown = emap.latest_power_breakdown("US-NW-BPAT", api_key="k", timeout=2.0)
    # Total MW = 4111+952+423+50+33+23+6+38 = 5636 (drops 0-valued sources)
    assert "hydro" in breakdown.source_breakdown_pct
    assert breakdown.source_breakdown_pct["hydro"] == round(4111 / 5636 * 100, 2)
    # 0-valued sources dropped
    assert "solar" not in breakdown.source_breakdown_pct
    assert "geothermal" not in breakdown.source_breakdown_pct
    # Sum is ~100 (within rounding tolerance)
    assert abs(sum(breakdown.source_breakdown_pct.values()) - 100) < 0.5
    # Pre-aggregated fields pass through directly
    assert breakdown.renewable_pct == 77.0
    assert breakdown.fossil_free_pct == 98.0


def test_latest_power_breakdown_handles_null_percentages() -> None:
    """ElectricityMap can return null for renewable/fossil-free in some
    zones — propagate as None, don't crash."""
    payload = _breakdown_payload(renewablePercentage=None, fossilFreePercentage=None)
    with patch("urllib.request.urlopen", return_value=_fake_response(payload)):
        breakdown = emap.latest_power_breakdown("US-NW-BPAT", api_key="k")
    assert breakdown.renewable_pct is None
    assert breakdown.fossil_free_pct is None


def test_latest_power_breakdown_empty_breakdown_returns_empty_dict() -> None:
    """If all MW values are null/zero, return empty dict (don't divide by 0)."""
    payload = _breakdown_payload(powerConsumptionBreakdown={"hydro": None, "gas": 0})
    with patch("urllib.request.urlopen", return_value=_fake_response(payload)):
        breakdown = emap.latest_power_breakdown("US-NW-BPAT", api_key="k")
    assert breakdown.source_breakdown_pct == {}


# -- failure paths --------------------------------------------------------

def test_http_error_raises_electricitymap_error() -> None:
    """4xx / 5xx surface as ElectricityMapError so Router catches one class."""
    fake_err = HTTPError("https://x", 500, "Internal Server Error", {}, None)
    with patch("urllib.request.urlopen", side_effect=fake_err):
        with pytest.raises(emap.ElectricityMapError, match="HTTP 500"):
            emap.latest_carbon_intensity("US-NW-BPAT", api_key="k")


def test_url_error_raises_electricitymap_error() -> None:
    with patch("urllib.request.urlopen", side_effect=URLError("DNS lookup failed")):
        with pytest.raises(emap.ElectricityMapError, match="URLError"):
            emap.latest_carbon_intensity("US-NW-BPAT", api_key="k")


def test_timeout_raises_electricitymap_error() -> None:
    with patch("urllib.request.urlopen", side_effect=socket.timeout()):
        with pytest.raises(emap.ElectricityMapError, match="timeout"):
            emap.latest_carbon_intensity("US-NW-BPAT", api_key="k")


def test_bad_json_raises_electricitymap_error() -> None:
    resp = MagicMock()
    resp.status = 200
    resp.read.return_value = b"not json"
    resp.__enter__ = lambda s: s
    resp.__exit__ = lambda *a: False
    with patch("urllib.request.urlopen", return_value=resp):
        with pytest.raises(emap.ElectricityMapError, match="bad JSON"):
            emap.latest_carbon_intensity("US-NW-BPAT", api_key="k")


def test_missing_field_raises_electricitymap_error() -> None:
    """If the API returns 200 but the body is missing required fields
    (schema drift), raise ElectricityMapError so Router falls back."""
    body = {"zone": "US-NW-BPAT"}  # no carbonIntensity
    with patch("urllib.request.urlopen", return_value=_fake_response(body)):
        with pytest.raises(emap.ElectricityMapError, match="missing/bad field"):
            emap.latest_carbon_intensity("US-NW-BPAT", api_key="k")


# -- subtask 18: sandbox-mode detection -----------------------------------

def test_sandbox_disclaimer_triggers_electricitymap_error() -> None:
    """ElectricityMap free-tier sandbox responses carry a `_disclaimer`
    key. Client detects + raises so Router falls through to the
    regional-baseline stub."""
    body = _carbon_payload(
        carbonIntensity=30,
        _disclaimer="SANDBOX MODE: intentionally inaccurate data...",
    )
    with patch("urllib.request.urlopen", return_value=_fake_response(body)):
        with pytest.raises(emap.ElectricityMapError, match="sandbox-mode"):
            emap.latest_carbon_intensity("US-NW-BPAT", api_key="k")


def test_sandbox_estimation_method_triggers_electricitymap_error() -> None:
    """Belt-and-suspenders: even if `_disclaimer` is missing, the
    `estimationMethod: SANDBOX_MODE_DATA` field also triggers fallthrough."""
    body = _breakdown_payload(estimationMethod="SANDBOX_MODE_DATA")
    body.pop("_disclaimer", None)  # ensure only estimationMethod triggers
    with patch("urllib.request.urlopen", return_value=_fake_response(body)):
        with pytest.raises(emap.ElectricityMapError, match="sandbox-mode"):
            emap.latest_power_breakdown("US-NW-BPAT", api_key="k")


def test_non_sandbox_response_passes_through() -> None:
    """Real-tier responses lack both sandbox markers; should parse normally."""
    body = _carbon_payload(
        carbonIntensity=142.5,
        estimationMethod="LIVE_ESTIMATION",
    )
    # Confirm no _disclaimer / SANDBOX_MODE_DATA
    assert "_disclaimer" not in body
    assert body["estimationMethod"] != "SANDBOX_MODE_DATA"
    with patch("urllib.request.urlopen", return_value=_fake_response(body)):
        point = emap.latest_carbon_intensity("US-NW-BPAT", api_key="k")
    assert point.carbon_intensity_gco2_per_kwh == 142.5
