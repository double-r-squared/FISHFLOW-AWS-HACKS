"""Unit tests for deploy.handlers.router.electricitymap_stub.

The stub is the SECONDARY fallback tier (live API → stub → hardcoded).
Same dataclass shapes as the live client; consuming code can't tell
stub from live.
"""
from __future__ import annotations

import datetime
from datetime import timezone

import pytest

from deploy.handlers.router import electricitymap_client as emap
from deploy.handlers.router import electricitymap_stub


# -- happy paths ----------------------------------------------------------

def test_known_zone_returns_carbon_intensity_dataclass() -> None:
    """BPAT is in ZONE_BASELINES; returns the spec's calibrated value."""
    point = electricitymap_stub.latest_carbon_intensity("US-NW-BPAT")
    assert isinstance(point, emap.CarbonIntensityPoint)
    assert point.zone == "US-NW-BPAT"
    assert point.carbon_intensity_gco2_per_kwh == 138.0
    assert point.is_estimated is False  # curated; not flagged as estimated


def test_known_zone_returns_power_breakdown_dataclass() -> None:
    breakdown = electricitymap_stub.latest_power_breakdown("US-NW-BPAT")
    assert isinstance(breakdown, emap.PowerBreakdown)
    assert breakdown.zone == "US-NW-BPAT"
    assert breakdown.renewable_pct == 78.0
    assert breakdown.fossil_free_pct == 92.0
    # Breakdown sums to 100% (no imports remainder for the curated stub)
    assert abs(sum(breakdown.source_breakdown_pct.values()) - 100.0) < 0.01
    # Top source for BPAT is hydro (PNW realism)
    top = max(breakdown.source_breakdown_pct.items(), key=lambda kv: kv[1])
    assert top[0] == "hydro"
    assert top[1] > 50  # hydro-heavy


def test_returned_breakdown_dict_is_independent_copy() -> None:
    """Mutating the returned dict must NOT affect future calls
    (ZONE_BASELINES is module-global)."""
    breakdown1 = electricitymap_stub.latest_power_breakdown("US-NW-BPAT")
    breakdown1.source_breakdown_pct["hydro"] = 0  # rogue mutation
    breakdown2 = electricitymap_stub.latest_power_breakdown("US-NW-BPAT")
    assert breakdown2.source_breakdown_pct["hydro"] == 71.2


# -- sad paths ------------------------------------------------------------

def test_unknown_zone_raises_electricitymap_error() -> None:
    """Stub doesn't know this zone; raises so Router falls through
    to the TERTIARY hardcoded fallback."""
    with pytest.raises(emap.ElectricityMapError, match="unknown zone"):
        electricitymap_stub.latest_carbon_intensity("XX-FAKE-ZONE")
    with pytest.raises(emap.ElectricityMapError, match="unknown zone"):
        electricitymap_stub.latest_power_breakdown("XX-FAKE-ZONE")


# -- shape match with live client -----------------------------------------

def test_stub_kwargs_match_live_signature() -> None:
    """Drop-in compatibility: stub accepts api_key + timeout kwargs
    without raising, even though it doesn't use them."""
    point = electricitymap_stub.latest_carbon_intensity(
        "US-NW-BPAT", api_key="anything", timeout=99.0
    )
    assert point.zone == "US-NW-BPAT"


def test_datetime_is_recent_utc_iso() -> None:
    """Stub stamps each call with the current UTC time."""
    before = datetime.datetime.now(timezone.utc)
    point = electricitymap_stub.latest_carbon_intensity("US-NW-BPAT")
    after = datetime.datetime.now(timezone.utc)
    parsed = datetime.datetime.fromisoformat(point.datetime_iso)
    # Within a few seconds of "now" on both sides
    assert (parsed - before).total_seconds() >= -1
    assert (after - parsed).total_seconds() >= 0
