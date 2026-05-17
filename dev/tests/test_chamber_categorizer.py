"""Subtask 45 tests — chamber-type categorizer (deterministic, literature-
anchored decision tree).

Unit-level: build synthetic PoolDescriptor / SymmetryReport / ChamberDescriptors
inputs and verify the categorizer's decision tree + confidence bands +
rationale composition. The acceptance-gate sanity print (spec §8) covers
the volumetric round-trip on real paid case dirs.
"""

from __future__ import annotations

import re

from fishflow.metrics.chamber_descriptors import (
    ChamberDescriptors,
    FeatureAdjacency,
    PoolDescriptor,
    SymmetryReport,
)
from fishflow.metrics.categorizer import (
    HETEROGENEITY_RATIO_THRESHOLD,
    OFFSET_THRESHOLD_RATIO,
    categorize_chamber,
)


# ── Fixtures ──────────────────────────────────────────────────────────────────

ADULT_THRESHOLDS = {
    "turbulence_thresholds": {
        "tke_tolerable_max": {"value": 0.20},
    },
}

USER_PARAMS = {"pool_count": 1, "slot_width_m": 0.3}


def _pool(
    pool_index=0,
    x_range=(0.0, 3.0),
    velocity_p95=1.5,
    velocity_p99=1.8,
    velocity_max=2.0,
    velocity_mean=0.6,
    tke_p95=0.05,
    jet_count=1,
    pocket_count=2,
    pocket_count_strong_valid=0,
    pocket_count_too_uniform=0,
    eddy_count=0,
    jet_to_pool_area_ratio=0.1,
    pool_y_extent_m=2.0,
    pool_x_extent_m=3.0,
    jet_centerline_offset_m=0.05,
) -> PoolDescriptor:
    return PoolDescriptor(
        pool_index=pool_index,
        x_range=x_range,
        n_cells=1000,
        velocity_p95=velocity_p95,
        velocity_p99=velocity_p99,
        velocity_max=velocity_max,
        velocity_mean=velocity_mean,
        tke_p95=tke_p95,
        jet_count=jet_count,
        pocket_count=pocket_count,
        pocket_count_strong_valid=pocket_count_strong_valid,
        pocket_count_too_uniform=pocket_count_too_uniform,
        eddy_count=eddy_count,
        jet_to_pool_area_ratio=jet_to_pool_area_ratio,
        pool_y_extent_m=pool_y_extent_m,
        pool_x_extent_m=pool_x_extent_m,
        jet_centerline_offset_m=jet_centerline_offset_m,
    )


def _descriptors(
    per_pool=None,
    chamber=None,
    is_symmetric=True,
    residual=0.05,
    periodicity=None,
    is_periodic=None,
    adjacency=(),
) -> ChamberDescriptors:
    pools = per_pool or (_pool(),)
    return ChamberDescriptors(
        per_pool=tuple(pools),
        chamber_aggregate=chamber or _pool(pool_index=None),
        symmetry=SymmetryReport(
            y_axis_mirror_residual=residual,
            is_symmetric=is_symmetric,
            streamwise_periodicity_score=periodicity,
            streamwise_is_periodic=is_periodic,
        ),
        adjacency=tuple(adjacency),
    )


# ── Parent + subtype classification ───────────────────────────────────────────


def test_classifies_known_vertical_slot_case():
    """All criteria match + symmetric + small jet offset → vertical_slot,
    centerline_jet_symmetric subtype, high confidence."""
    cat = categorize_chamber(
        _descriptors(is_symmetric=True, residual=0.05),
        USER_PARAMS,
        ADULT_THRESHOLDS,
    )
    assert cat.category == "vertical_slot_fishway"
    assert cat.subtype == "centerline_jet_symmetric"
    assert cat.confidence == "high"
    assert "dominant_jet_per_pool" in cat.matched_criteria
    assert cat.unmatched_criteria == ()


def test_classifies_offset_jet_asymmetric():
    """Jet centroid offset >= threshold + asymmetric symmetry → subtype
    offset_jet_asymmetric."""
    # offset 0.5 m on a 2.0 m pool → ratio 0.25 >= 0.2 threshold
    pool = _pool(jet_centerline_offset_m=0.5, pool_y_extent_m=2.0)
    desc = _descriptors(per_pool=(pool,), is_symmetric=False, residual=1.1)
    cat = categorize_chamber(desc, USER_PARAMS, ADULT_THRESHOLDS)
    assert cat.category == "vertical_slot_fishway"
    assert cat.subtype == "offset_jet_asymmetric"


def test_classifies_custom_chamber_when_pocket_missing():
    """pocket_count=0 → custom_chamber, pocket_per_pool in unmatched."""
    pool = _pool(pocket_count=0)
    desc = _descriptors(per_pool=(pool,))
    cat = categorize_chamber(desc, USER_PARAMS, ADULT_THRESHOLDS)
    assert cat.category == "custom_chamber"
    assert cat.subtype is None
    assert "pocket_per_pool" in cat.unmatched_criteria


def test_classifies_custom_chamber_when_no_jets():
    """jet_count=0 AND velocity heterogeneity below the proxy threshold
    → dominant_jet_per_pool unmatched → custom_chamber."""
    # V_p95/V_mean = 1.2 / 1.0 = 1.2 < 2.0 threshold
    pool = _pool(
        jet_count=0,
        velocity_p95=1.2,
        velocity_mean=1.0,
        jet_centerline_offset_m=None,
        jet_to_pool_area_ratio=None,
    )
    desc = _descriptors(per_pool=(pool,))
    cat = categorize_chamber(desc, USER_PARAMS, ADULT_THRESHOLDS)
    assert cat.category == "custom_chamber"
    assert "dominant_jet_per_pool" in cat.unmatched_criteria


def test_no_detected_jet_with_high_heterogeneity_still_passes():
    """jet_count=0 BUT V_p95/V_mean above the proxy threshold →
    dominant_jet_per_pool matches via heterogeneity fallback. Mirrors
    the paid-case reality where adult chinook's attraction_flow_min
    moved to patch_attraction (subtask 41) so the feature_predicate jet
    detector no longer fires for adult cases."""
    pool = _pool(
        jet_count=0,
        velocity_p95=1.5,
        velocity_mean=0.5,  # ratio 3.0 >= 2.0 threshold
        jet_centerline_offset_m=None,
        jet_to_pool_area_ratio=None,
    )
    # asymmetric residual triggers offset_jet via symmetry fallback
    desc = _descriptors(per_pool=(pool,), is_symmetric=False, residual=1.1)
    cat = categorize_chamber(desc, USER_PARAMS, ADULT_THRESHOLDS)
    assert cat.category == "vertical_slot_fishway"
    assert cat.subtype == "offset_jet_asymmetric"


def test_categorizer_outputs_rationale_paragraph():
    """Rationale string is non-empty and names matched criteria for both
    parent gate + subtype determination."""
    cat = categorize_chamber(
        _descriptors(), USER_PARAMS, ADULT_THRESHOLDS,
    )
    assert isinstance(cat.rationale, str)
    assert len(cat.rationale) > 50
    assert "vertical_slot_fishway" in cat.rationale
    assert "pocket_per_pool" in cat.rationale
    assert "jet_position" in cat.rationale


def test_categorizer_handles_multi_pool():
    """Two pools: pool 0 matches, pool 1 fails (no pocket) → all-pools
    requirement falls → custom_chamber."""
    pool_a = _pool(pool_index=0)
    pool_b = _pool(pool_index=1, pocket_count=0)
    desc = _descriptors(per_pool=(pool_a, pool_b))
    cat = categorize_chamber(desc, USER_PARAMS, ADULT_THRESHOLDS)
    assert cat.category == "custom_chamber"
    assert "pocket_per_pool" in cat.unmatched_criteria


def test_categorizer_handles_multi_pool_all_passing():
    """Two pools both match parent criteria → vertical_slot_fishway with
    subtype from chamber-wide symmetry + mean-offset."""
    pool_a = _pool(pool_index=0, jet_centerline_offset_m=0.05)
    pool_b = _pool(pool_index=1, jet_centerline_offset_m=0.10)
    desc = _descriptors(
        per_pool=(pool_a, pool_b),
        is_symmetric=True,
        residual=0.05,
    )
    cat = categorize_chamber(desc, USER_PARAMS, ADULT_THRESHOLDS)
    assert cat.category == "vertical_slot_fishway"
    # mean |offset|/y_extent = (0.025 + 0.05)/2 = 0.0375 < 0.2 threshold
    assert cat.subtype == "centerline_jet_symmetric"


# ── Schema pins ───────────────────────────────────────────────────────────────


def test_categorizer_criteria_cite_sources():
    """Every per-criterion evaluator's docstring cites at least one of
    Larinier-2002, NMFS-2023, Hameed-2021 — catches future regressions
    where criteria drift away from literature sourcing.

    Pins the ML-engineer ↔ biology role boundary: criteria are designed
    on top of biology citations; the categorizer doesn't invent
    biological values, it references existing ones.
    """
    from fishflow.metrics import categorizer as cz

    citation_pattern = re.compile(
        r"Larinier-2002|NMFS-2023|Hameed-2021"
    )
    evaluators = [
        cz._criterion_dominant_jet_per_pool,
        cz._criterion_jet_within_chamber,
        cz._criterion_pocket_per_pool,
        cz._criterion_tke_bounded,
    ]
    for ev in evaluators:
        doc = ev.__doc__ or ""
        assert citation_pattern.search(doc), (
            f"{ev.__name__} docstring missing literature citation"
        )


def test_categorizer_hyperparameter_constants_exist():
    """Module-level hyperparameter constants are exposed for tuning +
    sensitivity analysis. ML-engineer surface area: change these
    constants, re-run; no per-call wiring required."""
    from fishflow.metrics import categorizer as cz

    assert hasattr(cz, "OFFSET_THRESHOLD_RATIO")
    assert hasattr(cz, "HETEROGENEITY_RATIO_THRESHOLD")
    assert hasattr(cz, "TKE_BOUND_FACTOR")
    assert OFFSET_THRESHOLD_RATIO == 0.2
    assert HETEROGENEITY_RATIO_THRESHOLD == 2.0


# ── Edge cases ────────────────────────────────────────────────────────────────


def test_tke_criterion_vacuous_when_threshold_missing():
    """Juvenile thresholds lack ``tke_tolerable_max`` (use
    tke_disorienting_max instead) — criterion should not fail vacuously.
    Categorizer treats missing TKE rule as 'criterion not applicable'."""
    juvenile_thresholds = {
        "turbulence_thresholds": {
            "tke_disorienting_max": {"value": 0.05},
        },
    }
    # tke_p95 = 0.5 (well above any imagined bound) should NOT fail
    # because the species rule is absent
    pool = _pool(tke_p95=0.5)
    desc = _descriptors(per_pool=(pool,), chamber=_pool(tke_p95=0.5))
    cat = categorize_chamber(desc, USER_PARAMS, juvenile_thresholds)
    assert cat.category == "vertical_slot_fishway"


def test_tke_criterion_fails_when_above_bound():
    """tke_p95 above the species threshold → tke_bounded fails →
    custom_chamber."""
    pool = _pool(tke_p95=0.30)  # above 0.20 bound
    chamber = _pool(tke_p95=0.30)
    desc = _descriptors(per_pool=(pool,), chamber=chamber)
    cat = categorize_chamber(desc, USER_PARAMS, ADULT_THRESHOLDS)
    assert cat.category == "custom_chamber"
    assert "tke_bounded" in cat.unmatched_criteria
