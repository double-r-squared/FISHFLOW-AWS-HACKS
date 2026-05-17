"""Tests for the BYOM preprocess pipeline.

These tests cover the bounds-translation, z-flattening, and file-emission
contract from subtask 34. They run against synthetic STLs generated in-memory
plus the canonical ``sketch.stl`` from
``meshes/vertical_slot_chamfered_pair_pool_by_hand/`` (skipped if absent).

The byom package is supposed to be importable independent of fishflow, so
these tests deliberately do not touch ``fishflow.*``.
"""

from __future__ import annotations

import io
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
from stl import mesh as _stl_mesh

from byom.preprocess import (
    PAD_X_M,
    Z_EXTENT_M,
    preprocess_stl,
)


# ── Helpers ───────────────────────────────────────────────────────────────────


def _build_synthetic_stl(
    xmin: float, xmax: float, ymin: float, ymax: float, zmin: float, zmax: float,
) -> bytes:
    """Generate a binary STL covering a box, returned as raw bytes.

    Twelve triangles (two per face). Used by the bounds / flattening tests so
    the assertions are independent of any specific user STL.
    """
    box_vertices = np.array(
        [
            [xmin, ymin, zmin], [xmax, ymin, zmin],
            [xmax, ymax, zmin], [xmin, ymax, zmin],
            [xmin, ymin, zmax], [xmax, ymin, zmax],
            [xmax, ymax, zmax], [xmin, ymax, zmax],
        ],
        dtype=np.float32,
    )
    # 12 triangles by vertex indices into box_vertices
    faces = np.array(
        [
            # bottom (zmin)
            [0, 2, 1], [0, 3, 2],
            # top (zmax)
            [4, 5, 6], [4, 6, 7],
            # front (ymin)
            [0, 1, 5], [0, 5, 4],
            # back (ymax)
            [3, 6, 2], [3, 7, 6],
            # left (xmin)
            [0, 4, 7], [0, 7, 3],
            # right (xmax)
            [1, 2, 6], [1, 6, 5],
        ],
        dtype=np.int32,
    )
    data = np.zeros(len(faces), dtype=_stl_mesh.Mesh.dtype)
    for i, f in enumerate(faces):
        for j, vid in enumerate(f):
            data["vectors"][i][j] = box_vertices[vid]
    m = _stl_mesh.Mesh(data, remove_empty_areas=False)
    buf = io.BytesIO()
    m.save("<bytes>", fh=buf, mode=_stl_mesh.stl.Mode.BINARY)
    return buf.getvalue()


def _stl_bounds_of(stl_bytes: bytes) -> dict[str, float]:
    m = _stl_mesh.Mesh.from_file("<bytes>", fh=io.BytesIO(stl_bytes))
    vs = m.vectors.reshape(-1, 3)
    return {
        "xmin": float(vs[:, 0].min()), "xmax": float(vs[:, 0].max()),
        "ymin": float(vs[:, 1].min()), "ymax": float(vs[:, 1].max()),
        "zmin": float(vs[:, 2].min()), "zmax": float(vs[:, 2].max()),
    }


def _required_user_params() -> dict:
    """Minimal user_parameters payload used across tests (values are
    illustrative; preprocess_stl only writes them into description.md)."""
    return {
        "pool_length_m": 5.2,
        "pool_width_m": 2.7,
        "water_depth_m": 1.0,
        "slot_width_m": 0.3,
        "slope_pct": 5.0,
        "discharge_cms": 0.5,
        "pool_count": 2,
    }


# ── Bounds translation ────────────────────────────────────────────────────────


def test_preprocess_translates_to_origin():
    """STL with arbitrary bounds → after preprocess, baffles.stl bounds
    start at (0, 0, 0). Geometry preserved in shape (extent unchanged in
    x and y; z gets flattened separately — see test below)."""
    stl_bytes = _build_synthetic_stl(
        xmin=5.0, xmax=8.0,
        ymin=-3.0, ymax=0.0,
        zmin=2.0, zmax=2.5,
    )
    result = preprocess_stl(stl_bytes, user_parameters=_required_user_params())
    out_bounds = _stl_bounds_of(result["constant/triSurface/baffles.stl"])
    assert out_bounds["xmin"] == pytest.approx(0.0, abs=1e-5)
    assert out_bounds["ymin"] == pytest.approx(0.0, abs=1e-5)
    assert out_bounds["zmin"] == pytest.approx(0.0, abs=1e-5)
    # xy extent preserved (input was 3x3); z extent now == Z_EXTENT_M.
    assert out_bounds["xmax"] == pytest.approx(3.0, abs=1e-5)
    assert out_bounds["ymax"] == pytest.approx(3.0, abs=1e-5)


def test_preprocess_flattens_z_to_thin_slab():
    """Input STL z-extent of 5 m → output z-extent collapses to the
    Z_EXTENT_M thin slab (0.1 m). Independent of input zmin/zmax.

    Pins obstacles-mode flatten behavior. Chamber-mode flatten now
    uses Z_THICKNESS_3D_DEFAULT (the temporary 3D scaffolding for the
    subtask 38 v4 subset-middle-layer chain); tested in
    test_chamber_v4_chain.py.
    """
    stl_bytes = _build_synthetic_stl(
        xmin=0.0, xmax=1.0,
        ymin=0.0, ymax=1.0,
        zmin=0.0, zmax=5.0,
    )
    result = preprocess_stl(
        stl_bytes, user_parameters=_required_user_params(),
        topology="obstacles",
    )
    out_bounds = _stl_bounds_of(result["constant/triSurface/baffles.stl"])
    assert out_bounds["zmin"] == pytest.approx(0.0, abs=1e-5)
    assert out_bounds["zmax"] == pytest.approx(Z_EXTENT_M, abs=1e-5)


def test_preprocess_blockmeshdict_bounds_match_stl_footprint():
    """blockMeshDict vertices extend PAD_X_M beyond the STL in x; y bounds
    match the STL footprint exactly; z bounds are the thin-slab convention.

    Forces ``topology="obstacles"`` to pin the v1 obstacles-mode behavior;
    chamber-mode bounds are tested separately in ``test_preprocess_v2.py``.
    """
    stl_bytes = _build_synthetic_stl(
        xmin=1.0, xmax=4.0,
        ymin=2.0, ymax=4.5,
        zmin=0.0, zmax=0.5,
    )
    result = preprocess_stl(
        stl_bytes, user_parameters=_required_user_params(),
        topology="obstacles",
    )
    text = result["system/blockMeshDict"].decode("utf-8")
    # After origin translation: STL xy → x∈[0,3], y∈[0,2.5]; blockMesh box
    # → x∈[-PAD, 3 + PAD], y∈[0, 2.5], z∈[0, Z_EXTENT_M].
    expected_xmin = -PAD_X_M
    expected_xmax = 3.0 + PAD_X_M
    expected_ymax = 2.5
    # Sanity: the rendered file lists 8 vertices; check the first vertex
    # carries the expected x/y/z and the third the expected xmax/ymax.
    assert f"({expected_xmin:.6f} 0.000000 0)" in text
    assert f"({expected_xmax:.6f} {expected_ymax:.6f} 0)" in text
    assert f"0.000000 {Z_EXTENT_M:.6f}" in text  # z back layer present


def test_preprocess_returns_all_required_files():
    """Spec deliverable check: output dict contains every file the pipeline
    expects to find in a `meshes/<name>/` directory (snap=True path)."""
    stl_bytes = _build_synthetic_stl(
        xmin=0.0, xmax=1.0, ymin=0.0, ymax=1.0, zmin=0.0, zmax=1.0,
    )
    result = preprocess_stl(stl_bytes, user_parameters=_required_user_params())
    required = {
        "system/blockMeshDict",
        "system/snappyHexMeshDict",
        "system/surfaceFeaturesDict",
        "constant/triSurface/baffles.stl",
        "zones.json",
        "description.md",
    }
    assert required.issubset(result.keys()), (
        f"Missing files in result: {required - set(result)}"
    )
    # zones.json is a valid empty-zones JSON
    assert json.loads(result["zones.json"]) == {"zones": []}


def test_preprocess_no_snap_emits_simple_mesh_layout():
    """`snap=False` produces the simple-mesh layout: blockMeshDict at the
    case root (not under system/) and no snappyHexMeshDict /
    surfaceFeaturesDict. frontAndBack declared as `empty` directly (the
    pipeline runner doesn't restamp for simple meshes)."""
    stl_bytes = _build_synthetic_stl(
        xmin=0.0, xmax=1.0, ymin=0.0, ymax=1.0, zmin=0.0, zmax=1.0,
    )
    result = preprocess_stl(
        stl_bytes, user_parameters=_required_user_params(), snap=False,
    )
    # Simple-mesh path: blockMeshDict at root, no snappy/features dicts.
    assert "blockMeshDict" in result
    assert "system/blockMeshDict" not in result
    assert "system/snappyHexMeshDict" not in result
    assert "system/surfaceFeaturesDict" not in result
    # frontAndBack declared empty directly
    block_mesh_text = result["blockMeshDict"].decode("utf-8")
    assert "type empty;" in block_mesh_text
    # STL still written (for audit / future re-snap)
    assert "constant/triSurface/baffles.stl" in result


# ── Sanity / sketch.stl integration ───────────────────────────────────────────


@pytest.fixture
def sketch_stl_path() -> Path:
    p = Path(
        "/home/nate/FishFlow/meshes/vertical_slot_chamfered_pair_pool_by_hand/sketch.stl"
    )
    if not p.is_file():
        pytest.skip("sketch.stl missing from this checkout")
    return p


def test_preprocess_sketch_stl_produces_origin_aligned_case(sketch_stl_path):
    """End-to-end against Nate's sketch.stl in OBSTACLES mode (v1 regression
    guard): origin-aligned, slab-flattened baffles.stl AND a blockMeshDict
    whose fluid box brackets the STL footprint with the standard ±PAD_X_M
    padding. (Chamber-mode behaviour is tested separately in v2 tests.)"""
    stl_bytes = sketch_stl_path.read_bytes()
    result = preprocess_stl(
        stl_bytes, user_parameters=_required_user_params(),
        topology="obstacles",
    )
    out_bounds = _stl_bounds_of(result["constant/triSurface/baffles.stl"])
    assert out_bounds["xmin"] == pytest.approx(0.0, abs=1e-4)
    assert out_bounds["ymin"] == pytest.approx(0.0, abs=1e-4)
    assert out_bounds["zmin"] == pytest.approx(0.0, abs=1e-4)
    assert out_bounds["zmax"] == pytest.approx(Z_EXTENT_M, abs=1e-4)
    # sketch.stl xy bounds are roughly (5.1, 2.7) — verify the case directory
    # bounds bracket that with the v1 ±PAD_X_M padding.
    text = result["system/blockMeshDict"].decode("utf-8")
    assert f"({-PAD_X_M:.6f} 0.000000 0)" in text


def test_preprocess_description_md_carries_provenance(sketch_stl_path):
    """description.md should record input bounds, output bounds, and the
    user_parameters payload — the audit trail for who-supplied-what.

    Subtask 42 (2026-05-13) reshape: replaced a brittle ``"5.1085" in
    desc`` check (sketch.stl's z_max as of HEAD) with a STRUCTURAL
    assertion that the Input STL bounds table is present. The bounds
    table is the load-bearing surface for the provenance test; a future
    re-export of sketch.stl with different numeric bounds shouldn't
    break the test as long as the table still emits.
    """
    stl_bytes = sketch_stl_path.read_bytes()
    user_parameters = {"pool_length_m": 5.2, "pool_width_m": 2.7,
                       "water_depth_m": 1.0, "slot_width_m": 0.3,
                       "slope_pct": 5.0, "discharge_cms": 0.5, "pool_count": 2}
    result = preprocess_stl(
        stl_bytes, user_parameters=user_parameters,
        output_name="sketch_test",
    )
    desc = result["description.md"].decode("utf-8")
    # Output_name in the heading.
    assert "sketch_test" in desc
    # Provenance table header — the structural shape that captures
    # input/output bounds per axis. Drift in this header line is a real
    # provenance-format regression; numeric bounds are not pinned.
    assert "| Axis | Input STL bounds | Translated bounds | Notes |" in desc
    # Each axis present as a row marker.
    for axis in ("| x |", "| y |", "| z |"):
        assert axis in desc, f"axis row {axis!r} missing from description.md"
    # User parameters serialized.
    assert "pool_length_m" in desc and "5.2" in desc
    # BYOM version stamped.
    assert "BYOM v" in desc


# ── byom is importable without fishflow ───────────────────────────────────────


def test_byom_does_not_import_fishflow():
    """Hard rule from the subtask spec: the byom package must not import
    from fishflow. This test scans every shipped byom.* source file
    (everything under ``byom/`` except ``byom/tests/``, which never ships
    to Lambda) for the literal ``import``/``from`` statements that would
    create a runtime dependency.
    """
    import re as _re
    pkg_root = Path(__file__).resolve().parent.parent
    shipped = [
        p for p in pkg_root.rglob("*.py")
        if "tests" not in p.relative_to(pkg_root).parts
    ]
    assert shipped, "byom/ has no shipped .py files — test setup error"
    bad_pattern = _re.compile(r"^(?:from|import)\s+fishflow\b", _re.MULTILINE)
    for path in shipped:
        src = path.read_text(encoding="utf-8")
        assert not bad_pattern.search(src), (
            f"{path.relative_to(pkg_root)} imports fishflow — byom must "
            "stay independent (subtask 34 hard rule)"
        )


# ── Optional: end-to-end blockMesh + snappyHexMesh + checkMesh ────────────────


def _openfoam_available() -> bool:
    """Detect whether OpenFOAM binaries are on the PATH. Used to skip the
    mesh-pipeline integration test on CI / docker-less environments."""
    return all(
        shutil.which(cmd) for cmd in ("blockMesh", "snappyHexMesh", "checkMesh")
    )


@pytest.mark.skipif(
    not _openfoam_available(),
    reason="OpenFOAM binaries not on PATH; integration test skipped",
)
def test_preprocess_sketch_stl_blockmesh_snappy_checkmesh(tmp_path, sketch_stl_path):
    """Integration test (acceptance gate, deliverable 5): given sketch.stl
    + user_parameters, run blockMesh + snappyHexMesh + checkMesh against
    the generated case and assert no critical checkMesh errors.

    Skipped automatically when OpenFOAM binaries aren't installed. The
    main acceptance run uses ``scripts/smoke_test.sh`` outside pytest.
    """
    case_dir = tmp_path / "byom_sketch"
    case_dir.mkdir()
    files = preprocess_stl(
        sketch_stl_path.read_bytes(),
        user_parameters=_required_user_params(),
        output_name="byom_sketch_test",
    )
    for rel_path, content in files.items():
        target = case_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    subprocess.run(["blockMesh", "-case", str(case_dir)], check=True)
    subprocess.run(
        ["surfaceFeatures", "-case", str(case_dir)], check=False
    )
    subprocess.run(
        ["snappyHexMesh", "-case", str(case_dir), "-overwrite"], check=True
    )
    cm = subprocess.run(
        ["checkMesh", "-case", str(case_dir), "-allTopology", "-allGeometry"],
        capture_output=True, text=True,
    )
    # checkMesh exit code is 0 even when warnings exist; surface ***
    # markers (which indicate critical failures) to the assertion.
    assert "***" not in cm.stdout, (
        "checkMesh flagged critical errors:\n" + cm.stdout
    )
