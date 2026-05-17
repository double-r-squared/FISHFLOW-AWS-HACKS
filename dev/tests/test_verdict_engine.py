"""Unit tests for the deterministic verdict engine.

These tests pin the rules that the LLM used to be responsible for, so the
behavior is now testable rather than prompt-coercible.
"""
from __future__ import annotations

import pytest

from fishflow.biology.verdict_engine import (
    Driver,
    ThresholdRule,
    _score_driver,
    compute_verdict,
)


# ── Sample threshold structures (matching knowledge/species/.../thresholds.json) ──

JUVENILE_THRESHOLDS = {
    "velocity_thresholds_mps": {
        "burst_swim_max": {
            "value": 2.13, "units": "m/s", "source": "Bell-1991", "confidence": "medium",
        },
        "design_max_in_slot": {
            "value": 1.5, "units": "m/s", "source": "NMFS-2023", "confidence": "medium",
        },
        "sustained_swim_max": {
            "value": 0.46, "units": "m/s", "source": "Bell-1991", "confidence": "medium",
        },
    },
    "turbulence_thresholds": {
        "tke_disorienting_max": {
            "value": 0.05, "units": "m^2/s^2", "source": "Lacey-2012", "confidence": "low-medium",
        },
        "vorticity_threshold_per_s": {
            "value": 5.0, "units": "1/s", "source": "Lacey-2012", "confidence": "low",
        },
        "eddy_size_problematic_m": {
            "min": 0.05, "max": 0.15, "units": "m", "source": "Lacey-2012", "confidence": "medium",
            "_placeholder_note": "not yet implemented",
        },
    },
}

ADULT_THRESHOLDS = {
    # Subtask 53 (2026-05-15): size_assumptions block required by
    # `_evaluate_patch_attraction` to derive the fork-length-relative
    # width threshold (replaces the prior slot-width-relative formula).
    "size_assumptions": {
        "fork_length_mm": {"typical": 850, "min": 600, "max": 1200},
    },
    "velocity_thresholds_mps": {
        "burst_swim_max": {
            "value": 4.5, "units": "m/s", "source": "Bell-1991", "confidence": "medium",
        },
        "sustained_swim_max": {
            "value": 2.0, "units": "m/s", "source": "Bell-1991", "confidence": "medium",
        },
        "pocket_count_minimum": {
            # Subtask 28 (Z2): replaces the legacy `design_max_in_pool`
            # zone-aggregate / feature_predicate shape with a count-based
            # rule that consumes the Z1 strong-resting-pocket lasso output.
            # Threshold value is sourced from user_parameters.pool_count.
            "rule_kind": "pocket_count",
            "value_source": "user_parameters.biological_pool_count",
            "comparator": ">=",
            "filter_params": {
                "pocket_velocity_max_mps": 0.30,
            },
            "source": "NMFS-2023 §5.5.3.3 + §5.9.2.3.3",
            "confidence": "medium",
        },
        "outlet_attraction": {
            # Subtask 29 (Z3) + subtask 41 jet-stream reshape + subtask 53
            # fork-length-relative width reshape: patch_attraction over the
            # OpenFOAM outlet patch. Two-condition pass: strongest-band
            # p95 |U| ≥ 2.0 m/s AND attraction-band width ≥
            # 0.30 × fork_length (= 0.255 m for adult chinook FL=0.85m).
            # Width side remains provisional pending direct peer-reviewed
            # measurement of jet-width-at-outlet for chinook attraction.
            "rule_kind": "patch_attraction",
            "patch_name": "outlet",
            "velocity_min_mps": 2.0,
            "width_min_fork_length_factor": 0.30,
            "comparator": "AND",
            "units": "m/s",
            "_provisional": True,
            "source": "NMFS-2023 §5.2.2.6 + Bell-1991 §34 p.34.4",
            "confidence": "medium",
        },
    },
    "turbulence_thresholds": {
        "tke_tolerable_max": {
            "value": 0.2, "units": "m^2/s^2", "source": "Lacey-2012", "confidence": "low-medium",
        },
    },
}


def _metrics(vmax=0.2, vmean=0.1, tkemax=0.001, vortmax=1.0,
             vp95=None, vp99=None, tkep95=None, vortp95=None,
             centroid_xy=None, cluster_n=None):
    """Synthetic metrics dict.

    Phase A defaults: percentiles default to mean+max-derived stand-ins so
    the new p95/p99 rules behave sensibly without explicit tuning. Tests that
    care about percentile-driven behavior pass the kwargs explicitly.
    """
    if vp95 is None:
        vp95 = vmean + 0.95 * (vmax - vmean)
    if vp99 is None:
        vp99 = vmean + 0.99 * (vmax - vmean)
    if tkep95 is None:
        tkep95 = (tkemax / 2) + 0.95 * (tkemax - tkemax / 2)
    if vortp95 is None:
        vortp95 = (vortmax / 10) + 0.95 * (vortmax - vortmax / 10)

    def _field(min_v, max_v, mean_v, p95_v, p99_v=None, values=None):
        d = {
            "min": min_v, "max": max_v, "mean": mean_v,
            "n_cells": 1000, "is_uniform": False,
            "p50": mean_v, "p90": p95_v * 0.95,
            "p95": p95_v, "p99": p99_v if p99_v is not None else p95_v,
        }
        if centroid_xy is not None:
            d["centroid_xy_above_p95"] = centroid_xy
        if cluster_n is not None:
            d["largest_cluster_n_cells_above_p95"] = cluster_n
        if values is not None:
            d["values"] = values
        return d

    return {
        "velocity_magnitude": _field(0.0, vmax, vmean, vp95, vp99),
        "turbulent_kinetic_energy": _field(1e-6, tkemax, tkemax / 2, tkep95),
        "vorticity_magnitude": _field(1e-5, vortmax, vortmax / 10, vortp95),
    }


def _vort_values_failing_vfat(peak: float = 28.7) -> list[float]:
    """800 cells below 5 + 200 cells at peak → fraction>5 = 0.20 → vfat fails."""
    return [0.5] * 800 + [peak] * 200


def _vort_values_passing_vfat(peak: float = 1.0) -> list[float]:
    """All cells well below 5 → fraction>5 = 0.0 → vfat passes."""
    return [peak * 0.5] * 1000


# ── Driver scoring ────────────────────────────────────────────────────────────

class TestDriverScoring:

    def test_passed_upper_threshold_positive_margin(self):
        rule = ThresholdRule("velocity_thresholds_mps", "burst_swim_max",
                             "velocity", "velocity_magnitude", "max", "upper", "loc")
        threshold = {"value": 2.0, "units": "m/s", "source": "Bell-1991", "confidence": "medium"}
        d = _score_driver(rule, threshold, metric_value=0.5)
        assert d.status == "passed"
        assert d.margin_pct > 0
        assert d.margin_pct == pytest.approx(75.0)

    def test_failed_upper_threshold_negative_margin(self):
        rule = ThresholdRule("velocity_thresholds_mps", "burst_swim_max",
                             "velocity", "velocity_magnitude", "max", "upper", "loc")
        threshold = {"value": 2.0, "units": "m/s", "source": "Bell-1991", "confidence": "medium"}
        d = _score_driver(rule, threshold, metric_value=3.0)
        assert d.status == "failed"
        assert d.margin_pct < 0
        assert d.margin_pct == pytest.approx(-50.0)

    def test_marginal_within_20pct(self):
        rule = ThresholdRule("velocity_thresholds_mps", "burst_swim_max",
                             "velocity", "velocity_magnitude", "max", "upper", "loc")
        threshold = {"value": 2.0, "units": "m/s", "source": "Bell-1991", "confidence": "medium"}
        d = _score_driver(rule, threshold, metric_value=1.7)  # 15% gap
        assert d.status == "marginal"
        assert d.margin_pct == pytest.approx(15.0)

    def test_passed_lower_threshold_positive_margin(self):
        # Generic lower-bound scoring (formerly the legacy attraction_flow_min
        # rule shape). value > threshold → passed, positive margin.
        rule = ThresholdRule("velocity_thresholds_mps", "lower_bound_example",
                             "attraction_flow", "velocity_magnitude", "mean", "lower", "loc")
        threshold = {"value": 1.0, "units": "m/s", "source": "x", "confidence": "low"}
        d = _score_driver(rule, threshold, metric_value=2.0)
        assert d.status == "passed"
        assert d.margin_pct == pytest.approx(100.0)

    def test_failed_lower_threshold_negative_margin(self):
        rule = ThresholdRule("velocity_thresholds_mps", "lower_bound_example",
                             "attraction_flow", "velocity_magnitude", "mean", "lower", "loc")
        threshold = {"value": 1.2, "units": "m/s", "source": "x", "confidence": "low"}
        d = _score_driver(rule, threshold, metric_value=0.034)  # the adult sad-path scenario
        assert d.status == "failed"
        assert d.margin_pct < 0
        assert d.margin_pct == pytest.approx(-97.17, abs=0.1)


# ── Verdict from drivers ──────────────────────────────────────────────────────

class TestVerdictFromDrivers:

    def test_all_passed_means_fish_friendly(self):
        # vmax=0.2 is safely below sustained_swim_max=0.46 (juvenile).
        v = compute_verdict(_metrics(vmax=0.2),
                            JUVENILE_THRESHOLDS)
        assert v.verdict == "fish_friendly"

    def test_one_failed_driver_forces_not_fish_friendly(self):
        # vorticity vfat rule (>10% of cells above 5.0) → failed → verdict not_fish_friendly
        m = _metrics(vmax=0.2, vortmax=28.7)
        m["vorticity_magnitude"]["values"] = _vort_values_failing_vfat()
        v = compute_verdict(m, JUVENILE_THRESHOLDS)
        assert v.verdict == "not_fish_friendly"
        # No matter how good the other drivers look, a failed driver decides.
        # This is the rule the LLM used to override.

    def test_marginal_driver_with_no_failures_means_marginal(self):
        # vmax=0.4 vs sustained_swim_max=0.46 → 13% gap → marginal,
        # while design_max_in_slot=1.5 and burst=2.13 are passed by huge margins.
        v = compute_verdict(_metrics(vmax=0.4),
                            JUVENILE_THRESHOLDS)
        assert v.verdict == "marginal"


# ── Confidence rubric ────────────────────────────────────────────────────────

class TestConfidence:

    def test_robust_gap_caps_at_sim_fidelity(self):
        # All drivers >>50% gap → proximity = 1.0; confidence = min(1.0, sim_fidelity=0.7)
        # vmax=0.2 vs sustained 0.46 = 56% gap → robust on the tightest threshold.
        v = compute_verdict(_metrics(vmax=0.2),
                            JUVENILE_THRESHOLDS, sim_fidelity=0.7)
        assert v.confidence == 0.7

    def test_robust_gap_ignores_low_source_confidence(self):
        # The vorticity threshold has source confidence 'low' (0.3), but its margin
        # is huge (vortmax=1.0 vs threshold 5.0 → 80% gap → robust). And vmax=0.2
        # makes the tightest velocity gap robust too. Source confidence MUST NOT
        # drag confidence down when ALL drivers are in the robust regime.
        v = compute_verdict(_metrics(vmax=0.2),
                            JUVENILE_THRESHOLDS, sim_fidelity=0.7)
        assert v.confidence == 0.7  # capped by sim_fidelity, NOT by 0.3 source

    def test_failed_driver_drops_confidence(self):
        # Any failed driver → proximity = 0.3 → source_confidence applies.
        # Only vorticity vfat fails (vmax=0.2 passes velocity rules).
        m = _metrics(vmax=0.2, vortmax=28.7)
        m["vorticity_magnitude"]["values"] = _vort_values_failing_vfat()
        v = compute_verdict(m, JUVENILE_THRESHOLDS, sim_fidelity=0.7)
        # Deciding driver is vorticity_threshold_per_s with source='low' (0.3)
        # confidence = min(proximity=0.3, sim_fidelity=0.7, source=0.3) = 0.3
        assert v.confidence == 0.3

    def test_screening_only_at_or_below_07(self):
        # vmax=0.2 → robust gap → confidence = min(1.0, 0.7) = 0.7 → screening_only
        v = compute_verdict(_metrics(vmax=0.2),
                            JUVENILE_THRESHOLDS, sim_fidelity=0.7)
        assert v.screening_only is True  # 0.7 is screening_only (< or = 0.7)

    def test_screening_only_false_if_high_confidence(self):
        v = compute_verdict(_metrics(vmax=0.2),
                            JUVENILE_THRESHOLDS, sim_fidelity=1.0)
        assert v.screening_only is False  # 1.0 confidence (hypothetical perfect sim)


# ── Unassessed thresholds ────────────────────────────────────────────────────

class TestUnassessed:

    def test_placeholder_thresholds_surface_in_unassessed(self):
        v = compute_verdict(_metrics(), JUVENILE_THRESHOLDS)
        assert any("eddy_size_problematic_m" in u for u in v.unassessed_thresholds)

    def test_missing_metric_surfaces_in_unassessed(self):
        # Drop vorticity_magnitude — should surface vorticity_threshold_per_s as unassessed
        m = _metrics()
        del m["vorticity_magnitude"]
        v = compute_verdict(m, JUVENILE_THRESHOLDS)
        assert any("vorticity_threshold_per_s" in u for u in v.unassessed_thresholds)


# ── The historic vorticity-override case ─────────────────────────────────────

class TestHistoricCase:
    """The 2026-05-04 baffled-mesh run. Sonnet rationalized a failed vorticity
    driver into fish_friendly. With the deterministic engine that's impossible.
    """

    def test_baffled_mesh_run_is_not_fish_friendly(self):
        # Actual metrics from logs/assess/2026-05-05T044610Z_assess.json.
        # With Phase A: sustained_swim_max uses p95 not max; vorticity uses vfat:5.0.
        # Synthesize values such that >10% of vorticity cells exceed 5.0 (true of
        # the historic baffled-mesh run — peak 28.7, mean 0.67, fat tail in slot
        # shear layer).
        m = _metrics(vmax=0.8606, vmean=0.2334, tkemax=0.025, vortmax=28.69,
                     vp95=0.6, vp99=0.85)
        m["vorticity_magnitude"]["values"] = _vort_values_failing_vfat(peak=28.69)
        v = compute_verdict(m, JUVENILE_THRESHOLDS, sim_fidelity=0.7)
        assert v.verdict == "not_fish_friendly"
        # Phase A: the deciding failed driver is vorticity_threshold_per_s
        # (vfat rule), not the legacy vorticity_max single-cell crossing.
        failed = [d for d in v.drivers if d.status == "failed"]
        assert any(d.threshold_name == "vorticity_threshold_per_s" for d in failed)

    def test_adult_sad_path_attraction_flow_failure(self):
        # Subtask 29 (Z3) + subtask 41 jet-stream reshape: the same
        # 2026-05-04 sad path, scored under patch_attraction. The depth-
        # averaged 2D pool's outlet patch had no formed jet — zero cells
        # exceed the 2.0 m/s floor, so the band detector reports 0 bands
        # → ``attraction_velocity_mps = 0.0``, ``attraction_width_m = 0.0``.
        # The rule fails on both criteria.
        m = _metrics(vmax=0.034, vmean=0.033, tkemax=1.3e-5, vortmax=0.66)
        m["patches"] = {
            "outlet": {
                "name": "outlet",
                "n_cells": 100,
                "fields": {
                    "velocity_magnitude": {
                        "name": "velocity_magnitude",
                        "n_cells": 100,
                        "min": 0.0, "max": 0.034, "mean": 0.033,
                        "is_uniform": False,
                        "p50": 0.033, "p90": 0.034, "p95": 0.034, "p99": 0.034,
                    },
                },
                "attraction_width_m": 0.0,
                "n_attraction_bands": 0,
                "band_widths_m": [],
                "band_p95_velocities_mps": [],
                "attraction_velocity_mps": 0.0,
            }
        }
        user_parameters: dict = {}
        v = compute_verdict(
            m, ADULT_THRESHOLDS, sim_fidelity=0.7,
            user_parameters=user_parameters,
        )
        assert v.verdict == "not_fish_friendly"
        attraction = next(d for d in v.drivers
                          if d.threshold_name == "outlet_attraction")
        assert attraction.status == "failed"
        assert attraction.rule_kind == "patch_attraction"
        assert "strongest-band p95 V" in attraction.location_hint
        assert "attraction width" in attraction.location_hint
        # Worst-criterion margin: both at -100%.
        assert attraction.margin_pct == pytest.approx(-100.0, abs=0.1)


# ── Phase A: VFAT scoring ─────────────────────────────────────────────────────

class TestVfatScoring:
    """vfat:<value> rules: status decided by fraction of cells above threshold,
    not by a single-cell max-vs-threshold comparison."""

    def test_vfat_pass_well_below_max_fraction(self):
        # 0% above 5.0 → fraction 0.0; max_frac=0.10; margin = +100% → passed
        m = _metrics(vmax=0.2)
        m["vorticity_magnitude"]["values"] = _vort_values_passing_vfat()
        v = compute_verdict(m, JUVENILE_THRESHOLDS)
        d = next(x for x in v.drivers if x.threshold_name == "vorticity_threshold_per_s")
        assert d.status == "passed"
        assert d.value == 0.0
        assert d.margin_pct == pytest.approx(100.0)

    def test_vfat_marginal_within_20pct(self):
        # 9% above 5.0 → fraction 0.09; max_frac=0.10; margin = +10% → marginal
        vals = [0.5] * 910 + [10.0] * 90
        m = _metrics(vmax=0.2)
        m["vorticity_magnitude"]["values"] = vals
        v = compute_verdict(m, JUVENILE_THRESHOLDS)
        d = next(x for x in v.drivers if x.threshold_name == "vorticity_threshold_per_s")
        assert d.status == "marginal"
        assert d.value == pytest.approx(0.09)
        assert d.margin_pct == pytest.approx(10.0)

    def test_vfat_fail_above_max_fraction(self):
        m = _metrics(vmax=0.2)
        m["vorticity_magnitude"]["values"] = _vort_values_failing_vfat()
        v = compute_verdict(m, JUVENILE_THRESHOLDS)
        d = next(x for x in v.drivers if x.threshold_name == "vorticity_threshold_per_s")
        assert d.status == "failed"
        assert d.value == pytest.approx(0.20)
        assert d.margin_pct < 0

    def test_vfat_all_zero_field_passes(self):
        m = _metrics(vmax=0.2)
        m["vorticity_magnitude"]["values"] = [0.0] * 1000
        v = compute_verdict(m, JUVENILE_THRESHOLDS)
        d = next(x for x in v.drivers if x.threshold_name == "vorticity_threshold_per_s")
        assert d.status == "passed"
        assert d.value == 0.0


# ── Phase A: Percentile scoring ───────────────────────────────────────────────

class TestPercentileScoring:
    """sustained_swim_max (p95), design_max_in_slot (p99) — single-cell outliers
    no longer drive the verdict; the percentile of the field does."""

    def test_p95_passed_uses_p95_not_max(self):
        # vmax=2.0 > sustained 0.46 (would fail under legacy max), but vp95=0.4 < 0.46.
        m = _metrics(vmax=2.0, vmean=0.1, vp95=0.4, vp99=1.5)
        m["vorticity_magnitude"]["values"] = _vort_values_passing_vfat()
        v = compute_verdict(m, JUVENILE_THRESHOLDS)
        d = next(x for x in v.drivers if x.threshold_name == "sustained_swim_max")
        assert d.status in ("passed", "marginal")
        assert d.value == pytest.approx(0.4)

    def test_p95_failed_when_p95_exceeds_threshold(self):
        # vp95 = 0.6 > sustained 0.46 → failed
        m = _metrics(vmax=2.0, vmean=0.1, vp95=0.6, vp99=1.5)
        m["vorticity_magnitude"]["values"] = _vort_values_passing_vfat()
        v = compute_verdict(m, JUVENILE_THRESHOLDS)
        d = next(x for x in v.drivers if x.threshold_name == "sustained_swim_max")
        assert d.status == "failed"
        assert d.value == pytest.approx(0.6)

    def test_p99_used_for_design_max_in_slot(self):
        # vp99 = 1.6 > design_max_in_slot 1.5 → failed
        m = _metrics(vmax=2.0, vmean=0.1, vp95=0.4, vp99=1.6)
        m["vorticity_magnitude"]["values"] = _vort_values_passing_vfat()
        v = compute_verdict(m, JUVENILE_THRESHOLDS)
        d = next(x for x in v.drivers if x.threshold_name == "design_max_in_slot")
        assert d.status == "failed"
        assert d.value == pytest.approx(1.6)

    def test_burst_swim_still_uses_max(self):
        # Burst-swim rule did NOT change in the remap — still single-cell max.
        m = _metrics(vmax=3.0, vmean=0.1, vp95=0.4, vp99=0.5)
        m["vorticity_magnitude"]["values"] = _vort_values_passing_vfat()
        v = compute_verdict(m, JUVENILE_THRESHOLDS)
        d = next(x for x in v.drivers if x.threshold_name == "burst_swim_max")
        assert d.status == "failed"  # 3.0 > 2.13 burst threshold
        assert d.value == pytest.approx(3.0)


# ── Phase A: Spatial summary surfacing ────────────────────────────────────────

class TestSpatialSummary:

    def test_p95_driver_carries_spatial_when_present(self):
        m = _metrics(vmax=2.0, vp95=0.6, vp99=1.5,
                     centroid_xy=(1.23, 0.45), cluster_n=87)
        m["vorticity_magnitude"]["values"] = _vort_values_passing_vfat()
        v = compute_verdict(m, JUVENILE_THRESHOLDS)
        d = next(x for x in v.drivers if x.threshold_name == "sustained_swim_max")
        assert d.spatial_centroid_xy == (1.23, 0.45)
        assert d.spatial_cluster_n_cells == 87

    def test_max_driver_does_not_carry_spatial(self):
        # burst_swim_max is a "max" rule — spatial fields stay None even when
        # the metrics dict carries them.
        m = _metrics(vmax=2.0, vp95=0.6, vp99=1.5,
                     centroid_xy=(1.23, 0.45), cluster_n=87)
        m["vorticity_magnitude"]["values"] = _vort_values_passing_vfat()
        v = compute_verdict(m, JUVENILE_THRESHOLDS)
        d = next(x for x in v.drivers if x.threshold_name == "burst_swim_max")
        assert d.spatial_centroid_xy is None
        assert d.spatial_cluster_n_cells is None

    def test_spatial_none_when_source_lacks_it(self):
        m = _metrics(vmax=2.0, vp95=0.6, vp99=1.5)  # no centroid/cluster
        m["vorticity_magnitude"]["values"] = _vort_values_passing_vfat()
        v = compute_verdict(m, JUVENILE_THRESHOLDS)
        d = next(x for x in v.drivers if x.threshold_name == "sustained_swim_max")
        assert d.spatial_centroid_xy is None
        assert d.spatial_cluster_n_cells is None


# ── Subtask 08: Zone-specific rule scoring ────────────────────────────────────

def _adult_zone_metrics(entrance_vmean: float, pool_vmean: float,
                        vmax: float = 0.5, vp95: float = 0.4, vp99: float = 0.45):
    """Build an adult-style metrics dict with `entrance` and `pool_body` zones.

    Whole-domain stats are intentionally a mix that would FAIL whole-domain
    scoring (entrance + pool both averaged together). The zone-scoped engine
    should ignore whole-domain mean for the zone-scoped rules and produce a
    sensible verdict.
    """
    m = _metrics(vmax=vmax, vmean=(entrance_vmean + pool_vmean) / 2,
                 vp95=vp95, vp99=vp99, tkemax=1e-5, vortmax=0.5)
    m["zones"] = {
        "entrance": {"velocity_magnitude": {
            "min": 0.0, "max": entrance_vmean * 1.5, "mean": entrance_vmean,
            "p50": entrance_vmean, "p90": entrance_vmean * 1.2,
            "p95": entrance_vmean * 1.3, "p99": entrance_vmean * 1.4,
            "n_cells": 200, "is_uniform": False,
        }},
        "pool_body": {"velocity_magnitude": {
            "min": 0.0, "max": pool_vmean * 1.5, "mean": pool_vmean,
            "p50": pool_vmean, "p90": pool_vmean * 1.2,
            "p95": pool_vmean * 1.3, "p99": pool_vmean * 1.4,
            "n_cells": 800, "is_uniform": False,
        }},
    }
    return m


class TestZoneSpecificRules:
    """Subtask 29 (Z3): the adult zone-scoped attraction rule (entrance.p95)
    was retired with `attraction_flow_min`; the rule moved to a
    patch_attraction shape (TestOutletAttraction* below). The remaining
    test here pins juvenile-rule zone-name behavior, which is independent
    of the Z3 reshape.
    """

    def test_juvenile_rules_unchanged(self):
        # Juvenile rules have no zone_name — providing zones shouldn't alter
        # their behavior. Compare with-zones vs without-zones, same input
        # otherwise: same verdict.
        base = _metrics(vmax=0.2, vmean=0.1)
        with_zones = dict(base)
        with_zones["zones"] = {
            "entrance": {"velocity_magnitude": {
                "min": 0.0, "max": 0.0, "mean": 0.0,
                "p50": 0.0, "p90": 0.0, "p95": 0.0, "p99": 0.0,
                "n_cells": 100, "is_uniform": True,
            }},
            "pool_body": {"velocity_magnitude": {
                "min": 0.0, "max": 0.0, "mean": 0.0,
                "p50": 0.0, "p90": 0.0, "p95": 0.0, "p99": 0.0,
                "n_cells": 800, "is_uniform": True,
            }},
        }
        v_without = compute_verdict(base, JUVENILE_THRESHOLDS)
        v_with = compute_verdict(with_zones, JUVENILE_THRESHOLDS)
        assert v_without.verdict == v_with.verdict
        # And every juvenile driver should have zone_name=None
        for d in v_with.drivers:
            assert d.zone_name is None

# ── Subtask 29 (Z3): outlet_attraction patch_attraction rule ─────────────────


def _adult_metrics_with_outlet_patch(
    attraction_velocity_mps: float,
    attraction_width_m: float,
    n_attraction_bands: int = 0,
    band_p95_velocities_mps: tuple[float, ...] | None = None,
) -> dict:
    """Build adult metrics with a synthetic outlet-patch payload for the
    patch_attraction dispatch tests.

    Subtask 41 (2026-05-13): the verdict engine now reads
    ``metrics.patches.outlet.attraction_velocity_mps`` (strongest band's
    p95 |U|) and ``metrics.patches.outlet.attraction_width_m`` — this
    helper sets both independently so per-criterion failure modes can be
    probed. ``band_p95_velocities_mps`` lets multi-band tests inject an
    explicit per-band breakdown; defaults to ``(attraction_velocity_mps,)``
    when bands exist.
    """
    m = _metrics(vmax=0.5, vmean=0.2, vp95=0.4, vp99=0.45)
    if band_p95_velocities_mps is None:
        band_p95s = (
            (attraction_velocity_mps,) if n_attraction_bands else ()
        )
    else:
        band_p95s = tuple(band_p95_velocities_mps)
    # When the caller provides band p95s, attraction_velocity_mps is the
    # max (matches the extractor contract). When the caller wants to
    # decouple them for failure-mode tests (e.g., set strongest-p95 below
    # threshold even with bands present), the explicit kwarg wins.
    if band_p95_velocities_mps is not None and band_p95s:
        attraction_velocity_mps = float(max(band_p95s))
    m["patches"] = {
        "outlet": {
            "name": "outlet",
            "n_cells": 100,
            "fields": {
                "velocity_magnitude": {
                    "name": "velocity_magnitude",
                    "n_cells": 100,
                    "min": 0.0,
                    "max": max(attraction_velocity_mps * 1.5, 1e-6),
                    # Patch-mean kept around so legacy diagnostic paths
                    # still resolve; it's no longer scored against.
                    "mean": attraction_velocity_mps * 0.3,
                    "is_uniform": False,
                    "p50": attraction_velocity_mps * 0.5,
                    "p90": attraction_velocity_mps * 1.2,
                    "p95": attraction_velocity_mps * 1.3,
                    "p99": attraction_velocity_mps * 1.4,
                },
            },
            "attraction_width_m": attraction_width_m,
            "n_attraction_bands": n_attraction_bands,
            "band_widths_m": [attraction_width_m] if n_attraction_bands else [],
            "band_p95_velocities_mps": list(band_p95s),
            "attraction_velocity_mps": attraction_velocity_mps,
        }
    }
    return m


class TestOutletAttractionDispatch:
    """Engine dispatch for ``rule_kind: patch_attraction``. Synthetic
    metrics dicts with hand-crafted outlet-patch payloads — no PyVista,
    no VTK file.
    """

    # Subtask 53 (2026-05-15): patch_attraction width threshold derives
    # from `size_assumptions.fork_length_mm.typical × width_min_fork_length_factor`,
    # not from STL slot width. Adult chinook: FL = 0.85 m × 0.30 = 0.255 m.
    USER_PARAMS: dict = {}

    def test_pass_when_velocity_and_width_both_meet_threshold(self):
        # strongest-band p95 V 2.5 ≥ 2.0; width 0.40 ≥ 0.255 → both pass;
        # binding margin (smaller of the two) is velocity at +25%.
        m = _adult_metrics_with_outlet_patch(
            attraction_velocity_mps=2.5, attraction_width_m=0.40, n_attraction_bands=1,
        )
        v = compute_verdict(
            m, ADULT_THRESHOLDS, sim_fidelity=0.7,
            user_parameters=self.USER_PARAMS,
        )
        d = next(x for x in v.drivers if x.threshold_name == "outlet_attraction")
        assert d.status == "passed"
        assert d.rule_kind == "patch_attraction"
        assert d.zone_name is None  # patch rule, not zone-scoped
        assert "passes" in d.location_hint

    def test_marginal_when_velocity_passes_just_above_threshold(self):
        # p95 V 2.1 (5% above 2.0), width 0.40 (57% above 0.255) → binding margin = 5% → marginal
        m = _adult_metrics_with_outlet_patch(
            attraction_velocity_mps=2.1, attraction_width_m=0.40, n_attraction_bands=1,
        )
        v = compute_verdict(
            m, ADULT_THRESHOLDS, sim_fidelity=0.7,
            user_parameters=self.USER_PARAMS,
        )
        d = next(x for x in v.drivers if x.threshold_name == "outlet_attraction")
        assert d.status == "marginal"
        assert d.margin_pct == pytest.approx(5.0, abs=0.5)

    def test_fail_velocity_only(self):
        # p95 V 0.5 (way below 2.0); width 0.40 (above 0.255) → fails on velocity.
        m = _adult_metrics_with_outlet_patch(
            attraction_velocity_mps=0.5, attraction_width_m=0.40, n_attraction_bands=1,
        )
        v = compute_verdict(
            m, ADULT_THRESHOLDS, sim_fidelity=0.7,
            user_parameters=self.USER_PARAMS,
        )
        d = next(x for x in v.drivers if x.threshold_name == "outlet_attraction")
        assert d.status == "failed"
        assert "strongest-band p95 V" in d.location_hint
        assert "attraction width" not in d.location_hint  # only velocity failed

    def test_fail_width_only(self):
        # p95 V 2.5 (passes); width 0.10 (below 0.255) → fails on width.
        m = _adult_metrics_with_outlet_patch(
            attraction_velocity_mps=2.5, attraction_width_m=0.10, n_attraction_bands=1,
        )
        v = compute_verdict(
            m, ADULT_THRESHOLDS, sim_fidelity=0.7,
            user_parameters=self.USER_PARAMS,
        )
        d = next(x for x in v.drivers if x.threshold_name == "outlet_attraction")
        assert d.status == "failed"
        assert "attraction width" in d.location_hint
        assert "fork_length" in d.location_hint
        assert "strongest-band p95 V" not in d.location_hint  # only width failed

    def test_fail_both_criteria(self):
        # Q=0.15 case shape: no bands → attraction_velocity_mps 0.0; width 0 →
        # fails on both.
        m = _adult_metrics_with_outlet_patch(
            attraction_velocity_mps=0.0, attraction_width_m=0.0, n_attraction_bands=0,
        )
        v = compute_verdict(
            m, ADULT_THRESHOLDS, sim_fidelity=0.7,
            user_parameters=self.USER_PARAMS,
        )
        d = next(x for x in v.drivers if x.threshold_name == "outlet_attraction")
        assert d.status == "failed"
        assert "strongest-band p95 V" in d.location_hint
        assert "attraction width" in d.location_hint
        # Worst margin: both at -100% (no jet detected + no width).
        assert d.margin_pct == pytest.approx(-100.0, abs=0.1)

    def test_missing_patch_routes_to_unassessed(self):
        # No `metrics.patches.outlet` → unassessed, NOT silently failing.
        m = _metrics(vmax=0.5, vmean=0.2)
        v = compute_verdict(
            m, ADULT_THRESHOLDS, sim_fidelity=0.7,
            user_parameters=self.USER_PARAMS,
        )
        names = [d.threshold_name for d in v.drivers]
        assert "outlet_attraction" not in names
        assert any("outlet_attraction not assessed" in u
                   for u in v.unassessed_thresholds)

    def test_missing_size_assumptions_routes_to_unassessed(self):
        # Subtask 53 (2026-05-15): the width threshold derives from
        # `thresholds.size_assumptions.fork_length_mm.typical`. When that
        # block is missing, the rule must route to unassessed cleanly
        # rather than fabricate a default.
        m = _adult_metrics_with_outlet_patch(
            attraction_velocity_mps=2.5, attraction_width_m=0.40, n_attraction_bands=1,
        )
        thresholds_no_size = {
            k: v for k, v in ADULT_THRESHOLDS.items() if k != "size_assumptions"
        }
        v = compute_verdict(
            m, thresholds_no_size, sim_fidelity=0.7,
            user_parameters=self.USER_PARAMS,
        )
        names = [d.threshold_name for d in v.drivers]
        assert "outlet_attraction" not in names
        assert any(
            "outlet_attraction not assessed" in u and "fork_length" in u
            for u in v.unassessed_thresholds
        )

    def test_width_threshold_uses_fork_length_at_0_30(self):
        # Subtask 53 schema pin: width_min = 0.30 × fork_length = 0.30 × 0.85 = 0.255 m.
        # Test by setting width to 0.255 exactly and confirming it sits at the
        # threshold boundary (passes at 0% margin from width side; binding margin
        # comes from velocity).
        m = _adult_metrics_with_outlet_patch(
            attraction_velocity_mps=2.5, attraction_width_m=0.255,
            n_attraction_bands=1,
        )
        v = compute_verdict(
            m, ADULT_THRESHOLDS, sim_fidelity=0.7,
            user_parameters=self.USER_PARAMS,
        )
        d = next(x for x in v.drivers if x.threshold_name == "outlet_attraction")
        # Width binding margin = 0%; velocity binding margin = +25%.
        # Binding is width at 0%, so the rule is marginal (passes-but-tight).
        assert d.status == "marginal"
        assert d.margin_pct == pytest.approx(0.0, abs=0.1)


class TestOutletAttractionSchema:
    """Schema pin for the production ``outlet_attraction`` block in
    ``thresholds.json``. Drift here surfaces immediately."""

    @classmethod
    def setup_class(cls):
        cls.thresholds = _json_for_schema.loads(
            ADULT_PRODUCTION_THRESHOLDS_PATH.read_text(encoding="utf-8")
        )
        cls.outlet = (
            cls.thresholds["velocity_thresholds_mps"]["outlet_attraction"]
        )

    def test_rule_kind_is_patch_attraction(self):
        assert self.outlet["rule_kind"] == "patch_attraction"

    def test_patch_name_is_outlet(self):
        assert self.outlet["patch_name"] == "outlet"

    def test_velocity_min_anchored_to_nmfs_entrance_velocity(self):
        # Post-2026-05-15 "most recent source" policy: velocity_min_mps moved
        # from 2.0 m/s (Bell-1991-anchored to chinook adult sustained_swim_max)
        # to 2.4 m/s (NMFS-2023 §5.2.2.5 entrance hydraulic drop 1 ft →
        # Torricelli velocity = 2.45 m/s, rounded to 2.4 m/s lower-bound of
        # NMFS-codified 2.4-3.0 m/s entrance velocity range). Bell-1991 §34
        # p.34.4 (4-8 fps = 1.22-2.44 m/s) preserved as corroborating source.
        assert self.outlet["velocity_min_mps"] == pytest.approx(2.4)

    def test_velocity_aggregate_field_is_gone(self):
        # Subtask 41 (2026-05-13): the rule no longer carries a
        # ``velocity_aggregate`` field — it always scores against the
        # strongest detected band's p95 |U| (extractor-derived
        # ``attraction_velocity_mps`` scalar). Schema check that the
        # legacy field is absent so prompts / docs don't drift back to
        # citing it.
        assert "velocity_aggregate" not in self.outlet

    def test_provisional_flag_present_and_true(self):
        # Subtask 41: the width side remains engineering-convention; until
        # a source review fills that gap, the rule carries `_provisional`
        # so drivers can surface an asterisk note.
        assert self.outlet.get("_provisional") is True

    def test_width_factor_is_fork_length_relative(self):
        # Subtask 53 (2026-05-15): width threshold is now fork-length-relative.
        # The old `width_min_factor_slot_width: 1.0` (slot-width-relative,
        # physically impossible due to vena contracta) was replaced by
        # `width_min_fork_length_factor: 0.30` (NMFS-2023 §5.2.2.6
        # chinook minimum slot × Wang-2010 vena contracta cc=0.67 / FL).
        assert "width_min_factor_slot_width" not in self.outlet, (
            "retired field width_min_factor_slot_width must not be present"
        )
        assert self.outlet["width_min_fork_length_factor"] == pytest.approx(0.30)

    def test_comparator_is_AND(self):
        assert self.outlet["comparator"] == "AND"


# ── Subtask 28 (Z2): pocket_count_minimum rule ────────────────────────────────
#
# Subtask 28 retired the `design_max_in_pool` zone-aggregate /
# feature_predicate shape and replaced it with a count-based rule that
# consumes the Z1 strong-resting-pocket lasso output. Threshold value is
# sourced from `user_parameters.pool_count` (one biology-sized pocket per
# declared ladder pool).

import json as _json_for_schema
from pathlib import Path as _Path_for_schema

ADULT_PRODUCTION_THRESHOLDS_PATH = (
    _Path_for_schema(__file__).parent.parent
    / "knowledge" / "species" / "chinook" / "adult" / "thresholds.json"
)


def _adult_metrics_with_pockets(
    pockets: tuple = (),
    entrance_p95: float = 2.5,
    entrance_mean: float = 0.5,
) -> dict:
    """Build adult metrics with the Z1 pocket lasso output already populated.

    Subtask 28: the pool-side rule reads `metrics.pockets` (count) instead of
    `zones.pool_body.velocity_magnitude.mean`. This helper lets dispatch
    tests probe pass/fail bands on count without driving anything else.
    """
    m = _metrics(vmax=max(2.5, entrance_p95 * 1.05), vmean=0.4,
                 vp95=1.0, vp99=1.5, tkemax=1e-5, vortmax=0.5)
    m["zones"] = {
        "entrance": {"velocity_magnitude": {
            "min": 0.0, "max": entrance_p95 * 1.05,
            "mean": entrance_mean, "p50": entrance_mean,
            "p90": entrance_p95 * 0.95, "p95": entrance_p95,
            "p99": entrance_p95 * 1.02,
            "n_cells": 200, "is_uniform": False,
        }},
    }
    m["pockets"] = tuple(pockets)
    return m


def _stub_pocket(
    *,
    mean: float = 0.20,
    area_m2: float = 4.0,
    tier: str = "broader",
    validity: str = "valid",
) -> dict:
    """Minimum-viable pocket dict — count is what matters for Z2.

    Subtask 51: `tier` and `validity` are required fields on the pocket
    dict (the engine no longer defaults them). Default here matches the
    verdict-scored tier (broader / valid) so existing dispatch tests
    that built stubs without a tier keep producing count > 0.
    """
    return {
        "pocket_id": 1,
        "n_cells": 200,
        "cell_indices": tuple(range(200)),
        "centroid_xy": (1.0, 1.0),
        "bbox_xy": (0.0, 2.0, 0.0, 2.0),
        "area_m2": area_m2,
        "min_velocity_mps": 0.0,
        "mean_velocity_mps": mean,
        "max_velocity_mps": mean * 1.5,
        "min_wall_clearance_m": 0.20,
        "tier": tier,
        "validity": validity,
        "area_ratio_strong_to_broader": 0.16,
        "invalidity_reason": "",
    }


# ── Subtask 41: jet-stream attraction velocity (replace patch-mean) ───────────


class TestSubtask41JetStreamAttraction:
    """Subtask 41 (2026-05-13): patch_attraction rule now scores against the
    strongest detected band's p95 |U| (``attraction_velocity_mps``), not the
    patch-wide mean. Per-band p95s surface in the driver's location_hint for
    multi-band transparency. The ``_provisional: true`` flag on the rule
    appends an asterisk note to the location_hint.
    """

    USER_PARAMS: dict = {}

    def test_patch_attraction_uses_strongest_band_p95_not_patch_mean(self):
        """Synthetic patch with one strong band (p95 = 2.5) flanked by dead
        water (legacy patch-mean = 0.75). Old code (mean < 2.0) would FAIL;
        new code (strongest p95 ≥ 2.0) should PASS."""
        m = _adult_metrics_with_outlet_patch(
            attraction_velocity_mps=2.5,
            attraction_width_m=0.40,
            n_attraction_bands=1,
            band_p95_velocities_mps=(2.5,),
        )
        # The synthetic helper sets the legacy fields.velocity_magnitude.mean
        # = attraction_velocity_mps * 0.3 = 0.75 (well below 2.0). Under the
        # old patch-mean rule this fails; under the new rule it passes.
        assert m["patches"]["outlet"]["fields"]["velocity_magnitude"]["mean"] == \
            pytest.approx(0.75, abs=0.01)
        v = compute_verdict(
            m, ADULT_THRESHOLDS, sim_fidelity=0.7,
            user_parameters=self.USER_PARAMS,
        )
        d = next(x for x in v.drivers if x.threshold_name == "outlet_attraction")
        assert d.status == "passed"
        assert d.value == pytest.approx(2.5, abs=0.01)
        assert "strongest=2.50" in d.location_hint

    def test_patch_attraction_multi_band_picks_strongest(self):
        """Two bands, p95s = (1.5, 2.8). Strongest = 2.8 → passes the 2.0
        floor. location_hint includes both p95s for transparency."""
        m = _adult_metrics_with_outlet_patch(
            attraction_velocity_mps=2.8,  # ignored — band tuple takes over
            attraction_width_m=0.50,
            n_attraction_bands=2,
            band_p95_velocities_mps=(1.5, 2.8),
        )
        v = compute_verdict(
            m, ADULT_THRESHOLDS, sim_fidelity=0.7,
            user_parameters=self.USER_PARAMS,
        )
        d = next(x for x in v.drivers if x.threshold_name == "outlet_attraction")
        assert d.status == "passed"
        assert d.value == pytest.approx(2.8, abs=0.01)
        assert "band p95s: [1.50, 2.80]" in d.location_hint
        assert "strongest=2.80" in d.location_hint

    def test_patch_attraction_no_bands_fails_with_zero_velocity(self):
        """Patch where no cell exceeds velocity_min: extractor sets
        attraction_velocity_mps = 0.0 (mirroring the existing zero-width
        convention). Rule fails with margin -100%."""
        m = _adult_metrics_with_outlet_patch(
            attraction_velocity_mps=0.0,
            attraction_width_m=0.0,
            n_attraction_bands=0,
        )
        v = compute_verdict(
            m, ADULT_THRESHOLDS, sim_fidelity=0.7,
            user_parameters=self.USER_PARAMS,
        )
        d = next(x for x in v.drivers if x.threshold_name == "outlet_attraction")
        assert d.status == "failed"
        assert d.value == pytest.approx(0.0, abs=1e-9)
        assert d.margin_pct == pytest.approx(-100.0, abs=0.1)
        assert "no bands above velocity_min" in d.location_hint

    def test_patch_attraction_provisional_flag_asterisks_location_hint(self):
        """The production thresholds.json carries ``_provisional: true``
        (width side awaiting source review); the engine surfaces this as an
        asterisk note in the driver's location_hint."""
        m = _adult_metrics_with_outlet_patch(
            attraction_velocity_mps=2.5,
            attraction_width_m=0.40,
            n_attraction_bands=1,
        )
        v = compute_verdict(
            m, ADULT_THRESHOLDS, sim_fidelity=0.7,
            user_parameters=self.USER_PARAMS,
        )
        d = next(x for x in v.drivers if x.threshold_name == "outlet_attraction")
        assert (
            "*width threshold provisional, pending source review"
            in d.location_hint
        )

    # Subtask 43 (2026-05-13): the legacy ``test_band_p95_aligns_with_band_widths``
    # locked the contract of ``_detect_attraction_bands`` (the per-cell-
    # threshold band finder). That helper was replaced by
    # ``_detect_outlet_jet_via_stream`` which reads the shared
    # volumetric stream mask. The new contract is locked by
    # ``TestSubtask43SharedDetector`` below (4 cases covering stream→
    # outlet intersection, width semantics, no-stream-at-outlet, and
    # multi-component ordering).


# ── Subtask 43: shared-stream outlet jet detector ────────────────────────────


def _build_synthetic_jet_case(
    tmp_path,
    *,
    chamber_xmax: float = 5.0,
    chamber_ymax: float = 2.7,
    nx: int = 41, ny: int = 28,
    jet_specs: tuple = (),
    time_step: int = 500,
):
    """Build a synthetic case dir with volumetric ``VTK/case_<t>.vtk`` +
    outlet patch ``VTK/outlet/outlet_<t>.vtk``. Velocity field is a sum
    of Gaussian "jets" parametrised by (x_center, y_center, sigma,
    peak_v). Returns (case_dir, mesh_for_inspection).

    Subtask 43: used by the four ``TestSubtask43SharedDetector`` cases
    to drive the shared-stream detector through ``extract_patch_metrics``
    on a controlled topology.
    """
    import numpy as np
    import pyvista as pv

    pv.OFF_SCREEN = True

    case_dir = tmp_path
    x = np.linspace(0.0, chamber_xmax, nx)
    y = np.linspace(0.0, chamber_ymax, ny)
    z = np.array([0.0, 0.1])
    grid = pv.RectilinearGrid(x, y, z)
    cell_centers = grid.cell_centers().points  # (n_cells, 3)
    n_cells = grid.n_cells
    # Build velocity magnitude as the sum of Gaussian jet contributions.
    # All jets oriented streamwise (+x); cross-channel y modulates the
    # Gaussian envelope.
    scalars = np.zeros(n_cells, dtype=float)
    for (xc, yc, sigma, peak) in jet_specs:
        dist2 = (
            (cell_centers[:, 0] - xc) ** 2 + (cell_centers[:, 1] - yc) ** 2
        )
        scalars += peak * np.exp(-dist2 / (2 * sigma ** 2))
    # U vector (x-component carries the magnitude; y, z = 0).
    U = np.zeros((n_cells, 3))
    U[:, 0] = scalars
    grid.cell_data["U"] = U
    # Save as both cell-data and point-data so PolyData.sample finds it.
    grid_pt = grid.cell_data_to_point_data()
    pt_U = np.asarray(grid_pt.point_data["U"])
    grid.point_data["U"] = pt_U
    vtk_dir = case_dir / "VTK"
    vtk_dir.mkdir(parents=True, exist_ok=True)
    grid.save(vtk_dir / f"case_{time_step}.vtk")

    # Outlet patch — a 1-cell-thick strip at x = chamber_xmax. Use a
    # simple PolyData of quads for the patch cells.
    outlet_y_edges = y  # outlet patch cells span same y discretisation
    n_patch = len(outlet_y_edges) - 1
    # Cell centres for the patch — at x = chamber_xmax.
    patch_cell_yc = 0.5 * (outlet_y_edges[:-1] + outlet_y_edges[1:])
    # Build a vtkUnstructuredGrid with n_patch quads.
    points = np.zeros((n_patch * 4, 3))
    for i in range(n_patch):
        y0 = outlet_y_edges[i]
        y1 = outlet_y_edges[i + 1]
        points[i * 4 + 0] = [chamber_xmax, y0, 0.0]
        points[i * 4 + 1] = [chamber_xmax, y1, 0.0]
        points[i * 4 + 2] = [chamber_xmax, y1, 0.1]
        points[i * 4 + 3] = [chamber_xmax, y0, 0.1]
    cells = np.zeros((n_patch, 5), dtype=np.int64)
    cells[:, 0] = 4
    for i in range(n_patch):
        cells[i, 1:] = [i * 4 + 0, i * 4 + 1, i * 4 + 2, i * 4 + 3]
    cell_types = np.full(n_patch, pv.CellType.QUAD, dtype=np.uint8)
    patch = pv.UnstructuredGrid(cells.ravel(), cell_types, points)
    # Patch U: sample the volumetric field at the outlet cell centroids.
    patch_U = np.zeros((n_patch, 3))
    for (xc, yc, sigma, peak) in jet_specs:
        for i in range(n_patch):
            dx = chamber_xmax - xc
            dy = patch_cell_yc[i] - yc
            patch_U[i, 0] += peak * np.exp(-(dx * dx + dy * dy) / (2 * sigma ** 2))
    patch.cell_data["U"] = patch_U
    # Also put it on points (foamToVTK output convention).
    patch_pt = patch.cell_data_to_point_data()
    patch.point_data["U"] = np.asarray(patch_pt.point_data["U"])

    outlet_dir = vtk_dir / "outlet"
    outlet_dir.mkdir(parents=True, exist_ok=True)
    patch.save(outlet_dir / f"outlet_{time_step}.vtk")
    return case_dir


class TestSubtask43SharedDetector:
    """Subtask 43 (2026-05-13): outlet_attraction's inner detector reads
    the SAME volumetric stream mask the render plates draw, instead of
    a per-cell threshold against the biology floor. These tests pin the
    four contract points the spec calls out:

    1. A sub-floor jet (peak < 2.0) still produces non-zero
       ``attraction_velocity_mps`` — the v4 bug fix.
    2. Width = vertical-slice distance over outlet patch cells matched
       to the stream's y-extent.
    3. Stream upstream but not touching the outlet → 0.0/0.0/empty
       (preserves the "no findable attraction" path).
    4. Multi-component → strongest-first ordering; verdict scalar reads
       the dominant attraction signal.
    """

    def test_outlet_velocity_reads_stream_mask_not_floor_threshold(self, tmp_path):
        """One jet peaking at 1.4 m/s (sub-floor) at the outlet's x.
        Pre-subtask-43: ``attraction_velocity_mps = 0.0`` (no cell
        clears the 2.0 floor). Post-subtask-43: the stream mask captures
        the jet because the detection threshold is geometric
        (0.5 × max V), not biology-anchored. Expected non-zero p95.
        """
        from fishflow.metrics.extractor import extract_patch_metrics
        case = _build_synthetic_jet_case(
            tmp_path,
            jet_specs=((4.95, 1.0, 0.20, 1.4),),  # peak 1.4 m/s at outlet
        )
        ps = extract_patch_metrics(case, "outlet", time_step=500,
                                   velocity_min_mps=2.0)
        assert ps is not None
        # The peak Gaussian value at the outlet centre is 1.4; with the
        # Gaussian falloff the p95 is somewhat below — but emphatically
        # non-zero (the bug fix).
        assert ps.attraction_velocity_mps is not None
        assert ps.attraction_velocity_mps > 0.0, (
            f"sub-floor jet should produce non-zero p95, "
            f"got {ps.attraction_velocity_mps}"
        )
        # Sanity ceiling: must not exceed the synthesized peak.
        assert ps.attraction_velocity_mps <= 1.5
        assert ps.attraction_width_m is not None
        assert ps.attraction_width_m > 0.0

    def test_outlet_width_is_vertical_slice_distance(self, tmp_path):
        """A narrow jet at y_center=1.0 with sigma=0.10 stretches the
        attraction over a small y-range; ``attraction_width_m`` should
        equal the max-min y of the matched outlet cells (the spec's
        "distance between first and last cell in the vertical slice").
        """
        from fishflow.metrics.extractor import extract_patch_metrics
        case = _build_synthetic_jet_case(
            tmp_path,
            chamber_ymax=2.0, ny=21,  # 0.1 m cell pitch
            jet_specs=((4.95, 1.0, 0.10, 2.5),),  # tight jet at y=1.0
        )
        ps = extract_patch_metrics(case, "outlet", time_step=500,
                                   velocity_min_mps=2.0)
        assert ps is not None
        # Width should be small (Gaussian sigma 0.10 → stream mask spans
        # a few cells around y=1.0). Just assert it's bounded and
        # non-zero; exact value depends on grid resolution + 0.5× max
        # threshold.
        assert ps.attraction_width_m is not None
        assert 0.0 < ps.attraction_width_m < 1.0, (
            f"expected sub-meter slice width, got {ps.attraction_width_m}"
        )
        # And the width should match max(y_matched) - min(y_matched) for
        # the single-component case (per band_widths_m[0]).
        assert len(ps.band_widths_m) == 1
        assert ps.band_widths_m[0] == pytest.approx(
            ps.attraction_width_m, abs=1e-6,
        )

    def test_outlet_width_zero_when_stream_misses_outlet(self, tmp_path):
        """Stream exists upstream (e.g. at x=1.5) but doesn't reach the
        outlet (x=5.0). Expected: 0.0/0.0/empty — biology-correct ("no
        jet detected at the outlet face")."""
        from fishflow.metrics.extractor import extract_patch_metrics
        case = _build_synthetic_jet_case(
            tmp_path,
            jet_specs=((1.5, 1.0, 0.15, 3.0),),  # strong jet upstream only
        )
        ps = extract_patch_metrics(case, "outlet", time_step=500,
                                   velocity_min_mps=2.0)
        assert ps is not None
        assert ps.attraction_velocity_mps == 0.0
        assert ps.attraction_width_m == 0.0
        assert ps.n_attraction_bands == 0
        assert ps.band_widths_m == ()
        assert ps.band_p95_velocities_mps == ()

    def test_outlet_multi_component_picks_strongest(self, tmp_path):
        """Two disconnected jets both touch the outlet at non-overlapping
        y-ranges. Expected: ``attraction_velocity_mps`` = strongest
        component's p95; ``band_p95_velocities_mps`` strongest-first."""
        from fishflow.metrics.extractor import extract_patch_metrics
        case = _build_synthetic_jet_case(
            tmp_path,
            chamber_ymax=3.0, ny=31,
            jet_specs=(
                (4.95, 0.7, 0.20, 1.2),   # weaker jet at y≈0.7
                (4.95, 2.3, 0.20, 1.6),   # STRONGER jet at y≈2.3
            ),
        )
        ps = extract_patch_metrics(case, "outlet", time_step=500,
                                   velocity_min_mps=2.0)
        assert ps is not None
        # At least 1 component matched (the strong one); the weaker jet
        # may or may not survive the 0.5 × max_V stream threshold
        # depending on whether its peak (1.2) clears 0.5 × 1.6 = 0.8.
        # 1.2 > 0.8 → both should survive.
        assert ps.n_attraction_bands is not None
        assert ps.n_attraction_bands >= 1
        # Strongest-first: band_p95_velocities_mps[0] is the max.
        assert ps.band_p95_velocities_mps[0] == max(
            ps.band_p95_velocities_mps
        )
        # attraction_velocity_mps equals the strongest p95.
        assert ps.attraction_velocity_mps == pytest.approx(
            ps.band_p95_velocities_mps[0], abs=1e-6,
        )
        # If both components survived, verify ordering (descending p95).
        if len(ps.band_p95_velocities_mps) >= 2:
            assert (
                ps.band_p95_velocities_mps[0]
                >= ps.band_p95_velocities_mps[1]
            )
            # The strongest jet was at y=2.3 with peak 1.6; verdict scalar
            # should track that, not the weaker y=0.7 / 1.2 jet.
            assert ps.attraction_velocity_mps > 1.0


# ── Schema: pocket_count_minimum on production thresholds.json ────────────────

class TestPocketCountMinimumSchema:
    """Subtask 28 schema pin: production thresholds.json declares
    `pocket_count_minimum` with rule_kind=pocket_count, value sourced from
    user_parameters, and the lasso's velocity ceiling under filter_params.
    """

    @classmethod
    def setup_class(cls):
        cls.thresholds = _json_for_schema.loads(
            ADULT_PRODUCTION_THRESHOLDS_PATH.read_text(encoding="utf-8")
        )
        cls.pocket = (
            cls.thresholds["velocity_thresholds_mps"]["pocket_count_minimum"]
        )

    def test_pocket_rule_kind_is_pocket_count(self):
        assert self.pocket["rule_kind"] == "pocket_count"

    def test_pocket_value_source_points_at_user_parameters(self):
        assert self.pocket["value_source"] == "user_parameters.biological_pool_count"

    def test_pocket_comparator_is_geq(self):
        assert self.pocket["comparator"] == ">="

    def test_pocket_filter_params_carry_lasso_velocity_ceiling(self):
        # Lasso ceiling lives under filter_params; relocated from the legacy
        # `design_max_in_pool.value` slot in subtask 28.
        fp = self.pocket["filter_params"]
        assert "pocket_velocity_max_mps" in fp
        assert fp["pocket_velocity_max_mps"] == pytest.approx(0.30)

    def test_pocket_no_legacy_design_max_in_pool_block(self):
        # The legacy zone-aggregate rule must be retired — drift should
        # surface here.
        assert "design_max_in_pool" not in self.thresholds["velocity_thresholds_mps"]

    def test_no_legacy_attraction_flow_min_block(self):
        # Subtask 29 (Z3): the prior `attraction_flow_min` feature_predicate
        # rule was retired. Drift should surface here.
        assert "attraction_flow_min" not in self.thresholds["velocity_thresholds_mps"]


# ── Dispatch: count semantics ────────────────────────────────────────────────

class TestPocketCountMinimumDispatch:
    """Engine dispatch for `rule_kind: pocket_count`. Constructs synthetic
    CaseMetrics-shaped dicts with hand-crafted pocket entries — no PyVista,
    no VTK file — so the count semantics can be tested in isolation.
    """

    @classmethod
    def setup_class(cls):
        cls.thresholds = _json_for_schema.loads(
            ADULT_PRODUCTION_THRESHOLDS_PATH.read_text(encoding="utf-8")
        )

    def test_count_meets_threshold_passes(self):
        # 2 pockets detected, pool_count = 2 → equal → passed (count is integer-valued).
        m = _adult_metrics_with_pockets(
            pockets=(_stub_pocket(), _stub_pocket()),
        )
        v = compute_verdict(
            m, self.thresholds, sim_fidelity=0.7,
            user_parameters={"biological_pool_count": 2},
        )
        pocket = next(d for d in v.drivers
                      if d.threshold_name == "pocket_count_minimum")
        assert pocket.status == "passed"
        assert pocket.value == pytest.approx(2.0)
        assert pocket.threshold_value == pytest.approx(2.0)
        assert pocket.rule_kind == "pocket_count"
        assert pocket.units == "count"
        assert pocket.zone_name is None  # flat-count rule, no zone attribution

    def test_count_below_threshold_fails(self):
        # 1 pocket, pool_count = 2 → below → failed (margin -50%).
        m = _adult_metrics_with_pockets(pockets=(_stub_pocket(),))
        v = compute_verdict(
            m, self.thresholds, sim_fidelity=0.7,
            user_parameters={"biological_pool_count": 2},
        )
        pocket = next(d for d in v.drivers
                      if d.threshold_name == "pocket_count_minimum")
        assert pocket.status == "failed"
        assert pocket.value == pytest.approx(1.0)
        assert pocket.margin_pct == pytest.approx(-50.0)

    def test_count_well_above_threshold_passes_cleanly(self):
        # 4 pockets, pool_count = 2 → margin +100%.
        m = _adult_metrics_with_pockets(
            pockets=tuple(_stub_pocket() for _ in range(4)),
        )
        v = compute_verdict(
            m, self.thresholds, sim_fidelity=0.7,
            user_parameters={"biological_pool_count": 2},
        )
        pocket = next(d for d in v.drivers
                      if d.threshold_name == "pocket_count_minimum")
        assert pocket.status == "passed"
        assert pocket.value == pytest.approx(4.0)
        assert pocket.margin_pct == pytest.approx(100.0)

    def test_zero_pockets_decisive_failure(self):
        # No pockets detected at all but pool_count > 0 → failed.
        m = _adult_metrics_with_pockets(pockets=())
        v = compute_verdict(
            m, self.thresholds, sim_fidelity=0.7,
            user_parameters={"biological_pool_count": 1},
        )
        pocket = next(d for d in v.drivers
                      if d.threshold_name == "pocket_count_minimum")
        assert pocket.status == "failed"
        assert pocket.value == pytest.approx(0.0)
        assert pocket.margin_pct == pytest.approx(-100.0)

    # ── Backwards-compat / unassessed paths ─────────────────────────────

    def test_user_parameters_missing_routes_to_unassessed(self):
        # No user_parameters → required `pool_count` not supplied → unassessed.
        m = _adult_metrics_with_pockets(pockets=(_stub_pocket(),))
        v = compute_verdict(m, self.thresholds, sim_fidelity=0.7)
        threshold_names = {d.threshold_name for d in v.drivers}
        assert "pocket_count_minimum" not in threshold_names
        assert any(
            "pocket_count_minimum not assessed" in u
            and "biological_pool_count" in u
            for u in v.unassessed_thresholds
        )

    def test_pockets_missing_from_metrics_routes_to_unassessed(self):
        # `metrics.pockets` not produced (extractor wasn't given thresholds +
        # user_parameters) → unassessed rather than silent fail.
        m = _adult_metrics_with_pockets(pockets=())
        del m["pockets"]
        v = compute_verdict(
            m, self.thresholds, sim_fidelity=0.7,
            user_parameters={"biological_pool_count": 2},
        )
        threshold_names = {d.threshold_name for d in v.drivers}
        assert "pocket_count_minimum" not in threshold_names
        assert any(
            "pocket_count_minimum not assessed" in u
            and "metrics.pockets" in u
            for u in v.unassessed_thresholds
        )

    def test_metric_label_surfaces_count_vs_user_parameter(self):
        m = _adult_metrics_with_pockets(pockets=(_stub_pocket(),))
        v = compute_verdict(
            m, self.thresholds, sim_fidelity=0.7,
            user_parameters={"biological_pool_count": 1},
        )
        pocket = next(d for d in v.drivers
                      if d.threshold_name == "pocket_count_minimum")
        assert pocket.metric == "pockets__count_vs_biological_pool_count"


# ── Subtask 50 (2026-05-14): generalized _provisional asterisk + schema pins ──


class TestSubtask50ProvisionalFlag:
    """Subtask 50 audit landed two pieces:

    1. A schema invariant — every adult-chinook rule whose `confidence` is
       `low` or `low-medium` carries `_provisional: true`. The audit's
       reasoning is "low/low-medium confidence means we don't have a
       peer-reviewed anchor we trust enough to score against without a
       caveat surfaced in the driver's location_hint."  This test pins the
       invariant so future drift (a confidence drop without the matching
       flag) surfaces immediately.

    2. A dispatcher invariant — the asterisk note now fires for any rule
       carrying `_provisional: true`, not just for the subtask 41
       patch_attraction rule. This dispatch test exercises the generalized
       firing path on a vfat-shape rule (`vorticity_threshold_per_s`),
       which routes through `_score_vfat`, not the `_evaluate_patch_attraction`
       path the existing subtask 41 test covers.
    """

    @classmethod
    def setup_class(cls):
        cls.thresholds = _json_for_schema.loads(
            ADULT_PRODUCTION_THRESHOLDS_PATH.read_text(encoding="utf-8")
        )

    # ── Schema invariant ───────────────────────────────────────────────────

    def test_low_confidence_rules_carry_provisional_flag(self):
        """Walk every rule block in the adult thresholds.json; any rule with
        confidence in {'low', 'low-medium'} must carry _provisional: true.

        Rules with `_placeholder_note` (metric not yet computed) are
        exempt — they don't drive verdicts.
        """
        offending = []
        # Walk the top-level threshold-category dicts (velocity_thresholds_mps,
        # turbulence_thresholds, etc.). Each contains rule blocks keyed by
        # rule name.
        SKIP_TOP_LEVEL_KEYS = {
            "species", "scientific_name", "life_stage",
            "size_assumptions", "version", "review_status",
            "verdict_rules",
        }
        for category, rules in self.thresholds.items():
            if category in SKIP_TOP_LEVEL_KEYS:
                continue
            if not isinstance(rules, dict):
                continue
            for rule_name, rule_obj in rules.items():
                if not isinstance(rule_obj, dict):
                    continue
                if "_placeholder_note" in rule_obj:
                    # metric not yet computed; rule doesn't drive verdicts
                    continue
                confidence = rule_obj.get("confidence")
                if confidence not in ("low", "low-medium"):
                    continue
                if not rule_obj.get("_provisional"):
                    offending.append(
                        f"{category}.{rule_name} "
                        f"(confidence={confidence!r}, _provisional={rule_obj.get('_provisional')!r})"
                    )
        assert not offending, (
            "Every low / low-medium confidence rule must carry "
            "_provisional: true (subtask 50 schema invariant). Offending: "
            + ", ".join(offending)
        )

    def test_provisional_rules_at_audit_lock_time(self):
        """Audit-lock-time provisional set. Subtask 50 (2026-05-14) initial
        audit landed four newly-provisional + the pre-existing
        outlet_attraction. Subtask 51 (2026-05-14, same date) added
        `pocket_count_minimum` (provisional for the area-ratio cutoff
        specifically; tier-target decision has citation backing). Subtask
        52 (2026-05-14, same date) RESOLVED `vorticity_threshold_per_s`
        via the clean Webb-Cotel-2010 PDF — provisional flag retired, value
        revised 8.0 → 10.0, source = "Webb-Cotel-2010"; rule no longer
        carries `_provisional: true` and is removed from this expected set.
        Subtask 54 (2026-05-15) RESOLVED `min_swimming_depth` via USFWS-2024
        Table 1 (citing Matica 2020) — value revised 0.60 → 0.37 m, source
        reattributed from engineering-convention to USFWS-2024; rule no
        longer carries `_provisional: true`.

        Pin the audit-lock state so future additions / removals surface as
        a deliberate edit rather than silent drift.
        """
        expected = {
            ("turbulence_thresholds", "tke_tolerable_max"),
            ("energy_budget", "fishway_traversal_burst_count_max"),
            ("velocity_thresholds_mps", "outlet_attraction"),
            ("velocity_thresholds_mps", "pocket_count_minimum"),
        }
        observed = set()
        for category, rules in self.thresholds.items():
            if not isinstance(rules, dict):
                continue
            for rule_name, rule_obj in rules.items():
                if isinstance(rule_obj, dict) and rule_obj.get("_provisional"):
                    observed.add((category, rule_name))
        assert observed == expected, (
            f"Provisional rule set drift: expected {sorted(expected)}, "
            f"observed {sorted(observed)}"
        )

    # ── Dispatcher invariant ───────────────────────────────────────────────

    def test_vfat_rule_fires_generalized_asterisk_when_provisional(self):
        """Confirm the asterisk-firing code path is alive for vfat-shape
        rules (routed through `_score_vfat`). Subtask 52 retired the
        `_provisional` flag on the production `vorticity_threshold_per_s`
        (Webb-Cotel-2010 anchor), so this test exercises the path with a
        synthetic threshold that explicitly carries `_provisional: true`.
        Parallels `test_legacy_rule_fires_generalized_asterisk_when_provisional`
        for the legacy (max/p95/p99) shape.
        """
        synthetic_thresholds = {
            "turbulence_thresholds": {
                # vfat-shape rule (routes through _score_vfat). Mirrors the
                # juvenile JUVENILE_THRESHOLDS shape but flagged provisional.
                "vorticity_threshold_per_s": {
                    "value": 5.0, "units": "1/s",
                    "source": "engineering-convention",
                    "confidence": "low",
                    "_provisional": True,
                },
            },
        }
        m = _metrics(vmax=0.2)
        m["vorticity_magnitude"]["values"] = _vort_values_passing_vfat()
        v = compute_verdict(m, synthetic_thresholds, sim_fidelity=0.7)
        vort = next(
            d for d in v.drivers
            if d.threshold_name == "vorticity_threshold_per_s"
        )
        assert "*threshold provisional, pending source review" in vort.location_hint, (
            f"Generalized asterisk did not fire on vfat-shape provisional rule. "
            f"location_hint was: {vort.location_hint!r}"
        )

    def test_vorticity_threshold_sourced_to_webb_cotel_2010(self):
        """Subtask 52 schema pin: the production
        `turbulence_thresholds.vorticity_threshold_per_s` rule is
        sourced to Webb-Cotel-2010 (no longer engineering-convention,
        no longer carries _provisional). Catches future regressions
        where the citation drifts back.
        """
        rule = (
            self.thresholds["turbulence_thresholds"]
                            ["vorticity_threshold_per_s"]
        )
        assert rule["source"] == "Webb-Cotel-2010"
        # _provisional retired by subtask 52
        assert not rule.get("_provisional"), (
            f"vorticity_threshold_per_s should not carry _provisional after "
            f"subtask 52, got {rule.get('_provisional')!r}"
        )
        # Value is the Webb-Cotel literal under interpretation (a)
        assert rule["value"] == 10.0
        # Confidence raised to medium (was low at subtask 50 lock)
        assert rule["confidence"] == "medium"

    def test_legacy_rule_fires_generalized_asterisk_when_provisional(self):
        """Parallel test on a legacy (max/p95/p99-shape) rule. The
        production thresholds don't have a `_provisional: true` legacy rule
        today (the four newly-flagged rules are vfat, vfat, pocket_count-
        scoped, and a depth rule that today routes to unassessed because
        depth metric extraction isn't engine-active). Use a synthetic
        threshold block to exercise the `_score_legacy` path with
        `_provisional: true` and confirm the helper fires there too.
        """
        synthetic_thresholds = {
            "velocity_thresholds_mps": {
                # Single-cell max comparison — routes through _score_legacy
                "burst_swim_max": {
                    "value": 6.7, "units": "m/s",
                    "source": "engineering-convention",
                    "confidence": "low",
                    "_provisional": True,
                }
            }
        }
        m = _metrics(vmax=2.0)
        v = compute_verdict(m, synthetic_thresholds, sim_fidelity=0.7)
        burst = next(
            d for d in v.drivers if d.threshold_name == "burst_swim_max"
        )
        assert "*threshold provisional, pending source review" in burst.location_hint

    def test_non_provisional_legacy_rule_omits_asterisk(self):
        """Negative test: a legacy rule WITHOUT `_provisional` produces a
        clean location_hint with no asterisk note. Catches future
        regressions where the helper might fire unconditionally.
        """
        synthetic_thresholds = {
            "velocity_thresholds_mps": {
                "burst_swim_max": {
                    "value": 6.7, "units": "m/s",
                    "source": "Bell-1991 §6 Exhibit A p.6.3",
                    "confidence": "high",
                    # Deliberately no _provisional field
                }
            }
        }
        m = _metrics(vmax=2.0)
        v = compute_verdict(m, synthetic_thresholds, sim_fidelity=0.7)
        burst = next(
            d for d in v.drivers if d.threshold_name == "burst_swim_max"
        )
        assert "provisional" not in burst.location_hint.lower()
