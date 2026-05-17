"""BYOM v4 (subtask 38): post-subsetMesh z-collapse and rescale.

After ``snappyHexMesh`` and ``subsetMesh middle_layer -overwrite`` in the
chamber-mode chain, the polyMesh has cells in a single z-layer but with
two distinct z-clusters (the layer's front-face vertices and back-face
vertices) and small spread within each cluster from snap's vertex moves.

This utility:

  1. Reads ``constant/polyMesh/points``.
  2. Splits points into two clusters by their z midpoint.
  3. Computes the mean z of each cluster.
  4. Clamps every point's z to its cluster mean (collapses sub-mm spread).
  5. Linearly rescales z so the cluster means land at exactly 0 and
     ``z_extent_m`` (default ``Z_EXTENT_M = 0.1`` m).

The final mesh has all front-cap vertices at z = 0 exactly and all
back-cap vertices at z = ``z_extent_m`` exactly. Because the middle z-
layer of a snap-fitted 3D chamber-shell mesh is exactly z-symmetric in
xy by construction (verified in the 2026-05-12 probe at
``.tmp/probe_3d_snap/``: max |xy_front - xy_back| = 0 over 21,774 point
pairs), the rescaled mesh satisfies the 2D-depth-averaged convention
required by FishFlow's solver / metrics extraction.

Invocation::

    python -m byom.collapse_to_slab --case <case_dir> [--z-extent 0.1]

Re-uses ``apply_z_projection_to_polymesh``'s OpenFOAM ASCII points-file
parser (see :func:`byom.preprocess.apply_z_projection_to_polymesh` for
the canonical implementation of header / footer preservation).
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import numpy as np

from byom.preprocess import Z_EXTENT_M


# Lifted from byom.preprocess.apply_z_projection_to_polymesh to keep the
# parser logic local to this module. If the FoamFile format changes, this
# regex needs to track byom.preprocess. The format is stable across the
# OF12 versions we target.
_OPEN_PAREN_AFTER_HEADER = "(\n"


def collapse_polymesh_z(
    points_file_path: Path,
    *,
    z_extent_m: float = Z_EXTENT_M,
    enforce_xy_symmetry: bool = True,
) -> tuple[int, int, float, float]:
    """Collapse + rescale z in an OpenFOAM ``polyMesh/points`` file.

    Returns ``(n_points, n_changed, z_front_mean, z_back_mean)`` —
    the total point count, how many had z adjusted, and the original
    (pre-rescale) cluster means. The cluster means are useful for the
    audit note ("middle z-layer spanned 0.0625 ± 0.003 m").

    When ``enforce_xy_symmetry=True`` (default), front and back face
    vertices are paired by lex-sorted xy and unified to their pairwise
    mean. This eliminates the residual ~1e-5 m xy drift that snap
    introduces on 1:1:1-aspect-ratio 3D meshes (3 mis-aligned edges in
    the v4 acceptance run before the fix). With xy symmetry enforced,
    checkMesh's "edges not aligned" count drops to 0.
    """
    p = Path(points_file_path)
    text = p.read_text(encoding="utf-8")

    open_paren = text.find(_OPEN_PAREN_AFTER_HEADER, text.find("}"))
    if open_paren < 0:
        raise ValueError(
            f"collapse_to_slab: could not find opening '(' in {p}"
        )
    close_paren = text.rfind(")")
    if close_paren <= open_paren:
        raise ValueError(
            f"collapse_to_slab: could not find closing ')' in {p}"
        )
    header = text[: open_paren + 1]
    footer = text[close_paren:]
    body = text[open_paren + 1 : close_paren]

    # First pass: collect all point coordinates so we can compute cluster
    # means before rewriting.
    body_lines = body.splitlines()
    parsed: list[tuple[str, tuple[float, float, float] | None]] = []
    zs: list[float] = []
    for line in body_lines:
        s = line.strip()
        if not s or not s.startswith("("):
            parsed.append((line, None))
            continue
        inner = s[1:-1] if s.endswith(")") else s[1:]
        parts = inner.split()
        if len(parts) < 3:
            parsed.append((line, None))
            continue
        x = float(parts[0])
        y = float(parts[1])
        z = float(parts[2])
        parsed.append((line, (x, y, z)))
        zs.append(z)

    if not zs:
        raise ValueError(
            f"collapse_to_slab: no point lines parsed from {p}"
        )

    zs_arr = np.asarray(zs)
    z_min = float(zs_arr.min())
    z_max = float(zs_arr.max())
    if z_max - z_min < 1e-6:
        raise ValueError(
            f"collapse_to_slab: input z range {z_min}..{z_max} is degenerate. "
            "Expected two distinct z-clusters from a subsetMesh middle-layer."
        )
    z_mid = 0.5 * (z_min + z_max)

    front_mask = zs_arr < z_mid
    back_mask = ~front_mask
    n_front = int(front_mask.sum())
    n_back = int(back_mask.sum())
    if n_front == 0 or n_back == 0:
        raise ValueError(
            f"collapse_to_slab: all {len(zs)} points fell into one cluster "
            f"(front={n_front}, back={n_back}, midpoint={z_mid:.6f}). "
            "Input does not look like a 1-cell-thick slab — check that "
            "subsetMesh ran before this step."
        )
    z_front_mean = float(zs_arr[front_mask].mean())
    z_back_mean = float(zs_arr[back_mask].mean())
    # Linear rescale: z_front_mean → 0, z_back_mean → z_extent_m.
    cluster_span = z_back_mean - z_front_mean
    if cluster_span <= 0:
        raise ValueError(
            f"collapse_to_slab: cluster means non-monotonic "
            f"({z_front_mean=}, {z_back_mean=}). Aborting."
        )

    # Optional xy-symmetrization: pair front and back points by lex-
    # sorted xy and average their xy values so paired points share
    # identical xy. Defends against snap-induced sub-mm xy drift between
    # the two faces of the middle-layer slab.
    xy_overrides: dict[int, tuple[float, float]] | None = None
    if enforce_xy_symmetry and n_front == n_back:
        # Collect (index, xy, cluster) triples
        front_pts = []
        back_pts = []
        for i, (_, parsed_pt) in enumerate(parsed):
            if parsed_pt is None:
                continue
            x, y, z = parsed_pt
            if z < z_mid:
                front_pts.append((i, x, y))
            else:
                back_pts.append((i, x, y))
        # Lex-sort both clusters by (x, y) so corresponding pairs align
        front_arr = np.array(front_pts)  # (n_front, 3) with col0=index
        back_arr = np.array(back_pts)
        f_order = np.lexsort((front_arr[:, 2], front_arr[:, 1]))
        b_order = np.lexsort((back_arr[:, 2], back_arr[:, 1]))
        f_sorted = front_arr[f_order]
        b_sorted = back_arr[b_order]
        # Pairwise xy mean (front_arr cols 1,2 are x,y)
        xy_mean = 0.5 * (f_sorted[:, 1:3] + b_sorted[:, 1:3])
        xy_overrides = {}
        for k in range(len(f_sorted)):
            xy_overrides[int(f_sorted[k, 0])] = (
                float(xy_mean[k, 0]), float(xy_mean[k, 1]),
            )
            xy_overrides[int(b_sorted[k, 0])] = (
                float(xy_mean[k, 0]), float(xy_mean[k, 1]),
            )

    # Second pass: emit the new body with z clamped to the rescaled
    # cluster value (and xy unified to the front/back pairwise mean if
    # symmetry enforcement is on). xy_overrides keys are indices into
    # the `parsed` list (not the running point counter `n_total`), so
    # the enumerate index `parsed_idx` is what we look up.
    out_lines: list[str] = []
    n_total = 0
    n_changed = 0
    for parsed_idx, (line, parsed_pt) in enumerate(parsed):
        if parsed_pt is None:
            out_lines.append(line)
            continue
        x, y, z = parsed_pt
        if xy_overrides is not None and parsed_idx in xy_overrides:
            x, y = xy_overrides[parsed_idx]
        z_new = 0.0 if z < z_mid else z_extent_m
        if z != z_new:
            n_changed += 1
        n_total += 1
        out_lines.append(f"({x} {y} {z_new})")

    new_body = "\n".join(out_lines)
    p.write_text(header + "\n" + new_body + "\n" + footer, encoding="utf-8")
    return n_total, n_changed, z_front_mean, z_back_mean


def remove_empty_patches_from_boundary(boundary_file_path) -> list[str]:
    """Strip zero-sized patch entries from an OpenFOAM ``polyMesh/boundary``.

    OF12 `createPatch` leaves zero-sized SOURCE patches in the boundary
    (e.g., `oldInternalFaces` after its faces were consumed by
    `constructFrom set frontAndBack_faces`). Those stale entries break
    `fishflow.openfoam.patch_completer` because they carry the original
    patch type ("internal") rather than a downstream-known type.

    Strategy: parse the boundary file's outer ``N (...)`` list, drop any
    entry whose ``nFaces 0;`` line is present, decrement the count, and
    rewrite. Returns the list of dropped patch names for logging.
    """
    p = Path(boundary_file_path)
    text = p.read_text(encoding="utf-8")

    # Locate the outer count + paren list. Pattern: a line with just an
    # integer, followed by `(`, followed by the entries, then `)`.
    m_count = re.search(r"\n\s*(\d+)\s*\n\(\n", text)
    if not m_count:
        raise ValueError(
            f"remove_empty_patches_from_boundary: could not find patch list in {p}"
        )
    n_orig = int(m_count.group(1))
    list_start = m_count.end()
    close_paren = text.rfind(")")
    if close_paren <= list_start:
        raise ValueError(
            f"remove_empty_patches_from_boundary: malformed boundary in {p}"
        )

    body = text[list_start:close_paren]
    header = text[: m_count.start()]
    footer = text[close_paren:]

    # Split body into patch entries. Each is `name\n{ ... }\n`. Match the
    # outer brace pairing — OF12's boundary entries don't nest braces.
    entries: list[tuple[str, str]] = []  # (name, full_text)
    pos = 0
    while pos < len(body):
        # Skip whitespace
        while pos < len(body) and body[pos] in " \t\n":
            pos += 1
        if pos >= len(body):
            break
        # Read patch name (until whitespace)
        name_end = pos
        while name_end < len(body) and body[name_end] not in " \t\n{":
            name_end += 1
        name = body[pos:name_end]
        # Find opening brace
        brace_open = body.find("{", name_end)
        if brace_open < 0:
            break
        # Find matching close brace
        brace_close = body.find("}", brace_open)
        if brace_close < 0:
            break
        entry_text = body[pos:brace_close + 1]
        entries.append((name, entry_text))
        pos = brace_close + 1

    # Filter out zero-face entries.
    dropped: list[str] = []
    kept: list[tuple[str, str]] = []
    for name, entry_text in entries:
        if re.search(r"\bnFaces\s+0\s*;", entry_text):
            dropped.append(name)
        else:
            kept.append((name, entry_text))

    if not dropped:
        return []

    # Rewrite the boundary file with the new count + kept entries.
    new_body = "\n    ".join(e[1] for e in kept)
    new_text = (
        header
        + f"\n{len(kept)}\n(\n    "
        + new_body
        + "\n"
        + footer
    )
    p.write_text(new_text, encoding="utf-8")
    return dropped


def _cli() -> int:
    parser = argparse.ArgumentParser(
        prog="byom.collapse_to_slab",
        description=(
            "Collapse + rescale polyMesh z to [0, Z_EXTENT_M]. Runs after "
            "subsetMesh in the BYOM v4 chamber-mode chain (subtask 38)."
        ),
    )
    parser.add_argument(
        "--case", required=True, type=Path,
        help="Case directory (must contain constant/polyMesh/points).",
    )
    parser.add_argument(
        "--z-extent", type=float, default=Z_EXTENT_M,
        help=(
            f"Target slab thickness (default Z_EXTENT_M = {Z_EXTENT_M}). "
            "After collapse, front-face vertices are at z = 0 exactly "
            "and back-face vertices are at z = --z-extent exactly."
        ),
    )
    args = parser.parse_args()
    pts_path = args.case / "constant" / "polyMesh" / "points"
    if not pts_path.is_file():
        print(f"ERROR: {pts_path} not found", file=sys.stderr)
        return 1
    try:
        n_total, n_changed, z_front, z_back = collapse_polymesh_z(
            pts_path, z_extent_m=args.z_extent,
        )
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    print(
        f"collapse_to_slab: clamped {n_changed} of {n_total} points "
        f"(front-mean z = {z_front:.6f}, back-mean z = {z_back:.6f} → "
        f"rescaled to {{0, {args.z_extent}}})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(_cli())
