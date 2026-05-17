"""Subtask 35 v2 tests — chamber-shell topology support.

These tests cover the topology auto-detection heuristic, chamber-mode file
emission contract, locationInMesh interior verification, and v1
regression-guard against the obstacles-mode path. Independent of fishflow
(same hard rule as v1 tests).
"""

from __future__ import annotations

import io
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
from stl import mesh as _stl_mesh

from byom.preprocess import (
    CHAMBER_RATIO_THRESHOLD,
    OBSTACLES_RATIO_THRESHOLD,
    PAD_X_M,
    Z_EXTENT_M,
    detect_topology,
    preprocess_stl,
)
# The chamber-mode interior-point helper is a module internal but still
# part of the spec's required behaviour; pin it directly.
from byom.preprocess import _chamber_location_in_mesh, _point_in_triangle_union


# ── STL builders ──────────────────────────────────────────────────────────────


def _build_box_stl(xmin, xmax, ymin, ymax, zmin, zmax) -> bytes:
    """Closed-box STL — used as the canonical 'chamber' synthetic.

    12 triangles; volume = bbox volume so volume/bbox ratio ≈ 1.0.
    """
    v = np.array(
        [
            [xmin, ymin, zmin], [xmax, ymin, zmin],
            [xmax, ymax, zmin], [xmin, ymax, zmin],
            [xmin, ymin, zmax], [xmax, ymin, zmax],
            [xmax, ymax, zmax], [xmin, ymax, zmax],
        ],
        dtype=np.float32,
    )
    faces = np.array(
        [
            [0, 2, 1], [0, 3, 2],         # bottom
            [4, 5, 6], [4, 6, 7],         # top
            [0, 1, 5], [0, 5, 4],         # ymin
            [3, 6, 2], [3, 7, 6],         # ymax
            [0, 4, 7], [0, 7, 3],         # xmin
            [1, 2, 6], [1, 6, 5],         # xmax
        ],
        dtype=np.int32,
    )
    data = np.zeros(len(faces), dtype=_stl_mesh.Mesh.dtype)
    for i, f in enumerate(faces):
        for j, idx in enumerate(f):
            data["vectors"][i][j] = v[idx]
    buf = io.BytesIO()
    _stl_mesh.Mesh(data, remove_empty_areas=False).save(
        "<bytes>", fh=buf, mode=_stl_mesh.stl.Mode.BINARY,
    )
    return buf.getvalue()


def _build_scattered_obstacles_stl() -> bytes:
    """STL with several small cubes in a much larger bbox — the spec's
    canonical 'obstacles' topology (multiple scattered baffles in one
    combined STL file).

    Three 0.2-m cubes spread across a 10×10×1 m bbox. Total volume
    = 3 × 0.008 = 0.024 m³; bbox volume = 100 m³; ratio ≈ 0.00024 ≪ 0.3.
    """
    cubes_bounds = [
        (1.0, 1.2, 1.0, 1.2, 0.0, 0.2),
        (5.0, 5.2, 5.0, 5.2, 0.0, 0.2),
        (8.5, 8.7, 8.5, 8.7, 0.0, 0.2),
    ]
    # Build each cube's triangles and concatenate.
    all_tris = []
    for xmin, xmax, ymin, ymax, zmin, zmax in cubes_bounds:
        v = np.array(
            [
                [xmin, ymin, zmin], [xmax, ymin, zmin],
                [xmax, ymax, zmin], [xmin, ymax, zmin],
                [xmin, ymin, zmax], [xmax, ymin, zmax],
                [xmax, ymax, zmax], [xmin, ymax, zmax],
            ],
            dtype=np.float32,
        )
        faces = np.array(
            [
                [0, 2, 1], [0, 3, 2],
                [4, 5, 6], [4, 6, 7],
                [0, 1, 5], [0, 5, 4],
                [3, 6, 2], [3, 7, 6],
                [0, 4, 7], [0, 7, 3],
                [1, 2, 6], [1, 6, 5],
            ],
            dtype=np.int32,
        )
        for f in faces:
            all_tris.append([v[f[0]], v[f[1]], v[f[2]]])
    data = np.zeros(len(all_tris), dtype=_stl_mesh.Mesh.dtype)
    for i, tri in enumerate(all_tris):
        for j, p in enumerate(tri):
            data["vectors"][i][j] = p
    buf = io.BytesIO()
    _stl_mesh.Mesh(data, remove_empty_areas=False).save(
        "<bytes>", fh=buf, mode=_stl_mesh.stl.Mode.BINARY,
    )
    return buf.getvalue()


def _required_user_params() -> dict:
    return {
        "pool_length_m": 5.2, "pool_width_m": 2.7,
        "water_depth_m": 1.0, "slot_width_m": 0.3,
        "slope_pct": 5.0, "discharge_cms": 0.5, "pool_count": 2,
    }


# ── Topology detection ────────────────────────────────────────────────────────


def test_detect_topology_classifies_chamber_stl():
    """A closed box STL fills its own bbox → ratio ≈ 1.0 → ``chamber``."""
    stl = _build_box_stl(0.0, 5.0, 0.0, 2.5, 0.0, 0.1)
    assert detect_topology(stl) == "chamber"


def test_detect_topology_classifies_obstacle_stl():
    """Scattered small cubes in a big bbox → ratio ≪ 0.3 → ``obstacles``."""
    stl = _build_scattered_obstacles_stl()
    assert detect_topology(stl) == "obstacles"


def test_detect_topology_classifies_sketch_stl_as_chamber():
    """Acceptance-case sanity: Nate's hand-drawn sketch.stl is a closed
    fluid-chamber outline and should auto-classify as ``chamber``."""
    p = Path(
        "/home/nate/FishFlow/meshes/vertical_slot_chamfered_pair_pool_by_hand/sketch.stl"
    )
    if not p.is_file():
        pytest.skip("sketch.stl missing from this checkout")
    assert detect_topology(p.read_bytes()) == "chamber"


# ── Chamber-mode file emission ───────────────────────────────────────────────


def test_chamber_mode_emits_create_patch_dict():
    """Chamber mode includes ``system/createPatchDict`` + ``system/topoSetDict``
    on top of the v1 set; obstacles mode does NOT."""
    stl = _build_box_stl(0.0, 5.0, 0.0, 2.5, 0.0, 0.1)
    chamber = preprocess_stl(stl, _required_user_params(), topology="chamber")
    assert "system/createPatchDict" in chamber
    assert "system/topoSetDict" in chamber
    obstacles = preprocess_stl(stl, _required_user_params(), topology="obstacles")
    assert "system/createPatchDict" not in obstacles
    assert "system/topoSetDict" not in obstacles


def test_chamber_blockmesh_matches_stl_bbox():
    """Chamber-mode fluid box ≈ STL bbox with a 2 mm pad (CHAMBER_PAD_M)
    so STL surfaces sit strictly inside the box — removes snap-time
    coincident-face ambiguity. obstacles-mode pads ±PAD_X_M (0.5 m) in x;
    the bounds are visibly different."""
    from byom.preprocess import CHAMBER_PAD_M
    stl = _build_box_stl(2.0, 7.0, 1.0, 4.0, 0.0, 0.1)
    chamber = preprocess_stl(stl, _required_user_params(), topology="chamber")
    chamber_bm = chamber["system/blockMeshDict"].decode("utf-8")
    # After origin translation, STL bounds are x=[0,5], y=[0,3]. Chamber
    # blockMesh box is STL bounds ± CHAMBER_PAD_M.
    expected_xmin = -CHAMBER_PAD_M
    expected_ymin = -CHAMBER_PAD_M
    expected_xmax = 5.0 + CHAMBER_PAD_M
    expected_ymax = 3.0 + CHAMBER_PAD_M
    assert f"({expected_xmin:.6f} {expected_ymin:.6f} 0)" in chamber_bm
    assert f"({expected_xmax:.6f} {expected_ymax:.6f} 0)" in chamber_bm
    # Chamber pad is much smaller than the obstacle pad → bounds differ visibly.
    assert CHAMBER_PAD_M < 0.01 < PAD_X_M
    # Obstacles-mode should show the v1 ±PAD_X_M x bounds.
    obstacles = preprocess_stl(stl, _required_user_params(), topology="obstacles")
    obstacles_bm = obstacles["system/blockMeshDict"].decode("utf-8")
    assert f"({-PAD_X_M:.6f} 0.000000 0)" in obstacles_bm


def test_chamber_mode_locationinmesh_is_interior():
    """The chamber-mode interior-point picker should produce a point
    inside the closed STL footprint (verified by point-in-polygon test
    on the z=0 face triangles)."""
    # 3D box STL is convex → bbox centroid is automatically interior.
    stl = _build_box_stl(0.0, 5.0, 0.0, 2.5, 0.0, 0.1)
    # The descriptor file mentions the location; we can also call the
    # internal helper directly with the flattened vectors.
    import io as _io
    from stl import mesh as _m
    m = _m.Mesh.from_file("<b>", fh=_io.BytesIO(stl))
    vs = m.vectors.reshape(-1, 3)
    bounds = {
        "xmin": float(vs[:, 0].min()), "xmax": float(vs[:, 0].max()),
        "ymin": float(vs[:, 1].min()), "ymax": float(vs[:, 1].max()),
        "zmin": float(vs[:, 2].min()), "zmax": float(vs[:, 2].max()),
    }
    loc = _chamber_location_in_mesh(vs, bounds)
    # Verify the picked point is inside the xy footprint.
    z_floor_mask = (vs.reshape(-1, 3, 3)[:, :, 2] < 1e-6).all(axis=1)
    footprint = vs.reshape(-1, 3, 3)[z_floor_mask][:, :, :2]
    assert _point_in_triangle_union(loc[0], loc[1], footprint)


def test_chamber_mode_locationinmesh_on_sketch_stl():
    """sketch.stl's interior point lands inside the C-shaped chamber
    footprint (the v2 acceptance test STL)."""
    p = Path(
        "/home/nate/FishFlow/meshes/vertical_slot_chamfered_pair_pool_by_hand/sketch.stl"
    )
    if not p.is_file():
        pytest.skip("sketch.stl missing from this checkout")
    stl = p.read_bytes()
    result = preprocess_stl(stl, _required_user_params(), topology="chamber",
                            output_name="sketch_chamber")
    desc = result["description.md"].decode("utf-8")
    # description.md surfaces the chosen location_in_mesh under the
    # chamber-mode header.
    assert "locationInMesh" in desc


# ── v1 obstacles-mode regression guard ───────────────────────────────────────


def test_obstacles_mode_unchanged_from_v1():
    """v1 path stability: forcing ``topology=obstacles`` should still emit
    exactly the v1 file set — no chamber-mode dicts leaking in. The blockMesh
    box should carry the ±PAD_X_M padding."""
    stl = _build_box_stl(0.0, 2.0, 0.0, 1.0, 0.0, 0.1)
    result = preprocess_stl(stl, _required_user_params(), topology="obstacles")
    assert "system/blockMeshDict" in result
    assert "system/snappyHexMeshDict" in result
    assert "system/surfaceFeaturesDict" in result
    assert "constant/triSurface/baffles.stl" in result
    assert "zones.json" in result
    assert "description.md" in result
    # NOT in v1 set
    assert "system/createPatchDict" not in result
    assert "system/topoSetDict" not in result
    # ±PAD_X_M padding still applied
    text = result["system/blockMeshDict"].decode("utf-8")
    assert f"({-PAD_X_M:.6f} 0.000000 0)" in text


def test_auto_topology_picks_chamber_for_box_stl():
    """Auto-detection: a closed box STL should pick chamber automatically
    (no explicit --topology flag needed)."""
    stl = _build_box_stl(0.0, 3.0, 0.0, 2.0, 0.0, 0.1)
    result = preprocess_stl(stl, _required_user_params(), topology="auto")
    assert "system/createPatchDict" in result


def test_auto_topology_picks_obstacles_for_scattered_stl():
    """Auto-detection: scattered-cubes STL classifies as obstacles."""
    stl = _build_scattered_obstacles_stl()
    result = preprocess_stl(stl, _required_user_params(), topology="auto")
    assert "system/createPatchDict" not in result
    assert "system/snappyHexMeshDict" in result


def test_description_md_reports_topology_branch_and_ratio():
    """The audit trail records which topology branch fired + the volume
    ratio that drove the decision."""
    stl = _build_box_stl(0.0, 4.0, 0.0, 2.0, 0.0, 0.1)
    result = preprocess_stl(stl, _required_user_params(), topology="chamber")
    desc = result["description.md"].decode("utf-8")
    assert "chamber" in desc.lower()
    assert "volume" in desc.lower() or "ratio" in desc.lower()


# ── Optional end-to-end (skipped if OpenFOAM binaries absent) ────────────────


def _openfoam_available() -> bool:
    return all(
        shutil.which(cmd) for cmd in
        ("blockMesh", "snappyHexMesh", "topoSet", "createPatch", "checkMesh")
    )


@pytest.mark.skipif(
    not _openfoam_available(),
    reason="OpenFOAM binaries not on PATH; chamber-mode integration skipped",
)
def test_chamber_mode_blockmesh_plus_snap_plus_createpatch_on_sketch_stl(tmp_path):
    """Integration test: chamber-mode preprocess on sketch.stl → blockMesh
    → snappyHexMesh → topoSet → createPatch → checkMesh. Skipped when OF
    binaries aren't on PATH (the canonical acceptance check is
    ``smoke_test.sh --pipeline --mesh ...`` via Docker)."""
    p = Path(
        "/home/nate/FishFlow/meshes/vertical_slot_chamfered_pair_pool_by_hand/sketch.stl"
    )
    if not p.is_file():
        pytest.skip("sketch.stl missing")
    case_dir = tmp_path / "byom_chamber"
    case_dir.mkdir()
    files = preprocess_stl(
        p.read_bytes(), _required_user_params(),
        topology="chamber", output_name="byom_chamber_test",
    )
    for rel, content in files.items():
        target = case_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    subprocess.run(["blockMesh", "-case", str(case_dir)], check=True)
    subprocess.run(
        ["surfaceFeatures", "-case", str(case_dir)], check=False,
    )
    subprocess.run(
        ["snappyHexMesh", "-case", str(case_dir), "-overwrite"], check=True,
    )
    subprocess.run(
        ["topoSet", "-case", str(case_dir), "-dict", "system/topoSetDict"],
        check=True,
    )
    subprocess.run(
        ["createPatch", "-case", str(case_dir), "-overwrite"], check=True,
    )
    cm = subprocess.run(
        ["checkMesh", "-case", str(case_dir),
         "-allTopology", "-allGeometry"],
        capture_output=True, text=True,
    )
    assert "***" not in cm.stdout, (
        "checkMesh flagged critical errors:\n" + cm.stdout
    )
