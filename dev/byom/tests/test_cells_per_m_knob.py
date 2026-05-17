"""Subtask 39 tests — BYOM cell-density knob.

Pins the contract that ``preprocess_stl(cells_per_m=N)`` produces a
background mesh at N cells/m in xy, and chamber-mode scales the
temporary 3D z-thickness inversely so cells stay 1:1:1.
"""

from __future__ import annotations

import io
import re

import numpy as np
import pytest
from stl import mesh as _stl_mesh

from byom.cli import _build_arg_parser
from byom.preprocess import (
    CELLS_PER_M,
    CHAMBER_CELLS_PER_M,
    NZ_3D_DEFAULT,
    Z_THICKNESS_3D_DEFAULT,
    preprocess_stl,
)


def _box_chamber_stl(
    xmin: float = 0.0, xmax: float = 3.0,
    ymin: float = 0.0, ymax: float = 2.0,
    zmin: float = 0.0, zmax: float = 1.0,
) -> bytes:
    """Closed-box STL (closed_volume / bbox_volume ≈ 1.0 → chamber)."""
    v = [
        (xmin, ymin, zmin), (xmax, ymin, zmin),
        (xmax, ymax, zmin), (xmin, ymax, zmin),
        (xmin, ymin, zmax), (xmax, ymin, zmax),
        (xmax, ymax, zmax), (xmin, ymax, zmax),
    ]
    tris = [
        (0, 1, 2), (0, 2, 3), (4, 6, 5), (4, 7, 6),
        (0, 4, 5), (0, 5, 1), (2, 6, 7), (2, 7, 3),
        (0, 3, 7), (0, 7, 4), (1, 5, 6), (1, 6, 2),
    ]
    data = np.zeros(len(tris), dtype=_stl_mesh.Mesh.dtype)
    for i, (a, b, c) in enumerate(tris):
        data["vectors"][i] = [v[a], v[b], v[c]]
    m = _stl_mesh.Mesh(data, remove_empty_areas=False)
    buf = io.BytesIO()
    m.save("<bytes>", fh=buf, mode=_stl_mesh.stl.Mode.BINARY)
    return buf.getvalue()


_USER_PARAMS = {
    "water_depth_m": 1.0,
    "discharge_cms": 0.5, "slope_pct": 5.0, "biological_pool_count": 2,
}


def _hex_block_nx_ny_nz(block_mesh_text: str) -> tuple[int, int, int]:
    m = re.search(
        r"hex\s*\(\s*0 1 2 3\s+4 5 6 7\s*\)\s*\(\s*(\d+)\s+(\d+)\s+(\d+)\)",
        block_mesh_text,
    )
    if not m:
        raise AssertionError(f"hex block not found:\n{block_mesh_text[:500]}")
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


def test_cli_cells_per_m_flag_present():
    """--cells-per-m exists and accepts a float."""
    parser = _build_arg_parser()
    args = parser.parse_args([
        "--stl", "/dev/null",
        "--output", "/tmp/x",
        "--water-depth", "1.0",
        "--slope-pct", "5.0",
        "--discharge", "0.5",
        "--biological-pool-count", "2",
        "--cells-per-m", "80",
    ])
    assert args.cells_per_m == pytest.approx(80.0)


def test_cells_per_m_default_preserves_v4_baseline():
    """Default (None) keeps cells_per_m at 40 → matches the v4 baseline
    mesh dimensions. Verifies via the chamber-mode blockMesh."""
    out = preprocess_stl(
        _box_chamber_stl(), user_parameters=_USER_PARAMS, topology="chamber",
    )
    nx, ny, nz = _hex_block_nx_ny_nz(out["system/blockMeshDict"].decode())
    # Box is 3x2 m; +chamber pad +2mm each side ≈ 3.004 × 2.004 m
    # → 121 × 81 cells at 40 cells/m (give or take rounding).
    assert nx == pytest.approx(120, abs=2)
    assert ny == pytest.approx(80, abs=2)
    assert nz == NZ_3D_DEFAULT


def test_cells_per_m_80_doubles_xy_cell_count():
    """--cells-per-m 80 → 2x nx and 2x ny vs default. Verifies the
    parameter actually flows through to the rendered blockMesh."""
    out_40 = preprocess_stl(
        _box_chamber_stl(), user_parameters=_USER_PARAMS,
        topology="chamber", cells_per_m=40,
    )
    out_80 = preprocess_stl(
        _box_chamber_stl(), user_parameters=_USER_PARAMS,
        topology="chamber", cells_per_m=80,
    )
    nx40, ny40, _ = _hex_block_nx_ny_nz(out_40["system/blockMeshDict"].decode())
    nx80, ny80, _ = _hex_block_nx_ny_nz(out_80["system/blockMeshDict"].decode())
    # 80 / 40 = 2x in each xy direction, modulo ±1 rounding error.
    assert nx80 == pytest.approx(2 * nx40, abs=2)
    assert ny80 == pytest.approx(2 * ny40, abs=2)


def test_chamber_z_thickness_scales_inversely_with_cells():
    """Chamber-mode Z_THICKNESS_3D = NZ_3D_DEFAULT / cells_per_m so the
    temporary 3D mesh stays at 1:1:1 cell aspect. Verifies via the
    back-layer z coordinate in the rendered blockMesh."""
    out_40 = preprocess_stl(
        _box_chamber_stl(), user_parameters=_USER_PARAMS,
        topology="chamber", cells_per_m=40,
    )
    out_100 = preprocess_stl(
        _box_chamber_stl(), user_parameters=_USER_PARAMS,
        topology="chamber", cells_per_m=100,
    )
    # Back-layer vertex z. The chamber blockMesh template comments the
    # back-layer line as `// Back layer (z = X)` — match that.
    z_40 = float(
        re.search(r"Back layer.*?z\s*=\s*([\d.]+)",
                  out_40["system/blockMeshDict"].decode()).group(1)
    )
    z_100 = float(
        re.search(r"Back layer.*?z\s*=\s*([\d.]+)",
                  out_100["system/blockMeshDict"].decode()).group(1)
    )
    assert z_40 == pytest.approx(NZ_3D_DEFAULT / 40.0, rel=1e-6)
    assert z_100 == pytest.approx(NZ_3D_DEFAULT / 100.0, rel=1e-6)


def test_obstacles_mode_respects_cells_per_m():
    """--cells-per-m also affects obstacles-mode blockMesh (single flag,
    both modes)."""
    # Build a small obstacle (single triangle pair, low closed-volume ratio
    # → forces obstacles mode under auto-classification, but here we pin
    # via topology="obstacles" anyway).
    v = np.array([
        [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.5, 1.0, 0.0)],
        [(0.0, 0.0, 0.1), (1.0, 0.0, 0.1), (0.5, 1.0, 0.1)],
    ], dtype=np.float32)
    data = np.zeros(len(v), dtype=_stl_mesh.Mesh.dtype)
    data["vectors"] = v
    m = _stl_mesh.Mesh(data, remove_empty_areas=False)
    buf = io.BytesIO()
    m.save("<bytes>", fh=buf, mode=_stl_mesh.stl.Mode.BINARY)
    stl_bytes = buf.getvalue()
    out_40 = preprocess_stl(
        stl_bytes, user_parameters=_USER_PARAMS,
        topology="obstacles", cells_per_m=40,
    )
    out_100 = preprocess_stl(
        stl_bytes, user_parameters=_USER_PARAMS,
        topology="obstacles", cells_per_m=100,
    )
    # Obstacles emits its own blockMesh template; the nz cell is always 1
    # (single-layer 2D slab). Verify xy scales as 100/40 = 2.5x.
    text40 = out_40["system/blockMeshDict"].decode()
    text100 = out_100["system/blockMeshDict"].decode()
    # Obstacles template uses `hex (0 1 2 3 4 5 6 7) ({{ nx }} {{ ny }} 1)`.
    nx40, ny40, _ = _hex_block_nx_ny_nz(text40)
    nx100, ny100, _ = _hex_block_nx_ny_nz(text100)
    assert nx100 == pytest.approx(2.5 * nx40, rel=0.05)
    assert ny100 == pytest.approx(2.5 * ny40, rel=0.05)


def test_snappy_cell_budget_scales_at_higher_resolution():
    """maxGlobalCells in the chamber snappyHexMeshDict scales with
    cells_per_m^2 (with 1.5x safety) so the 3D scaffolding doesn't trip
    snappy's cell-budget guard at higher resolutions."""
    out_100 = preprocess_stl(
        _box_chamber_stl(), user_parameters=_USER_PARAMS,
        topology="chamber", cells_per_m=100,
    )
    snappy = out_100["system/snappyHexMeshDict"].decode()
    m = re.search(r"maxGlobalCells\s+(\d+)", snappy)
    assert m is not None
    budget = int(m.group(1))
    # 100/40 = 2.5x; 2.5^2 = 6.25x; with 1.5x safety = 9.375x.
    # Floor budget = 400_000 (default). Expected ≈ 3.75M.
    assert budget >= 3_500_000
