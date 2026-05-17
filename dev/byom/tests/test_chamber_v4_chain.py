"""Subtask 38 tests — BYOM v4 chamber-mode dispatch.

Pins the contract that ``preprocess_stl(topology='chamber', ...)`` emits
the v4 template set (multi-z-layer blockMesh + slice topoSet + collapse
chain) rather than the v3 single-layer + project_z chain.
"""

from __future__ import annotations

import io
import re
from pathlib import Path

import numpy as np
import pytest
from stl import mesh as _stl_mesh

from byom.preprocess import (
    NZ_3D_DEFAULT,
    Z_EXTENT_M,
    Z_THICKNESS_3D_DEFAULT,
    preprocess_stl,
)


def _box_chamber_stl_bytes(
    xmin: float = 0.0, xmax: float = 3.0,
    ymin: float = 0.0, ymax: float = 2.0,
    zmin: float = 0.0, zmax: float = 1.0,
) -> bytes:
    """Minimal closed-box STL for chamber-mode classification. The 12
    triangles cover the bbox; closed_volume / bbox_volume ratio = 1.0,
    well above the chamber threshold (0.7)."""
    # 8 corners
    v = [
        (xmin, ymin, zmin), (xmax, ymin, zmin),
        (xmax, ymax, zmin), (xmin, ymax, zmin),
        (xmin, ymin, zmax), (xmax, ymin, zmax),
        (xmax, ymax, zmax), (xmin, ymax, zmax),
    ]
    # 12 triangles tiling the 6 box faces
    tris = [
        (0, 1, 2), (0, 2, 3),  # z = zmin
        (4, 6, 5), (4, 7, 6),  # z = zmax
        (0, 4, 5), (0, 5, 1),  # y = ymin
        (2, 6, 7), (2, 7, 3),  # y = ymax
        (0, 3, 7), (0, 7, 4),  # x = xmin
        (1, 5, 6), (1, 6, 2),  # x = xmax
    ]
    data = np.zeros(len(tris), dtype=_stl_mesh.Mesh.dtype)
    for i, (a, b, c) in enumerate(tris):
        data["vectors"][i] = [v[a], v[b], v[c]]
    m = _stl_mesh.Mesh(data, remove_empty_areas=False)
    buf = io.BytesIO()
    m.save("<bytes>", fh=buf, mode=_stl_mesh.stl.Mode.BINARY)
    return buf.getvalue()


# Minimal user_parameters for description.md rendering.
_USER_PARAMS = {
    "pool_length_m": 5.0,
    "pool_width_m": 2.0,
    "slot_width_m": 0.3,
    "water_depth_m": 1.0,
    "discharge_cms": 0.5,
    "slope_pct": 5.0,
    "pool_count": 2,
}


def test_chamber_mode_emits_3d_blockmesh():
    """blockMeshDict must contain the multi-z-layer hex block. The
    template signature is `({{nx}} {{ny}} {{nz_3d}})` — for default
    nz_3d=5, the line ends with `5)`."""
    out = preprocess_stl(
        _box_chamber_stl_bytes(),
        user_parameters=_USER_PARAMS,
        topology="chamber",
    )
    block_mesh = out["system/blockMeshDict"].decode()
    # The hex block line spans the three cell counts. Match the nz token.
    m = re.search(r"hex\s*\(\s*0 1 2 3\s+4 5 6 7\s*\)\s*\(\s*(\d+)\s+(\d+)\s+(\d+)\)", block_mesh)
    assert m is not None, f"Could not find hex block in blockMesh:\n{block_mesh[:500]}"
    nx, ny, nz = int(m.group(1)), int(m.group(2)), int(m.group(3))
    assert nz == NZ_3D_DEFAULT, f"expected nz={NZ_3D_DEFAULT}, got {nz}"
    assert nx > 1 and ny > 1, "xy cell counts should be non-trivial"


def test_chamber_mode_emits_topoSetDict_slice():
    """The v4 chain requires system/topoSetDict_slice for middle-layer
    cell selection. Its absence is the gate that smoke_test.sh uses to
    distinguish v4 chamber meshes from v3 / obstacles / template meshes."""
    out = preprocess_stl(
        _box_chamber_stl_bytes(),
        user_parameters=_USER_PARAMS,
        topology="chamber",
    )
    assert "system/topoSetDict_slice" in out
    slice_dict = out["system/topoSetDict_slice"].decode()
    assert "middle_layer" in slice_dict
    assert "boxToCell" in slice_dict


def test_chamber_mode_z_thickness_passes_through():
    """--z-thickness-3d affects the emitted blockMesh z bounds. Pass
    1.0 m and verify the back-layer vertices land at z=1.0."""
    out = preprocess_stl(
        _box_chamber_stl_bytes(),
        user_parameters=_USER_PARAMS,
        topology="chamber",
        z_thickness_3d=1.0,
        nz_3d=10,
    )
    block_mesh = out["system/blockMeshDict"].decode()
    # Back-layer vertices have z = 1.0 (look for the closing-layer line)
    assert re.search(r"1\.000000\s*\)", block_mesh), \
        f"expected z=1.000000 in blockMesh:\n{block_mesh[:1000]}"
    # nz_3d propagates too
    m = re.search(r"hex\s*\(\s*0 1 2 3\s+4 5 6 7\s*\)\s*\(\s*\d+\s+\d+\s+(\d+)\)", block_mesh)
    assert m is not None
    assert int(m.group(1)) == 10


def test_chamber_mode_does_not_emit_project_z_artifacts():
    """The v3 project_z chain is obsolete in chamber mode. preprocess_stl
    should not emit any references to project_z in the description or
    template files."""
    out = preprocess_stl(
        _box_chamber_stl_bytes(),
        user_parameters=_USER_PARAMS,
        topology="chamber",
    )
    for path, content in out.items():
        # Description is allowed to reference project_z in a historical
        # context (subtask 36/37 audit cross-refs), but the template
        # dicts themselves should not.
        if path.endswith(".j2") or path.startswith("system/"):
            assert b"project_z" not in content, (
                f"v4 chamber template {path} still references project_z"
            )


def test_chamber_mode_snap_dict_uses_mid_3d_location():
    """locationInMesh in snappyHexMeshDict must be at z = z_thickness_3d/2
    so it lies inside the chamber after STL extrusion through
    [0, z_thickness_3d]."""
    out = preprocess_stl(
        _box_chamber_stl_bytes(),
        user_parameters=_USER_PARAMS,
        topology="chamber",
    )
    snappy = out["system/snappyHexMeshDict"].decode()
    m = re.search(
        r"locationInMesh\s*\(\s*[-\d.]+\s+[-\d.]+\s+([\d.]+)\s*\)", snappy,
    )
    assert m is not None, f"locationInMesh not found in snappy:\n{snappy[:500]}"
    z = float(m.group(1))
    expected_z = Z_THICKNESS_3D_DEFAULT / 2.0
    assert abs(z - expected_z) < 1e-4, (
        f"locationInMesh.z = {z}, expected ~{expected_z}"
    )


def test_obstacles_mode_unaffected_by_v4_changes():
    """v4 chain changes the chamber-mode dispatch only. obstacles mode
    must still emit the v1 template set without the slice topoSet."""
    # Use an obstacle-shape STL (single triangle pair — won't trip
    # chamber classification due to tiny closed-volume ratio).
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
    out = preprocess_stl(
        stl_bytes,
        user_parameters=_USER_PARAMS,
        topology="obstacles",
    )
    # No slice topoSet, no extrudeMeshDict, no v4 artifacts
    assert "system/topoSetDict_slice" not in out
    # Obstacle path still emits its standard set
    assert "system/blockMeshDict" in out
    assert "system/snappyHexMeshDict" in out
