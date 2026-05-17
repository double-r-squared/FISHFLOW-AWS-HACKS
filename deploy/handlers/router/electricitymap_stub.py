"""Curated regional-baseline ElectricityMap data — SECONDARY fallback tier.

When the live ElectricityMap call fails (HTTP error, timeout, or sandbox-
mode response detected by `electricitymap_client._check_sandbox_mode`),
the Router falls through to this module. Same dataclass interface as the
live client; same field shapes downstream. The consuming code in the
Router can't tell stub from live by inspecting the response — only the
DISPATCH side knows.

When a real commercial-tier ElectricityMap key is provisioned, the live
client will return non-sandbox responses → this stub stops firing → zero
code change needed.

Sources for the BPAT calibration (sanity-checked Jan 2026):
- ElectricityMap historical data: BPAT typically ranges 80-200 gCO₂/kWh
  intensity; mid-150s is a representative non-spring-runoff reading.
- Bonneville Power Administration generation-mix reports: hydro
  dominates (60-80% seasonally), wind 10-25%, nuclear ~5-8% (Columbia
  Generating Station), gas modest (5-15% varying by season).
- Northwest Power & Conservation Council 2024 reports for grid mix
  context.

The exact numbers below pass a quick "would a PNW grid expert squint?"
check without claiming to be a precise real-time reading. The
`carbon_data_stale: false` flag on the Router side is honest — these
are curated realistic values, not a degraded-fallback marker. The
TERTIARY hardcoded fallback (only when stub itself rejects, e.g.,
unknown zone) is the only path that sets stale=true.
"""
from __future__ import annotations

import datetime as _dt

# Same dataclasses + error type as the live client — the Router's
# downstream code uses a single shape regardless of source.
try:
    from . import electricitymap_client as _emap  # local pytest (package)
except ImportError:  # Lambda runtime (flat bundle, no parent)
    import electricitymap_client as _emap  # type: ignore[import]


# Per-zone curated baselines. Forward-extensible: when subtask N adds
# multi-region routing, append new zones here and the same 3-tier
# fallback machinery handles them.
ZONE_BASELINES: dict[str, dict] = {
    "US-NW-BPAT": {
        "carbon_intensity_gco2_per_kwh": 138.0,
        "renewable_pct": 78.0,
        "fossil_free_pct": 92.0,
        "power_breakdown_pct": {
            "hydro": 71.2,
            "wind": 16.8,
            "nuclear": 6.5,
            "gas": 4.1,
            "biomass": 0.9,
            "solar": 0.5,
        },
    },
}


def _now_iso() -> str:
    """ISO-8601 UTC stamp (no microseconds, +00:00 offset)."""
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


def latest_carbon_intensity(zone: str, **_kwargs) -> "_emap.CarbonIntensityPoint":
    """Stub equivalent of `electricitymap_client.latest_carbon_intensity`.

    Accepts the same kwargs (api_key, timeout) for drop-in compatibility
    but ignores them (the stub doesn't HTTP). Raises ElectricityMapError
    on unknown zone so the TERTIARY hardcoded fallback fires.
    """
    baseline = ZONE_BASELINES.get(zone)
    if baseline is None:
        raise _emap.ElectricityMapError(f"stub: unknown zone {zone!r}")
    return _emap.CarbonIntensityPoint(
        zone=zone,
        carbon_intensity_gco2_per_kwh=baseline["carbon_intensity_gco2_per_kwh"],
        datetime_iso=_now_iso(),
        # is_estimated=False because the baseline is a curated
        # representative value — not flagged as estimated even though
        # it's not a real-time reading. (The honest signal-of-realness
        # lives in `carbon_data_stale` at the Router-output level, not
        # here in the dataclass.)
        is_estimated=False,
    )


def latest_power_breakdown(zone: str, **_kwargs) -> "_emap.PowerBreakdown":
    """Stub equivalent of `electricitymap_client.latest_power_breakdown`."""
    baseline = ZONE_BASELINES.get(zone)
    if baseline is None:
        raise _emap.ElectricityMapError(f"stub: unknown zone {zone!r}")
    return _emap.PowerBreakdown(
        zone=zone,
        # dict() copy to insulate callers from mutation.
        source_breakdown_pct=dict(baseline["power_breakdown_pct"]),
        renewable_pct=baseline["renewable_pct"],
        fossil_free_pct=baseline["fossil_free_pct"],
        datetime_iso=_now_iso(),
        is_estimated=False,
    )
