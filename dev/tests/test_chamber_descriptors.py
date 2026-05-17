"""Subtask 44 tests — ChamberDescriptors + per-pool partitioning + symmetry
+ adjacency + periodicity.

Pins the locked dataclass interface (subtask 45 reads these by name) and
the deterministic-aggregation contract. Unit-level: synthetic inputs
drive each helper directly; no full VTK round-trip required (the
acceptance gate in subtask 44 spec §8 covers the volumetric path).
"""

from __future__ import annotations

import numpy as np
import pytest


# ── Per-pool partitioning ─────────────────────────────────────────────────────


def test_pool_partitioning_uses_zones_json_when_populated(tmp_path):
    """Two declared ``pool_*`` zones → partition matches their x_range
    fields (sorted by x_lo)."""
    from fishflow.metrics.chamber_descriptors import _resolve_pool_partitions
    from fishflow.metrics.extractor import Zone

    zones = [
        Zone(name="pool_2", x_range=(3.0, 6.0), y_range=(0.0, 2.5)),
        Zone(name="pool_1", x_range=(0.0, 3.0), y_range=(0.0, 2.5)),
        Zone(name="entrance", x_range=(5.5, 6.0)),  # ignored — not pool_*
    ]
    partitions = _resolve_pool_partitions(
        tmp_path,
        zones=zones,
        user_parameters={"biological_pool_count": 99},  # ignored when zones win
        chamber_bounds=(0.0, 6.0, 0.0, 2.5),
    )
    assert partitions == [(0.0, 3.0), (3.0, 6.0)]


def test_pool_partitioning_falls_back_to_uniform_slicing(tmp_path):
    """Empty zones list + user_parameters.pool_count=2 → uniform halves."""
    from fishflow.metrics.chamber_descriptors import _resolve_pool_partitions

    partitions = _resolve_pool_partitions(
        tmp_path,
        zones=[],
        user_parameters={"biological_pool_count": 2},
        chamber_bounds=(0.0, 5.0, 0.0, 2.7),
    )
    assert len(partitions) == 2
    assert partitions[0] == pytest.approx((0.0, 2.5))
    assert partitions[1] == pytest.approx((2.5, 5.0))


def test_pool_partitioning_single_pool_when_no_signal(tmp_path):
    """Empty zones + no pool_count → single pool spanning the chamber."""
    from fishflow.metrics.chamber_descriptors import _resolve_pool_partitions

    partitions = _resolve_pool_partitions(
        tmp_path,
        zones=[],
        user_parameters=None,
        chamber_bounds=(0.0, 5.0, 0.0, 2.7),
    )
    assert partitions == [(0.0, 5.0)]


# ── Symmetry test ─────────────────────────────────────────────────────────────


def test_symmetry_residual_zero_on_perfectly_mirrored_field():
    """Synthetic velocity field that's y-axis-symmetric → residual ≈ 0;
    is_symmetric=True."""
    from fishflow.metrics.chamber_descriptors import _y_axis_mirror_residual

    # 21×21 grid spanning y ∈ [0, 2.0]. U depends only on |y - 1.0|
    # (mirror axis at y=1.0) — perfectly symmetric.
    n = 21
    x = np.linspace(0, 5.0, n)
    y = np.linspace(0, 2.0, n)
    X, Y = np.meshgrid(x, y)
    Umag = np.abs(Y - 1.0) + 0.1  # peaks at y=0, y=2; min at y=1
    cell_centers_xy = np.column_stack([X.ravel(), Y.ravel()])
    umag_per_cell = Umag.ravel()
    residual = _y_axis_mirror_residual(
        cell_centers_xy, umag_per_cell, (0.0, 2.0),
    )
    assert residual < 0.01, f"expected near-zero residual, got {residual}"


def test_symmetry_residual_high_on_asymmetric_field():
    """Synthetic offset jet (peak at y=1.6 in a y∈[0,2.0] chamber, no
    mirror) → residual > 0.10; is_symmetric=False."""
    from fishflow.metrics.chamber_descriptors import (
        SYMMETRY_RESIDUAL_THRESHOLD,
        _y_axis_mirror_residual,
    )

    n = 21
    x = np.linspace(0, 5.0, n)
    y = np.linspace(0, 2.0, n)
    X, Y = np.meshgrid(x, y)
    # Gaussian jet centred at y=1.6 — clearly asymmetric vs y=1.0 axis.
    Umag = np.exp(-((Y - 1.6) ** 2) / (2 * 0.15 ** 2)) + 0.05
    cell_centers_xy = np.column_stack([X.ravel(), Y.ravel()])
    umag_per_cell = Umag.ravel()
    residual = _y_axis_mirror_residual(
        cell_centers_xy, umag_per_cell, (0.0, 2.0),
    )
    assert residual > SYMMETRY_RESIDUAL_THRESHOLD


# ── Adjacency pair detection ──────────────────────────────────────────────────


def test_adjacency_emits_rest_adjacent_jet_pairs():
    """Synthetic pocket + jet within 1.5 × slot_width → one
    FeatureAdjacency with interpretation='rest_adjacent_jet'."""
    from fishflow.metrics.chamber_descriptors import _adjacency_pairs
    from fishflow.metrics.extractor import Feature, PocketSummary

    jet = Feature(
        feature_type="high_velocity_jet",
        n_cells=10, cell_indices=tuple(range(10)),
        min=2.0, max=3.0, mean=2.4, p50=2.4, p90=2.7, p95=2.8, p99=2.9,
        centroid_xy=(2.0, 1.0),
        bbox_xy=(1.8, 2.2, 0.8, 1.2),
        area_m2=0.16, bounding_circle_diameter_m=0.4,
        overlapping_zones=(), validity="valid",
    )
    pocket = PocketSummary(
        centroid_xy=(2.0, 1.4),  # 0.4 m from jet — within 1.5 × 0.30 = 0.45 m
        bbox_xy=(1.8, 2.2, 1.2, 1.6),
        area_m2=0.16, n_cells=5, mean_velocity_mps=0.1,
        min_bbox_dim_m=0.4, cell_indices=tuple(range(5)),
        tier="broader", validity="valid",
    )
    pairs = _adjacency_pairs(
        features=[jet], pockets=[pocket], slot_width_m=0.30,
    )
    assert len(pairs) == 1
    a = pairs[0]
    assert {a.feature_a_type, a.feature_b_type} == {
        "high_velocity_jet", "low_velocity_pocket",
    }
    assert a.interpretation == "rest_adjacent_jet"
    assert a.distance_m == pytest.approx(0.4, abs=1e-6)


def test_adjacency_drops_pairs_outside_proximity():
    """Same pocket + jet but moved 0.6 m apart (> 0.45 m threshold for
    slot_width=0.30) → no pairs emitted."""
    from fishflow.metrics.chamber_descriptors import _adjacency_pairs
    from fishflow.metrics.extractor import Feature, PocketSummary

    jet = Feature(
        feature_type="high_velocity_jet",
        n_cells=10, cell_indices=tuple(range(10)),
        min=2.0, max=3.0, mean=2.4, p50=2.4, p90=2.7, p95=2.8, p99=2.9,
        centroid_xy=(2.0, 1.0),
        bbox_xy=(1.8, 2.2, 0.8, 1.2),
        area_m2=0.16, bounding_circle_diameter_m=0.4,
        overlapping_zones=(), validity="valid",
    )
    pocket = PocketSummary(
        centroid_xy=(2.6, 1.0),  # 0.6 m from jet — outside 0.45 m
        bbox_xy=(2.4, 2.8, 0.8, 1.2),
        area_m2=0.16, n_cells=5, mean_velocity_mps=0.1,
        min_bbox_dim_m=0.4, cell_indices=tuple(range(5)),
        tier="broader", validity="valid",
    )
    pairs = _adjacency_pairs(
        features=[jet], pockets=[pocket], slot_width_m=0.30,
    )
    assert pairs == []


# ── Periodicity score ─────────────────────────────────────────────────────────


def test_periodicity_score_high_on_repeated_pools():
    """Two pools with identical descriptors → cosine ≈ 1.0;
    streamwise_is_periodic=True at the 0.80 threshold."""
    from fishflow.metrics.chamber_descriptors import (
        PoolDescriptor,
        STREAMWISE_PERIODICITY_THRESHOLD,
        _streamwise_periodicity_score,
    )

    pool = PoolDescriptor(
        pool_index=0, x_range=(0.0, 3.0), n_cells=200,
        velocity_p95=1.3, velocity_p99=1.4, velocity_max=1.5,
        velocity_mean=0.4, tke_p95=0.04,
        jet_count=1, pocket_count=2,
        pocket_count_strong_valid=1, pocket_count_too_uniform=0,
        eddy_count=0,
        jet_to_pool_area_ratio=0.08,
        pool_y_extent_m=2.5, pool_x_extent_m=3.0,
        jet_centerline_offset_m=0.05,
    )
    # Two identical pools.
    pool2 = PoolDescriptor(**{**pool.__dict__, "pool_index": 1, "x_range": (3.0, 6.0)})
    score = _streamwise_periodicity_score([pool, pool2])
    assert score == pytest.approx(1.0, abs=1e-6)
    assert score >= STREAMWISE_PERIODICITY_THRESHOLD


def test_periodicity_score_none_on_single_pool():
    """Single-pool chamber → periodicity is undefined; score returns
    None. Caller emits ``streamwise_is_periodic=None`` in that case."""
    from fishflow.metrics.chamber_descriptors import (
        PoolDescriptor,
        _streamwise_periodicity_score,
    )

    pool = PoolDescriptor(
        pool_index=0, x_range=(0.0, 5.0), n_cells=200,
        velocity_p95=1.3, velocity_p99=1.4, velocity_max=1.5,
        velocity_mean=0.4, tke_p95=0.04,
        jet_count=0, pocket_count=0,
        pocket_count_strong_valid=0, pocket_count_too_uniform=0,
        eddy_count=0,
        jet_to_pool_area_ratio=None,
        pool_y_extent_m=2.7, pool_x_extent_m=5.0,
        jet_centerline_offset_m=None,
    )
    assert _streamwise_periodicity_score([pool]) is None
