"""Subtask 47 — slot detection algorithm tests.

The anchor case is ``meshes/vertical_slot_chamfered_pair_pool_by_hand/sketch-2.stl``
— if the algorithm regresses on it, the verdict engine's width threshold
and the kOmegaSST mixing length silently drift back to garbage.
"""
from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pytest
from stl import mesh as _stl_mesh

from byom.slot_detection import (
    GeometricDescriptors,
    SlotMeasurement,
    detect_slots,
    from_json_dict,
    to_json_dict,
)


# ── Synthetic STL builders ───────────────────────────────────────────────────


def _build_chamber_stl(footprint_xy: list[list[tuple[float, float]]]) -> bytes:
    """Build a binary STL from a list of xy polygons (the outer chamber
    outline + optional interior holes for baffles). Each polygon is
    triangulated as a fan from its first vertex; both front (z=0) and
    back (z=z_extent) caps are emitted plus the connecting side walls.

    The 2D-extruded convention matches the BYOM-generated STLs.
    """
    z_min, z_max = 0.0, 0.1
    triangles: list[list[tuple[float, float, float]]] = []
    for poly in footprint_xy:
        # Fan-triangulate the polygon on each cap.
        p0 = poly[0]
        for i in range(1, len(poly) - 1):
            triangles.append([
                (p0[0], p0[1], z_min),
                (poly[i][0], poly[i][1], z_min),
                (poly[i + 1][0], poly[i + 1][1], z_min),
            ])
            triangles.append([
                (p0[0], p0[1], z_max),
                (poly[i + 1][0], poly[i + 1][1], z_max),
                (poly[i][0], poly[i][1], z_max),
            ])
        # Side walls connecting front and back caps along each polygon edge.
        for i in range(len(poly)):
            a = poly[i]
            b = poly[(i + 1) % len(poly)]
            triangles.append([
                (a[0], a[1], z_min), (b[0], b[1], z_min), (a[0], a[1], z_max),
            ])
            triangles.append([
                (b[0], b[1], z_min), (b[0], b[1], z_max), (a[0], a[1], z_max),
            ])

    data = np.zeros(len(triangles), dtype=_stl_mesh.Mesh.dtype)
    for i, t in enumerate(triangles):
        data["vectors"][i] = np.asarray(t, dtype=np.float32)
    m = _stl_mesh.Mesh(data, remove_empty_areas=False)
    buf = io.BytesIO()
    m.save("<bytes>", fh=buf, mode=_stl_mesh.stl.Mode.BINARY)
    return buf.getvalue()


def _rectangular_chamber(x_min=0.0, x_max=3.0, y_min=0.0, y_max=2.5) -> bytes:
    """Plain rectangular chamber — no interior baffles, no slot geometry."""
    return _build_chamber_stl([
        [(x_min, y_min), (x_max, y_min), (x_max, y_max), (x_min, y_max)],
    ])


def _chamber_with_top_and_bottom_baffles(
    top_x_range: tuple[float, float],
    top_y_min: float,
    bottom_x_range: tuple[float, float],
    bottom_y_max: float,
    chamber: tuple[float, float, float, float] = (0.0, 5.0, 0.0, 2.5),
) -> bytes:
    """Single concave outer loop: rectangular chamber with one top baffle
    (protruding down from the top wall) + one bottom baffle (protruding
    up from the bottom wall). Matches the BYOM CAD-export topology
    (Case B in the algorithm).
    """
    x_min, x_max, y_min, y_max = chamber
    tx_lo, tx_hi = top_x_range
    bx_lo, bx_hi = bottom_x_range
    # Walk the boundary counter-clockwise so the resulting outer polygon
    # has positive signed area (consistent with the algorithm's outer-loop
    # detection).
    poly = [
        (x_min, y_min), (bx_lo, y_min),
        (bx_lo, bottom_y_max),
        (bx_hi, bottom_y_max),
        (bx_hi, y_min), (x_max, y_min),
        (x_max, y_max), (tx_hi, y_max),
        (tx_hi, top_y_min),
        (tx_lo, top_y_min),
        (tx_lo, y_max), (x_min, y_max),
    ]
    return _build_chamber_stl([poly])


# ── Tests ────────────────────────────────────────────────────────────────────


def test_detect_slots_clean_horizontal_slot():
    """Top baffle at x∈[1.4,1.6], y_min=1.6; bottom baffle at x∈[1.4,1.6],
    y_max=0.9. Expect 1 slot, width = 0.7 m, midline_y = 1.25. The
    algorithm picks a vertex with the extremum y, so slope reflects the
    corner choice rather than 0 even for axis-aligned baffles — width
    is what biology cares about; slope is metadata for diagonal slots."""
    stl = _chamber_with_top_and_bottom_baffles(
        top_x_range=(1.4, 1.6), top_y_min=1.6,
        bottom_x_range=(1.4, 1.6), bottom_y_max=0.9,
    )
    d = detect_slots(stl)
    assert len(d.slots) == 1
    s = d.slots[0]
    assert s.width_m == pytest.approx(0.7, abs=1e-3)
    assert s.midline_y == pytest.approx(1.25, abs=1e-3)
    assert d.measurement_confidence == "high"


def test_detect_slots_diagonal_slot():
    """Top baffle extremum x=1.2 → y=1.6; bottom baffle extremum x=1.8 →
    y=0.9. Width is the y-distance (subtask 47 chose cross-channel y, not
    Euclidean); streamwise offset surfaces as nonzero slope."""
    stl = _chamber_with_top_and_bottom_baffles(
        top_x_range=(1.0, 1.2), top_y_min=1.6,
        bottom_x_range=(1.8, 2.0), bottom_y_max=0.9,
    )
    d = detect_slots(stl)
    assert len(d.slots) == 1
    s = d.slots[0]
    assert s.width_m == pytest.approx(0.7, abs=1e-3)
    assert s.slope != pytest.approx(0.0, abs=1e-2)
    assert d.measurement_confidence == "high"


def test_detect_slots_multi_pool():
    """Two baffle pairs in series → two slots ordered streamwise by x."""
    x_min, x_max = 0.0, 7.0
    y_min, y_max = 0.0, 2.5
    # Outer loop with two top + two bottom baffles in alternating pattern.
    poly = [
        (x_min, y_min),
        # Bottom baffle 1 (x∈[1.4, 1.6])
        (1.4, y_min), (1.4, 0.9), (1.6, 0.9), (1.6, y_min),
        # Bottom baffle 2 (x∈[4.4, 4.6])
        (4.4, y_min), (4.4, 0.9), (4.6, 0.9), (4.6, y_min),
        (x_max, y_min), (x_max, y_max),
        # Top baffle 2 (x∈[4.4, 4.6])
        (4.6, y_max), (4.6, 1.6), (4.4, 1.6), (4.4, y_max),
        # Top baffle 1 (x∈[1.4, 1.6])
        (1.6, y_max), (1.6, 1.6), (1.4, 1.6), (1.4, y_max),
        (x_min, y_max),
    ]
    stl = _build_chamber_stl([poly])
    d = detect_slots(stl)
    assert len(d.slots) == 2
    # Sorted by streamwise x
    assert d.slots[0].x < d.slots[1].x
    for s in d.slots:
        assert s.width_m == pytest.approx(0.7, abs=1e-3)


def test_detect_slots_no_baffles_returns_empty_with_high_confidence():
    """Rectangular chamber → no slot geometry. slots=() and confidence
    stays "high" (the algorithm is confident there's nothing to find)."""
    stl = _rectangular_chamber()
    d = detect_slots(stl)
    assert d.slots == ()
    assert d.measurement_confidence == "high"
    assert any("no" in n.lower() for n in d.confidence_notes)


def test_detect_slots_chamber_bbox_matches_inputs():
    """Chamber bbox + length + width come straight from the xy bounds."""
    stl = _rectangular_chamber(x_min=0.5, x_max=4.7, y_min=0.1, y_max=2.4)
    d = detect_slots(stl)
    assert d.chamber_bbox[0] == pytest.approx(0.5)
    assert d.chamber_bbox[1] == pytest.approx(4.7)
    assert d.chamber_length_m == pytest.approx(4.2, abs=1e-3)
    assert d.chamber_width_m == pytest.approx(2.3, abs=1e-3)
    assert d.channel_midline_y == pytest.approx(1.25, abs=1e-3)


def test_json_round_trip_preserves_descriptors():
    """to_json_dict + from_json_dict recovers the exact dataclass values
    so the case-dir-serialized file is a faithful round-trip."""
    desc = GeometricDescriptors(
        slots=(SlotMeasurement(
            x=1.5, width_m=0.30, midline_y=1.25,
            upper_edge_xy=(1.3, 1.4), lower_edge_xy=(1.7, 1.1),
            slope=0.0,
        ),),
        chamber_bbox=(0.0, 3.0, 0.0, 2.5),
        chamber_length_m=3.0,
        chamber_width_m=2.5,
        channel_midline_y=1.25,
        measurement_confidence="high",
        confidence_notes=(),
    )
    d = to_json_dict(desc)
    desc2 = from_json_dict(d)
    assert desc2 == desc


def test_sketch_2_anchor_case():
    """Anchor: the canonical sketch-2.stl ships in the repo. Algorithm
    regression on this file means downstream consumers (verdict width
    threshold, mixing length, biology prompt) silently drift."""
    stl_path = Path("meshes/vertical_slot_chamfered_pair_pool_by_hand/sketch-2.stl")
    if not stl_path.is_file():
        pytest.skip(f"sketch-2.stl not found at {stl_path}")
    d = detect_slots(stl_path.read_bytes())
    assert len(d.slots) == 2
    # Each slot ≈ 0.37 m wide (cross-channel y-distance between top + bottom
    # baffle inner extrema, per subtask 47's chosen convention).
    for s in d.slots:
        assert 0.35 < s.width_m < 0.40, f"slot width {s.width_m} outside [0.35, 0.40]"
    assert d.chamber_length_m == pytest.approx(5.04, abs=0.05)
    assert d.chamber_width_m == pytest.approx(2.70, abs=0.05)
    assert d.measurement_confidence == "high"
