"""Subtask 38 tests — post-subsetMesh z-collapse and rescale.

Pins the contract that ``collapse_polymesh_z`` identifies two z-clusters,
clamps every point's z to its cluster, and linearly rescales so the
cluster means land at exactly {0, z_extent_m}. The middle z-layer of a
3D snap mesh is z-symmetric by construction; this utility preserves that
symmetry while normalising z to the final 2D slab convention.
"""

from __future__ import annotations

import re
import textwrap
from pathlib import Path

import numpy as np
import pytest

from byom.collapse_to_slab import collapse_polymesh_z
from byom.preprocess import Z_EXTENT_M


def _write_points(tmp_path: Path, point_lines: list[str]) -> Path:
    """Write a synthetic polyMesh/points file with the given point lines."""
    n = len(point_lines)
    body = "\n".join(point_lines)
    text = textwrap.dedent(
        f"""\
        FoamFile
        {{
            format ascii;
            class vectorField;
            object points;
        }}

        {n}
        (
        {body}
        )
        """
    )
    p = tmp_path / "points"
    p.write_text(text)
    return p


def _parse_z(points_file: Path) -> list[float]:
    """Parse z values from a points file (one float per `(x y z)` body line)."""
    text = points_file.read_text()
    out = []
    for line in text.splitlines():
        s = line.strip()
        if re.match(r"^\(\s*[-+0-9.]", s) and s.endswith(")"):
            parts = s[1:-1].split()
            if len(parts) >= 3:
                out.append(float(parts[2]))
    return out


def test_collapse_clamps_to_clusters_and_rescales(tmp_path: Path):
    """Input has two z-clusters at 0.195 and 0.305 with small spread.
    Output: all front-cluster points at z=0, all back-cluster points at
    z=Z_EXTENT_M=0.1 — exact, not approximate."""
    # 4 front-cluster + 4 back-cluster, with intra-cluster spread.
    points_file = _write_points(tmp_path, [
        "(0.0 0.0 0.194868)",
        "(1.0 0.0 0.196500)",
        "(0.0 1.0 0.201342)",
        "(1.0 1.0 0.195100)",
        "(0.0 0.0 0.298658)",
        "(1.0 0.0 0.305132)",
        "(0.0 1.0 0.300000)",
        "(1.0 1.0 0.303200)",
    ])
    n_total, n_changed, z_front, z_back = collapse_polymesh_z(
        points_file, z_extent_m=Z_EXTENT_M,
    )
    assert n_total == 8
    assert n_changed == 8  # All z values changed
    # Original cluster means
    assert 0.195 < z_front < 0.200
    assert 0.300 < z_back < 0.305
    # Post-collapse z values: exactly {0, 0.1}
    zs = _parse_z(points_file)
    assert sorted(set(zs)) == [0.0, Z_EXTENT_M]
    assert zs.count(0.0) == 4
    assert zs.count(Z_EXTENT_M) == 4


def test_collapse_preserves_xy_when_symmetry_disabled(tmp_path: Path):
    """With ``enforce_xy_symmetry=False``, xy coordinates pass through
    unchanged; only z is rewritten. (The default — symmetry enforced —
    averages front/back xy pairs to eliminate snap-induced sub-mm drift;
    see test_collapse_xy_symmetry_averages_pairs.)"""
    points_file = _write_points(tmp_path, [
        "(1.234 5.678 0.05)",
        "(9.012 3.456 0.05)",
        "(7.890 1.234 0.15)",
        "(4.567 8.901 0.15)",
    ])
    collapse_polymesh_z(
        points_file, z_extent_m=Z_EXTENT_M, enforce_xy_symmetry=False,
    )
    text = points_file.read_text()
    body_lines = [
        l for l in text.splitlines()
        if re.match(r"^\(\s*[-+0-9.]", l) and l.endswith(")")
    ]
    parsed = [list(map(float, l.strip("()").split())) for l in body_lines]
    xs = [p[0] for p in parsed]
    ys = [p[1] for p in parsed]
    assert set(xs) == {1.234, 9.012, 7.89, 4.567}
    assert set(ys) == {5.678, 3.456, 1.234, 8.901}


def test_collapse_xy_symmetry_averages_pairs(tmp_path: Path):
    """Default ``enforce_xy_symmetry=True``: lex-sorted front-back pairs
    have their xy averaged so the two faces share identical xy. Input
    has 4 points with small inter-pair xy drift (3 mm); output: each
    front-back pair sits at the pair midpoint xy. Eliminates the
    snap-induced ~10-micron xy drift observed in the v4 acceptance run
    (3 mis-aligned edges before xy-symmetrization was added)."""
    points_file = _write_points(tmp_path, [
        "(1.000 2.000 0.0625)",  # front A
        "(3.000 4.000 0.0625)",  # front B
        "(1.003 2.001 0.0875)",  # back A (3 mm drift in x, 1 mm in y)
        "(3.001 3.998 0.0875)",  # back B (1 mm drift in x, 2 mm in y)
    ])
    collapse_polymesh_z(points_file, z_extent_m=Z_EXTENT_M)
    body_lines = [
        l for l in points_file.read_text().splitlines()
        if re.match(r"^\(\s*[-+0-9.]", l) and l.endswith(")")
    ]
    pts = np.array([list(map(float, l.strip("()").split())) for l in body_lines])
    # Sort by x to identify pairs robustly
    pts = pts[np.argsort(pts[:, 0])]
    # First two rows are pair A (front + back); next two are pair B.
    # After averaging, each pair shares identical xy.
    np.testing.assert_array_almost_equal(pts[0, :2], pts[1, :2], decimal=10)
    np.testing.assert_array_almost_equal(pts[2, :2], pts[3, :2], decimal=10)
    # Pair A xy = (1.0015, 2.0005); pair B xy = (3.0005, 3.999)
    np.testing.assert_array_almost_equal(
        pts[0, :2], [1.0015, 2.0005], decimal=10,
    )
    np.testing.assert_array_almost_equal(
        pts[2, :2], [3.0005, 3.999], decimal=10,
    )


def test_collapse_produces_z_symmetric_output(tmp_path: Path):
    """Synthetic input where front and back share xy positions (as the
    middle layer of a 3D snap mesh does by construction). Post-collapse
    output preserves that xy correspondence, with front face at z=0 and
    back face at z=Z_EXTENT_M."""
    # 6 points pairing front (z≈0.2) with back (z≈0.3) at identical xy.
    xy_pairs = [(0.0, 0.0), (1.0, 0.0), (0.5, 0.7), (2.3, 1.1), (0.0, 1.5), (3.0, 0.0)]
    point_lines = []
    for x, y in xy_pairs:
        point_lines.append(f"({x} {y} 0.200)")
    for x, y in xy_pairs:
        point_lines.append(f"({x} {y} 0.300)")
    points_file = _write_points(tmp_path, point_lines)
    collapse_polymesh_z(points_file, z_extent_m=Z_EXTENT_M)

    # Re-parse and group by z.
    text = points_file.read_text()
    body_lines = [
        l for l in text.splitlines()
        if re.match(r"^\(\s*[-+0-9.]", l) and l.endswith(")")
    ]
    pts = np.array([list(map(float, l.strip("()").split())) for l in body_lines])
    front = pts[pts[:, 2] == 0.0]
    back = pts[pts[:, 2] == Z_EXTENT_M]
    assert len(front) == 6
    assert len(back) == 6
    # xy of front and back are identical when sorted
    f_sorted = front[np.lexsort((front[:, 1], front[:, 0]))]
    b_sorted = back[np.lexsort((back[:, 1], back[:, 0]))]
    np.testing.assert_array_equal(f_sorted[:, :2], b_sorted[:, :2])


def test_collapse_handles_sub_mm_spread(tmp_path: Path):
    """Real snap output has sub-mm spread within each cluster from snap
    moves. Collapse should still clamp each point to its cluster's mean
    and rescale to exactly {0, Z_EXTENT_M}."""
    points_file = _write_points(tmp_path, [
        # Front cluster: z ≈ 0.0625 with ±0.5 mm spread.
        "(0.0 0.0 0.062200)",
        "(1.0 0.0 0.062800)",
        "(0.0 1.0 0.062500)",
        # Back cluster: z ≈ 0.0875 with ±0.5 mm spread.
        "(0.0 0.0 0.087200)",
        "(1.0 0.0 0.087800)",
        "(0.0 1.0 0.087500)",
    ])
    n_total, n_changed, _, _ = collapse_polymesh_z(
        points_file, z_extent_m=Z_EXTENT_M,
    )
    assert n_total == 6
    zs = _parse_z(points_file)
    # All front → 0, all back → 0.1
    assert sorted(set(zs)) == [0.0, Z_EXTENT_M]


def test_collapse_rejects_degenerate_single_cluster(tmp_path: Path):
    """If all points fall into one cluster (e.g., subsetMesh wasn't run),
    raise rather than silently producing a flat mesh."""
    # 4 points all at z=0.05 — one cluster only.
    points_file = _write_points(tmp_path, [
        "(0.0 0.0 0.05)",
        "(1.0 0.0 0.05)",
        "(0.0 1.0 0.05)",
        "(1.0 1.0 0.05)",
    ])
    with pytest.raises(ValueError, match="degenerate"):
        collapse_polymesh_z(points_file, z_extent_m=Z_EXTENT_M)


def test_collapse_custom_z_extent(tmp_path: Path):
    """--z-extent overrides the default Z_EXTENT_M."""
    points_file = _write_points(tmp_path, [
        "(0.0 0.0 0.0)",
        "(1.0 0.0 1.0)",
    ])
    collapse_polymesh_z(points_file, z_extent_m=0.5)
    zs = _parse_z(points_file)
    assert sorted(zs) == [0.0, 0.5]
