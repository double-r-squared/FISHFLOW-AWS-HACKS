"""Unit tests for fishflow.biology.recommendation_arithmetic (subtask 13).

Pin: linear-scaling formulas for each supported parameter, the four envelope
states (within / exceeds_max / exceeds_min / envelope_unknown), the
slope-is-advisory-only path, the unit-scan drift warning, and side-effect
projection.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from fishflow.biology.recommendation_arithmetic import (
    ParameterChangeResult,
    ShadowDriverFlip,
    ShadowVerdictResult,
    compose_recommendations,
    compute_parameter_change,
    compute_shadow_verdict,
    _project_metrics_linearly,
    _resolve_metric_path,
)


GEOMETRY = {
    "parameters": {
        "discharge_cms": {"min": 0.05, "max": 1.5},
        "slot_width_m": {"min": 0.10, "max": 0.60},
        "pool_width_m": {"min": 0.8, "max": 4.0},
        "water_depth_m": {"min": 0.5, "max": 2.5},
    }
}

# Slimmed metrics dict matching what biology._metrics_to_dict produces.
def _metrics(v_whole_mean=0.32, v_whole_p95=0.52, v_entrance_mean=0.26,
            v_pool_body_mean=0.33):
    return {
        "velocity_magnitude": {
            "min": 0.0, "max": 1.0,
            "mean": v_whole_mean, "p50": v_whole_mean,
            "p90": v_whole_p95 * 0.95, "p95": v_whole_p95, "p99": v_whole_p95 * 1.1,
            "n_cells": 1000, "is_uniform": False,
        },
        "zones": {
            "entrance": {
                "velocity_magnitude": {
                    "mean": v_entrance_mean, "p50": v_entrance_mean,
                    "p95": v_entrance_mean * 1.3, "n_cells": 200,
                }
            },
            "pool_body": {
                "velocity_magnitude": {
                    "mean": v_pool_body_mean, "p50": v_pool_body_mean,
                    "p95": v_pool_body_mean * 1.3, "n_cells": 800,
                }
            },
        },
    }


# ── Discharge formula ─────────────────────────────────────────────────────────

class TestDischargeFormula:

    def test_increase_within_envelope(self):
        intent = {
            "kind": "parameter_change", "parameter": "discharge_cms",
            "direction": "increase",
            "rationale": "raise sustained velocity to threshold",
            "target_metric_path": "velocity_magnitude.p95",
            "target_metric_value": 0.46,
            "target_metric_threshold_name": "sustained_swim_max",
        }
        # Q_new = 0.25 * (0.46 / 0.52) = 0.221 — within envelope
        r = compute_parameter_change(
            intent,
            current_parameters={"discharge_cms": 0.25},
            metrics=_metrics(v_whole_p95=0.52),
            geometry_metadata=GEOMETRY,
            thresholds={},
        )
        assert r.envelope_status == "within"
        assert r.proposed_value == pytest.approx(0.221, abs=0.005)
        assert r.feasible is True
        assert "Within geometry envelope" in r.text

    def test_audit_case_exceeds_max(self):
        """The exact failure mode from reports/sad-1778028054-report/_audit_note.md.
        Q=0.5, V_entrance_mean=0.26, target=1.2 → Q_new=2.31 m³/s, exceeds 1.5.
        """
        intent = {
            "kind": "parameter_change", "parameter": "discharge_cms",
            "direction": "increase",
            "rationale": "guide adults into the structure",
            "target_metric_path": "zones.entrance.velocity_magnitude.mean",
            "target_metric_value": 1.2,
            "target_metric_threshold_name": "attraction_flow_min",
        }
        r = compute_parameter_change(
            intent,
            current_parameters={"discharge_cms": 0.5},
            metrics=_metrics(v_entrance_mean=0.26),
            geometry_metadata=GEOMETRY,
            thresholds={},
        )
        assert r.envelope_status == "exceeds_max"
        assert r.proposed_value == pytest.approx(2.308, abs=0.01)
        assert r.envelope_max == 1.5
        assert r.feasible is False
        assert "operationally infeasible" in r.text
        assert "operationally feasible" not in r.text  # the hallucinated phrasing
        # Secondary projection at envelope max should land short of target.
        # V_entrance at Q=1.5: scales as Q ratio = 1.5/0.5 = 3 → 0.26 × 3 = 0.78
        assert "envelope max" in r.text
        assert "0.78" in r.text

    def test_envelope_unknown_path(self):
        """No envelope declared → envelope_status='envelope_unknown', warning emitted."""
        intent = {
            "kind": "parameter_change", "parameter": "discharge_cms",
            "direction": "increase",
            "rationale": "x",
            "target_metric_path": "velocity_magnitude.p95",
            "target_metric_value": 0.46,
        }
        r = compute_parameter_change(
            intent,
            current_parameters={"discharge_cms": 0.25},
            metrics=_metrics(v_whole_p95=0.52),
            geometry_metadata={"parameters": {}},  # no envelope
            thresholds={},
        )
        assert r.envelope_status == "envelope_unknown"
        assert r.feasible is False
        assert any("declares no envelope" in w for w in r.warnings)
        assert "operational feasibility cannot be verified" in r.text

    def test_decrease_below_envelope(self):
        """Lowering Q to below env_min → exceeds_min."""
        intent = {
            "kind": "parameter_change", "parameter": "discharge_cms",
            "direction": "decrease",
            "rationale": "x",
            "target_metric_path": "velocity_magnitude.p95",
            "target_metric_value": 0.05,  # very small target
        }
        # Q_new = 0.25 * (0.05 / 0.52) = 0.024 — below env_min 0.05
        r = compute_parameter_change(
            intent,
            current_parameters={"discharge_cms": 0.25},
            metrics=_metrics(v_whole_p95=0.52),
            geometry_metadata=GEOMETRY,
            thresholds={},
        )
        assert r.envelope_status == "exceeds_min"
        assert r.feasible is False
        assert "Below geometry envelope" in r.text


# ── Inverse-dimension formulas (slot/pool_width/water_depth) ──────────────────

class TestInverseDimensionFormula:

    def test_slot_width_decrease_velocity(self):
        """V_target < V_current → widen the slot (cross-section relation).
        slot_new = 0.30 × (0.52 / 0.46) = 0.339 — within envelope.
        """
        intent = {
            "kind": "parameter_change", "parameter": "slot_width_m",
            "direction": "increase",
            "rationale": "widen slot to drop sustained velocity",
            "target_metric_path": "velocity_magnitude.p95",
            "target_metric_value": 0.46,
            "target_metric_threshold_name": "sustained_swim_max",
        }
        r = compute_parameter_change(
            intent,
            current_parameters={"slot_width_m": 0.30},
            metrics=_metrics(v_whole_p95=0.52),
            geometry_metadata=GEOMETRY,
            thresholds={},
        )
        assert r.envelope_status == "within"
        assert r.proposed_value == pytest.approx(0.339, abs=0.005)
        assert "1/slot_width_m" in r.text  # formula description present

    def test_pool_width_exceeds_envelope(self):
        """Widen pool too far → exceeds_max."""
        intent = {
            "kind": "parameter_change", "parameter": "pool_width_m",
            "direction": "increase", "rationale": "x",
            "target_metric_path": "velocity_magnitude.p95",
            "target_metric_value": 0.05,  # very small target
        }
        # pool_new = 1.5 × (0.52 / 0.05) = 15.6 — way over env_max 4.0
        r = compute_parameter_change(
            intent,
            current_parameters={"pool_width_m": 1.5},
            metrics=_metrics(v_whole_p95=0.52),
            geometry_metadata=GEOMETRY,
            thresholds={},
        )
        assert r.envelope_status == "exceeds_max"


# ── Slope is advisory ─────────────────────────────────────────────────────────

class TestSlopeAdvisory:

    def test_slope_intent_routes_to_advisory_text(self):
        intents = [{
            "kind": "parameter_change", "parameter": "slope_pct",
            "direction": "increase", "rationale": "more head per pool",
            "target_metric_path": "velocity_magnitude.p95",
            "target_metric_value": 0.5,
        }]
        texts, results, warnings = compose_recommendations(
            intents, current_parameters={"slope_pct": 0.0},
            metrics=_metrics(), geometry_metadata=GEOMETRY, thresholds={},
        )
        assert results == []  # no parameter_change result built
        assert any("non-linear" in t for t in texts)
        assert any("[geometry_review]" in t for t in texts)


# ── Unit-scan drift warning ───────────────────────────────────────────────────

class TestUnitScan:

    def test_rationale_with_forbidden_units_warns(self):
        intent = {
            "kind": "parameter_change", "parameter": "discharge_cms",
            "direction": "increase",
            "rationale": "set Q to 2.31 m³/s for adult attraction",  # FORBIDDEN
            "target_metric_path": "zones.entrance.velocity_magnitude.mean",
            "target_metric_value": 1.2,
        }
        r = compute_parameter_change(
            intent,
            current_parameters={"discharge_cms": 0.5},
            metrics=_metrics(v_entrance_mean=0.26),
            geometry_metadata=GEOMETRY, thresholds={},
        )
        assert any("rationale text contained" in w for w in r.warnings)
        # The math itself is still computed correctly — the warning is signal
        # back to Nate, not a block.
        assert r.proposed_value == pytest.approx(2.308, abs=0.01)


# ── Compose top-level: advisory passthrough + warning aggregation ─────────────

class TestComposeRecommendations:

    def test_advisory_passthrough(self):
        intents = [
            {"kind": "advisory", "category": "biologist_review",
             "rationale": "verify thresholds against new NMFS errata"},
        ]
        texts, results, warnings = compose_recommendations(
            intents, current_parameters={}, metrics=_metrics(),
            geometry_metadata=GEOMETRY, thresholds={},
        )
        assert len(texts) == 1
        assert "[biologist_review]" in texts[0]
        assert "NMFS" in texts[0]
        assert results == []

    def test_unknown_kind_logged(self):
        intents = [{"kind": "made_up_kind", "rationale": "x"}]
        texts, results, warnings = compose_recommendations(
            intents, current_parameters={}, metrics=_metrics(),
            geometry_metadata=GEOMETRY, thresholds={},
        )
        assert texts == []
        assert any("unknown recommendation kind" in w for w in warnings)


# ── Side-effect projection ────────────────────────────────────────────────────

class TestSideEffects:

    def test_q_change_reports_pool_body_scaling(self):
        intent = {
            "kind": "parameter_change", "parameter": "discharge_cms",
            "direction": "increase", "rationale": "x",
            "target_metric_path": "zones.entrance.velocity_magnitude.mean",
            "target_metric_value": 1.2,
        }
        r = compute_parameter_change(
            intent,
            current_parameters={"discharge_cms": 0.5},
            metrics=_metrics(v_entrance_mean=0.26, v_pool_body_mean=0.33),
            geometry_metadata=GEOMETRY, thresholds={},
        )
        # pool_body mean V should scale by 1.2/0.26 ≈ 4.62 → 0.33 → 1.524
        assert any("pool_body" in s and "1.5" in s for s in r.side_effects)
        # Should NOT appear as a side effect on the controlled metric itself
        assert all("entrance" not in s or "pool_body" in s for s in r.side_effects)

    def test_p95_target_narrates_p95_across_zones(self):
        """Subtask 17: when target_metric_path ends in `.p95` (the new shape
        for adult attraction_flow_min after subtask 16), narration uses .p95
        for every zone — not .mean — so the user sees side effects in the
        same statistic the rule consumes.
        """
        intent = {
            "kind": "parameter_change", "parameter": "discharge_cms",
            "direction": "increase", "rationale": "lift the entrance slot jet",
            "target_metric_path": "zones.entrance.velocity_magnitude.p95",
            "target_metric_value": 2.0,
            "target_metric_threshold_name": "attraction_flow_min",
        }
        # _metrics() default: entrance.p95 = 0.26 * 1.3 = 0.338,
        #                     pool_body.p95 = 0.33 * 1.3 = 0.429,
        #                     whole.p95 = 0.52
        r = compute_parameter_change(
            intent,
            current_parameters={"discharge_cms": 0.5},
            metrics=_metrics(v_entrance_mean=0.26, v_pool_body_mean=0.33,
                             v_whole_p95=0.52),
            geometry_metadata=GEOMETRY, thresholds={},
        )
        # Narration uses P95 (uppercase per the formatter), not mean
        assert any("P95" in s for s in r.side_effects), (
            f"expected P95 narration, got: {r.side_effects!r}"
        )
        # The controlled metric (zones.entrance.velocity_magnitude.p95) is
        # skipped from the side-effects list
        assert all(not (s.startswith("entrance ") and "P95" in s)
                   for s in r.side_effects)
        # Other zones DO appear with P95
        assert any(s.startswith("pool_body P95 ") for s in r.side_effects)
        # And "mean" is not narrated when target stat is p95
        assert not any(" mean V scales " in s for s in r.side_effects)

    def test_mean_target_narrates_mean_legacy_behavior(self):
        """Sanity: legacy `.mean` targets still narrate `.mean` (subtask 17 is
        backwards-compatible with the prior calling convention)."""
        intent = {
            "kind": "parameter_change", "parameter": "discharge_cms",
            "direction": "increase", "rationale": "x",
            "target_metric_path": "zones.entrance.velocity_magnitude.mean",
            "target_metric_value": 1.2,
        }
        r = compute_parameter_change(
            intent,
            current_parameters={"discharge_cms": 0.5},
            metrics=_metrics(v_entrance_mean=0.26, v_pool_body_mean=0.33),
            geometry_metadata=GEOMETRY, thresholds={},
        )
        assert any(" mean V scales " in s for s in r.side_effects)
        assert not any("P95" in s for s in r.side_effects)


# ── Replay against existing assess JSONs (subtask 13 acceptance criteria) ─────

ASSESS_DIR = Path(__file__).parent.parent / "logs" / "assess"
GEOMETRY_PATH = (
    Path(__file__).parent.parent
    / "knowledge" / "templates" / "vertical_slot" / "geometry_metadata.json"
)


# ── Subtask 14: shadow-verdict on projected metrics ──────────────────────────

class TestProjectMetricsLinearly:

    def test_velocity_scales_whole_domain_and_zones(self):
        m = _metrics(v_whole_mean=0.30, v_whole_p95=0.50,
                    v_entrance_mean=0.20, v_pool_body_mean=0.40)
        projected, unreliable = _project_metrics_linearly(m, velocity_scale=2.0)
        assert projected["velocity_magnitude"]["mean"] == pytest.approx(0.60)
        assert projected["velocity_magnitude"]["p95"] == pytest.approx(1.00)
        assert projected["zones"]["entrance"]["velocity_magnitude"]["mean"] == pytest.approx(0.40)
        assert projected["zones"]["pool_body"]["velocity_magnitude"]["mean"] == pytest.approx(0.80)
        # Original dict not mutated
        assert m["velocity_magnitude"]["mean"] == pytest.approx(0.30)

    def test_non_velocity_fields_left_alone_and_listed_unreliable(self):
        m = _metrics()
        # Inject a TKE field at the whole-domain level
        m["turbulent_kinetic_energy"] = {
            "mean": 0.001, "max": 0.01, "p95": 0.005,
            "n_cells": 1000, "is_uniform": False,
        }
        # And in a zone
        m["zones"]["pool_body"]["turbulent_kinetic_energy"] = {
            "mean": 0.0008, "p95": 0.004, "n_cells": 800, "is_uniform": False,
        }
        projected, unreliable = _project_metrics_linearly(m, velocity_scale=3.0)
        # Untouched values
        assert projected["turbulent_kinetic_energy"]["mean"] == pytest.approx(0.001)
        assert projected["turbulent_kinetic_energy"]["p95"] == pytest.approx(0.005)
        assert projected["zones"]["pool_body"]["turbulent_kinetic_energy"]["mean"] == pytest.approx(0.0008)
        # Listed as unreliable
        assert "turbulent_kinetic_energy" in unreliable
        assert "zones.pool_body.turbulent_kinetic_energy" in unreliable


class TestShadowVerdict:

    def _juvenile_thresholds(self):
        return {
            "velocity_thresholds_mps": {
                "burst_swim_max": {"value": 2.13, "units": "m/s",
                                    "source": "Bell-1991", "confidence": "medium"},
                "design_max_in_slot": {"value": 1.5, "units": "m/s",
                                        "source": "NMFS-2023", "confidence": "medium"},
                "sustained_swim_max": {"value": 0.46, "units": "m/s",
                                        "source": "Bell-1991", "confidence": "medium"},
            }
        }

    def test_decrease_q_resolves_sustained_swim(self):
        # vp95 = 0.524 currently; scale 0.877 → 0.46 → flips fail→pass.
        m = _metrics(v_whole_mean=0.20, v_whole_p95=0.524)
        sv = compute_shadow_verdict(
            actual_metrics=m, thresholds=self._juvenile_thresholds(),
            velocity_scale=0.877,
            projection_value=0.22, projection_label="proposed value",
        )
        names_pass = [f.driver_name for f in sv.flipped_to_pass]
        assert "sustained_swim_max" in names_pass
        assert sv.flipped_to_fail == []

    # Subtask 28: the old `test_increase_q_creates_pool_body_failure` was
    # retired with the `design_max_in_pool` zone-aggregate rule. Pocket
    # count is not a velocity-scaled quantity, so the linear-scale shadow
    # verdict can't synthesize a pocket-count flip the same way. Coverage
    # for `pocket_count_minimum` lives in `test_verdict_engine.py`.

    def test_envelope_unknown_yields_none_shadow(self):
        # No envelope declared → ParameterChangeResult.shadow_verdict is None
        intent = {
            "kind": "parameter_change", "parameter": "discharge_cms",
            "direction": "increase", "rationale": "x",
            "target_metric_path": "velocity_magnitude.p95",
            "target_metric_value": 0.46,
        }
        r = compute_parameter_change(
            intent,
            current_parameters={"discharge_cms": 0.25},
            metrics=_metrics(v_whole_p95=0.52),
            geometry_metadata={"parameters": {}},
            thresholds=self._juvenile_thresholds(),
        )
        assert r.envelope_status == "envelope_unknown"
        assert r.shadow_verdict is None
        assert "Shadow verdict not computed" in r.text

    def test_no_thresholds_yields_none_shadow(self):
        # When the runner can't produce thresholds (graceful degradation path),
        # compute_parameter_change returns shadow_verdict=None and the composer
        # stays silent (subtask 13 backwards-compat — no spurious "not computed").
        intent = {
            "kind": "parameter_change", "parameter": "discharge_cms",
            "direction": "decrease", "rationale": "x",
            "target_metric_path": "velocity_magnitude.p95",
            "target_metric_value": 0.46,
        }
        r = compute_parameter_change(
            intent,
            current_parameters={"discharge_cms": 0.25},
            metrics=_metrics(v_whole_p95=0.52),
            geometry_metadata=GEOMETRY,
            thresholds={},   # empty
        )
        assert r.shadow_verdict is None
        assert "Shadow verdict not computed" not in r.text  # silent

    def test_within_envelope_shadow_appears_in_text(self):
        intent = {
            "kind": "parameter_change", "parameter": "discharge_cms",
            "direction": "decrease", "rationale": "x",
            "target_metric_path": "velocity_magnitude.p95",
            "target_metric_value": 0.46,
        }
        r = compute_parameter_change(
            intent,
            current_parameters={"discharge_cms": 0.25},
            metrics=_metrics(v_whole_p95=0.52),
            geometry_metadata=GEOMETRY,
            thresholds=self._juvenile_thresholds(),
        )
        assert r.envelope_status == "within"
        assert r.shadow_verdict is not None
        assert r.shadow_verdict.projection_label == "proposed value"
        # Text should contain the mitigation-effect line if anything actually
        # flipped (sustained_swim_max p95 0.52 > 0.46 → fails actual; scaled
        # 0.46 → passes projected → flipped_to_pass).
        flipped_names = [f.driver_name for f in r.shadow_verdict.flipped_to_pass]
        assert "sustained_swim_max" in flipped_names
        assert "Mitigation effect" in r.text


# ── Replay tests ──────────────────────────────────────────────────────────────


@pytest.mark.skipif(
    not (ASSESS_DIR / "2026-05-06T004054Z_assess.json").is_file(),
    reason="adult sad-path assess JSON missing from this checkout",
)
def test_replay_adult_sad_path_flags_exceeds_max():
    summary = json.loads((ASSESS_DIR / "2026-05-06T004054Z_assess.json").read_text())
    geometry = json.loads(GEOMETRY_PATH.read_text())
    intent = {
        "kind": "parameter_change", "parameter": "discharge_cms",
        "direction": "increase",
        "rationale": "guide adults into the structure",
        "target_metric_path": "zones.entrance.velocity_magnitude.mean",
        "target_metric_value": 1.2,
        "target_metric_threshold_name": "attraction_flow_min",
    }
    r = compute_parameter_change(
        intent,
        current_parameters=summary["input"]["user_parameters"],
        metrics=summary["metrics"],
        geometry_metadata=geometry,
        thresholds={},
    )
    assert r.envelope_status == "exceeds_max"
    assert r.proposed_value == pytest.approx(2.308, abs=0.01)
    assert r.envelope_max == 1.5
    assert "operationally infeasible" in r.text
    # Exactly one occurrence
    assert r.text.count("operationally infeasible") == 1
    assert "operationally feasible" not in r.text


@pytest.mark.skipif(
    not (ASSESS_DIR / "2026-05-05T231750Z_assess.json").is_file(),
    reason="juvenile sad-path assess JSON missing from this checkout",
)
def test_replay_juvenile_sad_path_within_envelope():
    summary = json.loads((ASSESS_DIR / "2026-05-05T231750Z_assess.json").read_text())
    geometry = json.loads(GEOMETRY_PATH.read_text())
    intent = {
        "kind": "parameter_change", "parameter": "discharge_cms",
        "direction": "decrease",
        "rationale": "drop sustained velocity below threshold",
        "target_metric_path": "velocity_magnitude.p95",
        "target_metric_value": 0.46,
        "target_metric_threshold_name": "sustained_swim_max",
    }
    r = compute_parameter_change(
        intent,
        current_parameters=summary["input"]["user_parameters"],
        metrics=summary["metrics"],
        geometry_metadata=geometry,
        thresholds={},
    )
    assert r.envelope_status == "within"
    assert r.proposed_value == pytest.approx(0.219, abs=0.005)
    assert "Within geometry envelope" in r.text


# ── Subtask 14 replay regression guards: shadow verdict at projection ─────────

ADULT_THRESHOLDS_PATH = (
    Path(__file__).parent.parent
    / "knowledge" / "species" / "chinook" / "adult" / "thresholds.json"
)
JUVENILE_THRESHOLDS_PATH = (
    Path(__file__).parent.parent
    / "knowledge" / "species" / "chinook" / "juvenile" / "thresholds.json"
)


@pytest.mark.skipif(
    not (ASSESS_DIR / "2026-05-06T004054Z_assess.json").is_file()
    or not ADULT_THRESHOLDS_PATH.is_file(),
    reason="adult sad-path assess JSON or thresholds missing from this checkout",
)
def test_replay_adult_shadow_at_envelope_max_new_fails_pool_body():
    """The chamfered 2-pool adult Q→1.5 envelope-max projection NEW-FAILs
    several velocity upper-bound rules and FLIPs-TO-PASS attraction_flow_min
    (entrance.p95 jumps from 1.24 m/s to 3.73 m/s, well above the subtask-16
    threshold of 2.0). tke_tolerable_max should appear in scaling_unreliable.

    Subtask 16: the prior "unchanged-fail" assertion on `attraction_flow_min`
    (entrance.mean stayed below 1.2) was rewritten — the rule now reads
    `zones.entrance.velocity_magnitude.p95`, which scales linearly with Q.

    Subtask 18: `design_max_in_pool` threshold lowered from 0.6 to 0.30 m/s
    (NMFS-2023 §5.9.2.3.3 resting-pool average velocity). The chamfered
    2-pool sad-path's pool_body.mean = 0.33 m/s NOW already FAILS at base
    (0.33 > 0.30) — so design_max_in_pool moves from "newly fails at envelope
    max" to "stays unchanged-fail" (the `unchanged` bucket holds both
    pass-to-pass and fail-to-fail entries). The new-failure-at-envelope-max
    assertion shifts to the upper-bound velocity rules that DO transition:
    `design_max_in_slot`, `sustained_swim_max`, `critical_swim_speed_ucrit`.

    The intent below uses an aggressive jet target (5.0 m/s) to force the
    envelope-max projection — a realistic post-subtask-16 LLM intent (target
    p95 = 2.0) lands within envelope and would test a different code path.
    """
    summary = json.loads((ASSESS_DIR / "2026-05-06T004054Z_assess.json").read_text())
    geometry = json.loads(GEOMETRY_PATH.read_text())
    thresholds = json.loads(ADULT_THRESHOLDS_PATH.read_text())
    intent = {
        "kind": "parameter_change", "parameter": "discharge_cms",
        "direction": "increase",
        "rationale": "drive a stronger entrance jet for adult attraction",
        "target_metric_path": "zones.entrance.velocity_magnitude.p95",
        "target_metric_value": 5.0,
        "target_metric_threshold_name": "attraction_flow_min",
    }
    r = compute_parameter_change(
        intent,
        current_parameters=summary["input"]["user_parameters"],
        metrics=summary["metrics"],
        geometry_metadata=geometry,
        thresholds=thresholds,
    )
    sv = r.shadow_verdict
    assert sv is not None
    assert sv.projection_label == "envelope max"
    assert sv.projection_value == pytest.approx(1.5)
    flip_to_fail_names = {f.driver_name for f in sv.flipped_to_fail}
    flip_to_pass_names = {f.driver_name for f in sv.flipped_to_pass}
    unchanged_names = {f.driver_name for f in sv.unchanged}
    # Subtask 19a/19b: `design_max_in_pool` and `attraction_flow_min` are now
    # `rule_kind: feature_predicate`. The shadow-verdict path linear-scales
    # velocity stats but does NOT re-detect features on the projected metrics
    # (the SET of valid pockets / jets may change non-linearly under linear-Q
    # scaling — see subtask 19a Final report concern #3 and the
    # `_driver_is_velocity_linear` rule_kind check). The engine therefore can't
    # produce reliable actual-vs-projected diffs for those rules. The replay
    # assess JSON also lacks `metrics.features`, so the engine routes the
    # feature_predicate rules to `unassessed_thresholds` for both actual and
    # projected calls — they're simply absent from the diff buckets.
    assert "design_max_in_pool" not in unchanged_names
    assert "design_max_in_pool" not in flip_to_fail_names
    assert "design_max_in_pool" not in flip_to_pass_names
    assert "attraction_flow_min" not in flip_to_pass_names
    # The actual newly-failing velocity rules at envelope-max projection are
    # the upper-bound ones (slot p99, domain p95/p99) that pass at base and
    # fail when Q is tripled. Pin at least one explicitly.
    assert "design_max_in_slot" in flip_to_fail_names
    slot_flip = next(
        f for f in sv.flipped_to_fail if f.driver_name == "design_max_in_slot"
    )
    assert slot_flip.actual_value == pytest.approx(1.27, abs=0.05)
    assert slot_flip.projected_value == pytest.approx(3.81, abs=0.10)
    # Read design_max_in_slot dynamically (subtask 55, 2026-05-15 hardcoded-
    # value sweep): biology refresh could shift this; we want the test to
    # pin "the engine returns the active threshold value", not the literal.
    expected_slot_threshold = float(
        thresholds["velocity_thresholds_mps"]["design_max_in_slot"]["value"]
    )
    assert slot_flip.threshold == pytest.approx(expected_slot_threshold)
    # tke_tolerable_max should be on the unreliable list (TKE not scaled)
    assert "tke_tolerable_max" in sv.scaling_unreliable
    # Text-level checks
    assert "Caveat" in r.text and "NEW-FAIL" in r.text
    assert "Scaling caveat" in r.text


@pytest.mark.skipif(
    not (ASSESS_DIR / "2026-05-05T231750Z_assess.json").is_file()
    or not JUVENILE_THRESHOLDS_PATH.is_file(),
    reason="juvenile sad-path assess JSON or thresholds missing from this checkout",
)
def test_replay_juvenile_shadow_at_proposed_resolves_sustained_swim():
    """The chamfered 2-pool juvenile Q→target projection must flip
    sustained_swim_max to passing (mitigation success) with no NEW-FAILs —
    decreasing Q monotonically lowers velocity for the velocity-driven rules.

    Reads the sustained_swim_max threshold dynamically from
    `knowledge/species/chinook/juvenile/thresholds.json` instead of hardcoding
    the literal (subtask 55, 2026-05-15 hardcoded-value sweep: subtask 54
    moved juvenile sustained_swim_max 0.46 → 0.76 m/s; a literal target
    would silently drift on every future biology refresh).

    The stored assess JSON (2026-05-05) was generated under the old threshold
    (0.46) and shows sustained_swim_max failed at value=0.524. After subtask
    54's juvenile refresh raised the threshold to 0.76, the same metric is
    now passing under current thresholds — the rule's failure precondition
    that drives the mitigation-flip codepath no longer exists. When that
    happens the test skips with a clear reason rather than silently passing
    or asserting on a non-existent flip.
    """
    summary = json.loads((ASSESS_DIR / "2026-05-05T231750Z_assess.json").read_text())
    geometry = json.loads(GEOMETRY_PATH.read_text())
    thresholds = json.loads(JUVENILE_THRESHOLDS_PATH.read_text())
    target_value = float(
        thresholds["velocity_thresholds_mps"]["sustained_swim_max"]["value"]
    )
    metric_p95 = float(summary["metrics"]["velocity_magnitude"]["p95"])
    if metric_p95 <= target_value:
        pytest.skip(
            "sustained_swim_max no longer fails at baseline for this assess "
            f"under current thresholds (metric.p95={metric_p95:.3f} ≤ "
            f"threshold={target_value:.3f}); mitigation-flip codepath has "
            "no failure to flip. Biology refresh (subtask 54) resolved the "
            "regression this test was tracking."
        )
    intent = {
        "kind": "parameter_change", "parameter": "discharge_cms",
        "direction": "decrease",
        "rationale": "drop sustained velocity below threshold",
        "target_metric_path": "velocity_magnitude.p95",
        "target_metric_value": target_value,
        "target_metric_threshold_name": "sustained_swim_max",
    }
    r = compute_parameter_change(
        intent,
        current_parameters=summary["input"]["user_parameters"],
        metrics=summary["metrics"],
        geometry_metadata=geometry,
        thresholds=thresholds,
    )
    sv = r.shadow_verdict
    assert sv is not None
    assert sv.projection_label == "proposed value"
    pass_names = {f.driver_name for f in sv.flipped_to_pass}
    assert "sustained_swim_max" in pass_names
    # The sustained_swim_max flip should land approximately at the threshold
    flip = next(f for f in sv.flipped_to_pass if f.driver_name == "sustained_swim_max")
    assert flip.projected_value == pytest.approx(target_value, abs=0.01)
    # No NEW-FAILs — decreasing Q is monotonically safer for velocity rules
    assert sv.flipped_to_fail == []
    # Text-level checks
    assert "Mitigation effect" in r.text
    assert "Caveat" not in r.text  # no NEW-FAILs paragraph


# ── Subtask 28 (Z2): index-style DSL for `metrics.pockets` ────────────────────

class TestResolveMetricPathPockets:
    """`_resolve_metric_path` index-style DSL for the pocket lasso output."""

    def _metrics_with_pockets(self, pockets):
        m = _metrics()
        m["pockets"] = list(pockets)
        return m

    def test_pockets_count_returns_length(self):
        m = self._metrics_with_pockets([
            {"mean_velocity_mps": 0.10},
            {"mean_velocity_mps": 0.12},
        ])
        v = _resolve_metric_path(m, "metrics.pockets|count")
        assert v == pytest.approx(2.0)

    def test_pockets_count_empty(self):
        m = self._metrics_with_pockets([])
        v = _resolve_metric_path(m, "metrics.pockets|count")
        assert v == pytest.approx(0.0)

    def test_pockets_count_missing_key(self):
        m = _metrics()  # no `pockets` key
        v = _resolve_metric_path(m, "metrics.pockets|count")
        assert v is None

    def test_pockets_index_star_aggregates_mean(self):
        m = self._metrics_with_pockets([
            {"mean_velocity_mps": 0.10},
            {"mean_velocity_mps": 0.20},
            {"mean_velocity_mps": 0.30},
        ])
        v = _resolve_metric_path(m, "metrics.pockets[*].mean_velocity_mps")
        assert v == pytest.approx(0.20)

    def test_pockets_index_star_unknown_stat_returns_none(self):
        m = self._metrics_with_pockets([{"mean_velocity_mps": 0.10}])
        v = _resolve_metric_path(m, "metrics.pockets[*].nonexistent")
        assert v is None

    def test_pockets_index_star_empty(self):
        m = self._metrics_with_pockets([])
        v = _resolve_metric_path(m, "metrics.pockets[*].mean_velocity_mps")
        assert v is None


# ── Subtask 42: distinct error wording for missing-metric vs zero-metric ──────


class TestComputeParameterChangeMissingVsZero:
    """Subtask 42 (2026-05-13): the legacy ``v_current is None or
    v_current == 0`` branch collapsed two distinct conditions into one
    error message — "metric not present." After subtask 41's jet-stream
    reshape, ``attraction_velocity_mps = 0.0`` is biologically meaningful
    ("no findable jet at all") and the metric IS present. Verify each
    branch emits its own wording so the audit-trail / report prose
    accurately describes which condition fired.
    """

    USER_PARAMS = {"discharge_cms": 0.5, "slot_width_m": 0.30}

    @staticmethod
    def _intent():
        return {
            "kind": "parameter_change",
            "parameter": "discharge_cms",
            "direction": "increase",
            "rationale": "lift strongest-jet p95 to outlet attraction threshold",
            "target_metric_path": "metrics.patches.outlet.attraction_velocity_mps",
            "target_metric_value": 2.0,
            "target_metric_threshold_name": "outlet_attraction.velocity_min_mps",
        }

    def test_zero_metric_value_returns_distinct_wording(self):
        """``attraction_velocity_mps = 0.0`` (jet-stream "no findable
        jet at all" signal) — engine cannot propose a finite parameter
        target via linear scaling. Distinct error message points the
        reader at geometry/mesh-resolution review rather than at the
        misleading "metric not present" message."""
        metrics = {
            "patches": {
                "outlet": {
                    "name": "outlet",
                    "n_cells": 100,
                    "fields": {
                        "velocity_magnitude": {
                            "mean": 0.0, "p50": 0.0, "p95": 0.0,
                        },
                    },
                    "attraction_velocity_mps": 0.0,  # the new metric, exactly zero
                    "attraction_width_m": 0.0,
                }
            },
        }
        r = compute_parameter_change(
            self._intent(),
            current_parameters=self.USER_PARAMS,
            metrics=metrics,
            geometry_metadata=GEOMETRY,
            thresholds={},
        )
        assert "is exactly 0" in r.text
        assert "Linear scaling cannot propose a finite target" in r.text
        # Sanity: the legacy "not present in extracted metrics" wording
        # must NOT appear — that's the missing-metric branch.
        assert "not present in extracted metrics" not in r.text
        # Warnings carry a parallel "resolved to exactly 0" note.
        assert any("resolved to exactly 0" in w for w in r.warnings)

    def test_missing_metric_path_returns_distinct_wording(self):
        """Metric path doesn't resolve at all (typo or absent
        extractor field). Distinct error message — "metric not present
        in extracted metrics" — separate from the zero-metric path."""
        # No `patches` key at all → path resolves to None.
        metrics = {
            "velocity_magnitude": {
                "mean": 0.5, "p50": 0.5, "p95": 0.7,
            },
        }
        r = compute_parameter_change(
            self._intent(),
            current_parameters=self.USER_PARAMS,
            metrics=metrics,
            geometry_metadata=GEOMETRY,
            thresholds={},
        )
        assert "not present in extracted metrics" in r.text
        # Sanity: the zero-metric wording must NOT appear.
        assert "is exactly 0" not in r.text
        # Warnings reflect the could-not-resolve case (no "resolved to
        # exactly 0" wording).
        assert any("could not resolve" in w for w in r.warnings)
        assert not any("resolved to exactly 0" in w for w in r.warnings)
