"""Core BYOM preprocessor — STL bytes + user_parameters → OpenFOAM case files.

The public entry point is :func:`preprocess_stl`. Designed to be a pure
function (no filesystem side effects, no globals) so it works the same in
the local CLI (write the dict to disk) and the Lambda handler (base64-encode
the dict for HTTP return).

Two STL topologies are supported (subtask 35 v2):

  * ``"obstacles"`` (subtask 34 v1): the STL contains scattered baffle
    obstacles. The fluid domain is auto-padded ±0.5 m beyond the STL in x;
    snappy carves the baffles OUT of the fluid box. locationInMesh sits
    in the surrounding fluid (inlet pad).
  * ``"chamber"`` (this subtask, v2): the STL is a closed surface whose
    INTERIOR is the fluid region — the natural CAD-export workflow. The
    fluid box matches the STL bbox; snappy keeps cells INSIDE the STL and
    discards everything else. ``topoSet + createPatch`` (run by the
    pipeline) then extracts ``inlet`` / ``outlet`` patches from the
    chamber's planar end-cap faces.

``detect_topology(stl)`` picks the right path automatically via the
``closed_volume / bbox_volume`` ratio. The CLI ``--topology`` flag lets
the user override (and the auto-detection is intentionally conservative
for the ambiguous middle ground).

Hard rule: no imports from ``fishflow.*``. The byom package is a deployable
artifact independent of the main codebase.
"""

from __future__ import annotations

import datetime
import io
import json
import sys
from pathlib import Path
from typing import Any, Literal

import numpy as np
from jinja2 import Environment, FileSystemLoader, select_autoescape
from stl import mesh as _stl_mesh


# ── Geometry constants (v1 locked, v2-aware) ─────────────────────────────────

# Depth-averaged 2D thin slab. Both topologies write the STL into this slab;
# frontAndBack patches become `empty` after restamp (or directly via the
# blockMesh template's simple-mesh path).
Z_EXTENT_M: float = 0.1

# v1 obstacles-mode padding: extend the fluid domain ±PAD_X_M beyond the STL
# in x so blockMesh inlet/outlet face planes are clear of any baffle geometry.
PAD_X_M: float = 0.5

# v2 chamber-mode padding: a tiny xy pad around the STL bbox so the blockMesh
# bounding box is STRICTLY LARGER than the STL in xy. Without this, the STL's
# end caps and y-walls coincide with the blockMesh box faces; snap's behavior
# on coincident faces is ambiguous (some scaffolding patches survive snap with
# 1–2 faces, others get removed as zero-sized) and that asymmetry breaks
# createPatch's downstream face-set extraction. 2 mm pad is large enough to
# remove the coincidence without changing the simulation domain noticeably
# (one cell wide at CELLS_PER_M = 40 → 25 mm).
CHAMBER_PAD_M: float = 0.002

# Background mesh resolution target — cells per meter in xy. 40 cells/m
# (Δxy = 25 mm) matches the baseline `vertical_slot_baffled_3x2.5` mesh.
CELLS_PER_M: float = 40.0

# Chamber-mode-specific xy resolution. Kept as a dedicated constant so it
# can be tuned independently of the obstacles-mode path. Subtask 37's
# diagnosis: bumping this alone doesn't fix snap-on-2D-slab — see subtask
# 38 audit for the architectural fix (3D snap + middle-layer subset).
CHAMBER_CELLS_PER_M: float = CELLS_PER_M

# Subtask 38 (BYOM v4 chamber mode): the chamber chain builds a TEMPORARY
# 3D mesh, runs snap on it, then subsets the middle z-layer to produce
# the final 1-cell-thick 2D-depth-averaged mesh. These constants control
# the temporary 3D scaffolding.
#
# Z_THICKNESS_3D = 5 / CHAMBER_CELLS_PER_M gives nz_3d * Δxy = 5 * 0.025 m
# = 0.125 m, i.e. cube cells (aspect 1:1:1) at default resolution. The
# probe at .tmp/probe_3d_snap/ validated this configuration: snap moved
# vertices cleanly in 3D (0 negative-volume cells), the middle z-layer
# came out exactly z-symmetric (max |xy_front - xy_back| = 0.0 over 21774
# point pairs), and post-collapse checkMesh reported "Mesh OK".
Z_THICKNESS_3D_DEFAULT: float = 5.0 / CHAMBER_CELLS_PER_M
NZ_3D_DEFAULT: int = 5

# Snappy cell budget defaults. Reference 6x2.5_2pool template case is 24k
# cells; BYOM cases at 40 cells/m stay well under 50k. Defaults sized for the
# 40 cells/m baseline. Subtask 39: the actual budgets passed to snappy scale
# quadratically with `cells_per_m / 40` so that --cells-per-m 80 and
# --cells-per-m 100 don't trip snappy's `maxGlobalCells` check on the 3D
# scaffolding mesh (which scales as nx × ny × nz for chamber mode). Scaling
# happens inside `_emit_chamber_mode` / `_emit_obstacles_mode`; these
# constants stay as the 40-cells/m floor.
MAX_LOCAL_CELLS: int = 200_000
MAX_GLOBAL_CELLS: int = 400_000

# Topology auto-detection thresholds on the closed_volume / bbox_volume ratio.
# - Ratio ≥ CHAMBER_RATIO_THRESHOLD → "chamber": STL roughly fills its bbox.
# - Ratio ≤ OBSTACLES_RATIO_THRESHOLD → "obstacles": STL occupies small
#   fragments of bbox (typical of multiple scattered baffles in one STL).
# - Anything in between is "ambiguous" — default to chamber + warn.
CHAMBER_RATIO_THRESHOLD: float = 0.7
OBSTACLES_RATIO_THRESHOLD: float = 0.3

# Warning thresholds for input bounds — flag obviously-wrong-scale STLs.
WARN_BBOX_DIAG_MAX_M: float = 100.0
WARN_BBOX_DIAG_MIN_M: float = 0.5

_TEMPLATE_DIR = Path(__file__).parent / "templates"
_BYOM_VERSION = "0.2.0"

TopologyMode = Literal["auto", "chamber", "obstacles"]


# ── Public API ────────────────────────────────────────────────────────────────


def preprocess_stl(
    stl_bytes: bytes,
    user_parameters: dict,
    *,
    output_name: str = "byom_case",
    snap: bool = True,
    topology: TopologyMode = "auto",
    z_thickness_3d: float | None = None,
    nz_3d: int = NZ_3D_DEFAULT,
    cells_per_m: float | None = None,
) -> dict[str, bytes]:
    """Translate user STL + parameters into a complete OpenFOAM case directory.

    Args:
      stl_bytes: raw STL file contents (binary or ASCII; numpy-stl auto-detects).
      user_parameters: dict of user-declared geometry/flow parameters. Passed
        through into ``description.md`` for the audit trail; not used to
        modify the mesh geometry directly (the STL IS the geometry).
      output_name: name embedded in the generated description. The caller
        chooses the actual on-disk directory name.
      snap: v1 escape hatch. When ``False``, emit blockMesh-only on the
        padded fluid box (no snappy / no STL geometry baked into the mesh).
        Useful when the STL topology trips snap. ``topology`` is ignored
        when ``snap=False``.
      topology: one of ``"auto"`` (default — run :func:`detect_topology`
        and choose), ``"chamber"`` (STL interior is the fluid region —
        emit chamber-mode blockMesh + snappy + topoSet + createPatch dicts),
        ``"obstacles"`` (STL is scattered baffles — emit v1 obstacles-mode
        blockMesh + snappy + features dicts, fluid domain auto-padded).

    Returns:
      ``dict[relative_path, bytes]`` — the full case directory. Files vary
      by mode:

        * Always: ``constant/triSurface/baffles.stl``, ``zones.json``,
          ``description.md``.
        * ``snap=False`` (simple mesh): ``blockMeshDict`` at the case root.
        * Obstacles mode: ``system/blockMeshDict``, ``system/snappyHexMeshDict``,
          ``system/surfaceFeaturesDict``.
        * Chamber mode: ``system/blockMeshDict``, ``system/snappyHexMeshDict``,
          ``system/surfaceFeaturesDict``, ``system/topoSetDict``,
          ``system/createPatchDict``.

    Caller writes the dict to disk (CLI) or base64-encodes it for an HTTP
    response (Lambda).
    """
    vectors = _parse_stl_vectors(stl_bytes)
    input_bounds = _compute_bounds(vectors)

    # Subtask 47: measure slot geometry directly from the STL so the
    # case dir carries a single source-of-truth ``geometric_descriptors.json``
    # alongside the OpenFOAM dicts. Downstream consumers (translate, biology,
    # verdict engine, chamber descriptors) read this instead of trusting
    # user-declared ``slot_width_m`` / ``pool_length_m`` / ``pool_width_m``
    # (those fields were stripped from user_parameters in the same subtask).
    from byom.slot_detection import detect_slots, to_json_dict
    descriptors = detect_slots(stl_bytes)
    descriptors_dict = to_json_dict(descriptors)

    # 1. Translate STL to origin.
    dx = -input_bounds["xmin"]
    dy = -input_bounds["ymin"]
    dz = -input_bounds["zmin"]
    translated = vectors + np.array([dx, dy, dz], dtype=vectors.dtype)

    # 2. Resolve topology BEFORE flattening — chamber mode needs the STL
    #    extruded through Z_THICKNESS_3D (temporary 3D mesh), obstacles
    #    mode keeps the original Z_EXTENT_M (1-cell-thick 2D-depth-averaged).
    #    Classification uses the unflattened STL, so the bbox-volume ratio
    #    reflects the user's original geometry.
    if not snap:
        effective_topology = "obstacles"  # field unused; same blockMesh either way
        ratio = None
    else:
        ratio = _closed_to_bbox_volume_ratio(translated)
        if topology == "auto":
            effective_topology = _classify_topology(ratio)
        else:
            effective_topology = topology

    # Subtask 39: cells_per_m override knob. Defaults preserve v4 acceptance
    # behavior (40 / 40). Chamber mode also derives z_thickness_3d so that
    # 5 z-layers stay at 1:1:1 cell aspect: z_thickness_3d = 5 / cells_per_m.
    # When the caller overrides z_thickness_3d explicitly, that takes
    # precedence (defensive — keeps the v3/v4 tests' explicit-thickness path
    # alive even when cells_per_m varies).
    effective_cells_per_m = cells_per_m if cells_per_m is not None else (
        CHAMBER_CELLS_PER_M if effective_topology == "chamber" else CELLS_PER_M
    )
    effective_z_thickness_3d = (
        z_thickness_3d if z_thickness_3d is not None
        else (NZ_3D_DEFAULT / effective_cells_per_m)
    )

    # 3. Flatten z to the thin slab. Chamber mode extrudes through
    #    effective_z_thickness_3d (so snap has multiple z-layers to work
    #    with); obstacles + simple-mesh modes use Z_EXTENT_M.
    slab_z_extent = (
        effective_z_thickness_3d if effective_topology == "chamber" else Z_EXTENT_M
    )
    flat_vectors = _flatten_z_to_slab(translated, slab_z_extent)
    out_bounds = _compute_bounds(flat_vectors)
    _warn_unusual_bounds(out_bounds)

    # 4. Emit case files per topology branch.
    if not snap:
        return _emit_simple_mesh(
            flat_vectors, input_bounds, out_bounds,
            user_parameters=user_parameters, output_name=output_name,
            cells_per_m=effective_cells_per_m,
            descriptors_dict=descriptors_dict,
        )
    if effective_topology == "chamber":
        return _emit_chamber_mode(
            flat_vectors, input_bounds, out_bounds, ratio,
            user_parameters=user_parameters, output_name=output_name,
            z_thickness_3d=effective_z_thickness_3d, nz_3d=nz_3d,
            cells_per_m=effective_cells_per_m,
            descriptors_dict=descriptors_dict,
        )
    # Default / "obstacles"
    return _emit_obstacles_mode(
        flat_vectors, input_bounds, out_bounds, ratio,
        user_parameters=user_parameters, output_name=output_name,
        cells_per_m=effective_cells_per_m,
        descriptors_dict=descriptors_dict,
    )


def detect_topology(stl_bytes: bytes) -> Literal["chamber", "obstacles", "ambiguous"]:
    """Classify the STL by ``closed_volume / bbox_volume`` ratio.

    Heuristic from subtask 35:

      * ratio ≥ 0.7 → ``"chamber"`` (STL fills its bbox; closed solid
        representing a region — typical of a CAD chamber export).
      * ratio ≤ 0.3 → ``"obstacles"`` (STL occupies a small fragment of
        its bbox — typical when multiple scattered baffles share one
        STL file, with empty space between them).
      * In between → ``"ambiguous"``. Callers default to chamber + warn.

    A single isolated obstacle STL (one baffle, bbox = baffle bbox) also
    yields a high ratio and gets classified as "chamber" — that's a known
    limitation of the volume-ratio heuristic; the ``--topology obstacles``
    CLI flag is the override.
    """
    vectors = _parse_stl_vectors(stl_bytes)
    return _classify_topology(_closed_to_bbox_volume_ratio(vectors))


# ── Topology detection ────────────────────────────────────────────────────────


def _closed_to_bbox_volume_ratio(vectors: np.ndarray) -> float:
    """Compute ``|signed closed volume| / bbox volume``.

    Signed volume uses the divergence theorem: sum of signed tet volumes
    from each triangle to the origin (∑ (v1 · (v2 × v3)) / 6). Sign depends
    on triangle winding; we take the absolute value so flipped-normal STLs
    don't break the classifier.

    Bbox volume uses the AABB extent. For thin-slab inputs (z extent ≈
    Z_EXTENT_M after flattening) the ratio is computed in 3D against the
    flattened bbox, which is the right reference frame for snappy.
    """
    if vectors.shape[0] < 3 or vectors.shape[0] % 3 != 0:
        return 0.0
    tris = vectors.reshape(-1, 3, 3)
    v1, v2, v3 = tris[:, 0, :], tris[:, 1, :], tris[:, 2, :]
    signed_tet_volumes = np.einsum("ij,ij->i", v1, np.cross(v2, v3)) / 6.0
    closed_volume = float(abs(signed_tet_volumes.sum()))
    x_ext = float(vectors[:, 0].max() - vectors[:, 0].min())
    y_ext = float(vectors[:, 1].max() - vectors[:, 1].min())
    z_ext = float(vectors[:, 2].max() - vectors[:, 2].min())
    bbox_volume = max(x_ext * y_ext * max(z_ext, 1e-9), 1e-12)
    return closed_volume / bbox_volume


def _classify_topology(
    ratio: float,
) -> Literal["chamber", "obstacles", "ambiguous"]:
    if ratio >= CHAMBER_RATIO_THRESHOLD:
        return "chamber"
    if ratio <= OBSTACLES_RATIO_THRESHOLD:
        return "obstacles"
    return "ambiguous"


# ── Chamber-mode interior point ───────────────────────────────────────────────


def _chamber_location_in_mesh(
    flat_vectors: np.ndarray, out_bounds: dict[str, float],
) -> tuple[float, float, float]:
    """Pick an ``(x, y, z)`` point inside the chamber for snappy.

    Strategy:
      1. Try the xy centroid of the bbox first — usually inside the chamber
         for a convex-ish shape.
      2. If that point lies outside the closed STL (point-in-polygon test
         on the xy footprint), scan along x at mid-y looking for a point
         inside.
      3. If still no luck, raise — the STL is too pathological for the v2
         heuristic and the user needs to supply ``--no-snap`` or a
         hand-tuned location override (deferred to v3).

    The point-in-polygon test runs on the union of xy-projected triangles
    via a simple ray-cast count. The STL's z extent is the thin slab
    ``[0, Z_EXTENT_M]``; z of the chosen point is the mid-slab.
    """
    # 2D footprint: project every triangle to xy. Treat the union of
    # projected triangles as a polygon (it is — sketch.stl's z=0 face
    # tessellates the chamber outline).
    tris = flat_vectors.reshape(-1, 3, 3)
    # Pick the z=0 triangle subset for the in-polygon test; they tile the
    # chamber footprint cleanly. Tolerate floating-point drift around 0.
    z_floor_mask = (tris[:, :, 2] < 1e-6).all(axis=1)
    if z_floor_mask.any():
        footprint = tris[z_floor_mask][:, :, :2]
    else:
        # Degenerate / 2D-only STL — every triangle projects to the footprint.
        footprint = tris[:, :, :2]

    x_mid = 0.5 * (out_bounds["xmin"] + out_bounds["xmax"])
    y_mid = 0.5 * (out_bounds["ymin"] + out_bounds["ymax"])
    candidate = (x_mid, y_mid, Z_EXTENT_M / 2.0)
    if _point_in_triangle_union(candidate[0], candidate[1], footprint):
        return candidate

    # Scan along x at mid-y for an interior point. 50 samples × bbox x extent
    # is plenty to find a hit on any non-pathological chamber.
    xs = np.linspace(out_bounds["xmin"], out_bounds["xmax"], 50)[1:-1]
    for x in xs:
        if _point_in_triangle_union(float(x), y_mid, footprint):
            return (float(x), y_mid, Z_EXTENT_M / 2.0)

    # 2D scan as last resort.
    ys = np.linspace(out_bounds["ymin"], out_bounds["ymax"], 30)[1:-1]
    for y in ys:
        for x in xs:
            if _point_in_triangle_union(float(x), float(y), footprint):
                return (float(x), float(y), Z_EXTENT_M / 2.0)

    raise ValueError(
        "Could not find an interior point inside the chamber STL — the "
        "geometry may be too non-convex / multi-region for v2's "
        "bbox-centroid + scan heuristic. Try --no-snap (v1 fallback) "
        "or simplify the STL."
    )


def _point_in_triangle_union(x: float, y: float, footprint: np.ndarray) -> bool:
    """Return True if (x, y) lies inside any triangle in ``footprint``.

    ``footprint`` shape: ``(n_tris, 3, 2)`` — each row is the xy of a
    triangle. Uses barycentric-coordinate sign test; vectorised over all
    triangles for a single point.
    """
    if footprint.shape[0] == 0:
        return False
    a = footprint[:, 0, :]
    b = footprint[:, 1, :]
    c = footprint[:, 2, :]
    # Vectors
    v0 = c - a
    v1 = b - a
    v2 = np.array([x, y]) - a
    # Dot products
    dot00 = np.einsum("ij,ij->i", v0, v0)
    dot01 = np.einsum("ij,ij->i", v0, v1)
    dot02 = np.einsum("ij,ij->i", v0, v2)
    dot11 = np.einsum("ij,ij->i", v1, v1)
    dot12 = np.einsum("ij,ij->i", v1, v2)
    inv_denom = 1.0 / np.where(
        np.abs(dot00 * dot11 - dot01 * dot01) > 1e-18,
        dot00 * dot11 - dot01 * dot01,
        np.inf,
    )
    u = (dot11 * dot02 - dot01 * dot12) * inv_denom
    v = (dot00 * dot12 - dot01 * dot02) * inv_denom
    inside = (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1.0 + 1e-9)
    return bool(inside.any())


# ── Per-topology emitters ─────────────────────────────────────────────────────


def _emit_simple_mesh(
    flat_vectors: np.ndarray,
    input_bounds: dict[str, float],
    out_bounds: dict[str, float],
    *,
    user_parameters: dict,
    output_name: str,
    cells_per_m: float = CELLS_PER_M,
    descriptors_dict: dict,
) -> dict[str, bytes]:
    """``--no-snap`` path: blockMesh-only on the padded fluid box. No STL
    geometry baked into the mesh; the STL is still written to triSurface
    for audit. ``frontAndBack`` declared as ``empty`` directly (no
    restamp needed)."""
    fluid_xmin = -PAD_X_M
    fluid_xmax = out_bounds["xmax"] + PAD_X_M
    fluid_ymin = 0.0
    fluid_ymax = out_bounds["ymax"]
    nx = max(1, int(round((fluid_xmax - fluid_xmin) * cells_per_m)))
    ny = max(1, int(round((fluid_ymax - fluid_ymin) * cells_per_m)))

    env = _jinja_env()
    block_mesh = env.get_template("blockMeshDict_obstacles.j2").render(
        xmin=fluid_xmin, xmax=fluid_xmax,
        ymin=fluid_ymin, ymax=fluid_ymax,
        z_extent_m=Z_EXTENT_M, pad_x_m=PAD_X_M,
        nx=nx, ny=ny, frontandback_empty=True,
    )
    description = _render_description(
        env, output_name, input_bounds, out_bounds, flat_vectors,
        fluid_xmin, fluid_xmax, fluid_ymin, fluid_ymax,
        nx, ny, user_parameters, topology_label="simple (--no-snap)",
        ratio=None,
        descriptors_dict=descriptors_dict,
    )
    return {
        "blockMeshDict": _to_bytes(block_mesh),
        "constant/triSurface/baffles.stl": _emit_stl(flat_vectors),
        "zones.json": _to_bytes(json.dumps({"zones": []}, indent=2) + "\n"),
        "description.md": _to_bytes(description),
        "geometric_descriptors.json": _to_bytes(
            json.dumps(descriptors_dict, indent=2) + "\n"
        ),
    }


def _emit_obstacles_mode(
    flat_vectors: np.ndarray,
    input_bounds: dict[str, float],
    out_bounds: dict[str, float],
    ratio: float | None,
    *,
    user_parameters: dict,
    output_name: str,
    cells_per_m: float = CELLS_PER_M,
    descriptors_dict: dict,
) -> dict[str, bytes]:
    """v1 path: fluid domain auto-padded ±PAD_X_M beyond the STL in x;
    snappy carves the STL out as obstacles; locationInMesh sits in the
    inlet pad."""
    fluid_xmin = -PAD_X_M
    fluid_xmax = out_bounds["xmax"] + PAD_X_M
    fluid_ymin = 0.0
    fluid_ymax = out_bounds["ymax"]
    nx = max(1, int(round((fluid_xmax - fluid_xmin) * cells_per_m)))
    ny = max(1, int(round((fluid_ymax - fluid_ymin) * cells_per_m)))
    location_in_mesh = (
        (fluid_xmin + 0.0) / 2.0,
        (fluid_ymin + fluid_ymax) / 2.0,
        Z_EXTENT_M / 2.0,
    )

    # Scale snappy cell budgets with cells_per_m (see _emit_chamber_mode).
    cell_scale = max(1.0, (cells_per_m / CELLS_PER_M) ** 2 * 1.5)
    max_local = int(MAX_LOCAL_CELLS * cell_scale)
    max_global = int(MAX_GLOBAL_CELLS * cell_scale)

    env = _jinja_env()
    block_mesh = env.get_template("blockMeshDict_obstacles.j2").render(
        xmin=fluid_xmin, xmax=fluid_xmax,
        ymin=fluid_ymin, ymax=fluid_ymax,
        z_extent_m=Z_EXTENT_M, pad_x_m=PAD_X_M,
        nx=nx, ny=ny, frontandback_empty=False,
    )
    snappy_dict = env.get_template("snappyHexMeshDict_obstacles.j2").render(
        max_local_cells=max_local,
        max_global_cells=max_global,
        location_in_mesh_x=location_in_mesh[0],
        location_in_mesh_y=location_in_mesh[1],
        location_in_mesh_z=location_in_mesh[2],
    )
    features_dict = env.get_template("surfaceFeaturesDict.j2").render()
    description = _render_description(
        env, output_name, input_bounds, out_bounds, flat_vectors,
        fluid_xmin, fluid_xmax, fluid_ymin, fluid_ymax,
        nx, ny, user_parameters, topology_label="obstacles",
        ratio=ratio,
        descriptors_dict=descriptors_dict,
    )
    return {
        "system/blockMeshDict": _to_bytes(block_mesh),
        "system/snappyHexMeshDict": _to_bytes(snappy_dict),
        "system/surfaceFeaturesDict": _to_bytes(features_dict),
        "constant/triSurface/baffles.stl": _emit_stl(flat_vectors),
        "zones.json": _to_bytes(json.dumps({"zones": []}, indent=2) + "\n"),
        "description.md": _to_bytes(description),
        "geometric_descriptors.json": _to_bytes(
            json.dumps(descriptors_dict, indent=2) + "\n"
        ),
    }


def _emit_chamber_mode(
    flat_vectors: np.ndarray,
    input_bounds: dict[str, float],
    out_bounds: dict[str, float],
    ratio: float | None,
    *,
    user_parameters: dict,
    output_name: str,
    z_thickness_3d: float = Z_THICKNESS_3D_DEFAULT,
    nz_3d: int = NZ_3D_DEFAULT,
    cells_per_m: float = CHAMBER_CELLS_PER_M,
    descriptors_dict: dict,
) -> dict[str, bytes]:
    """v4 path (subtask 38): build a TEMPORARY 3D mesh (nz_3d z-layers
    spanning z=[0, z_thickness_3d]), let snap fit walls freely in 3D
    where skewness checks don't fight the 2D-slab convention, then the
    downstream smoke_test.sh chain subsets the middle z-layer and uses
    ``byom.collapse_to_slab`` to rescale to the canonical Z_EXTENT_M
    slab. The final mesh is 1-cell-thick in z and z-symmetric by
    construction (verified by the 2026-05-12 probe at
    ``.tmp/probe_3d_snap/``: max |xy_front - xy_back| = 0 over 21774
    point pairs)."""
    fluid_xmin = out_bounds["xmin"] - CHAMBER_PAD_M
    fluid_xmax = out_bounds["xmax"] + CHAMBER_PAD_M
    fluid_ymin = out_bounds["ymin"] - CHAMBER_PAD_M
    fluid_ymax = out_bounds["ymax"] + CHAMBER_PAD_M
    nx = max(1, int(round((fluid_xmax - fluid_xmin) * cells_per_m)))
    ny = max(1, int(round((fluid_ymax - fluid_ymin) * cells_per_m)))

    # locationInMesh is placed at mid-3D so it lies inside the chamber
    # after the STL is extruded through [0, z_thickness_3d].
    cx, cy, _ = _chamber_location_in_mesh(flat_vectors, out_bounds)
    location_in_mesh = (cx, cy, z_thickness_3d / 2.0)

    # Selection tolerance for the inlet/outlet topoSet boxes: half a cell
    # width gives the box a 1-cell-thick slab at each x extreme.
    selection_tol = 0.5 / cells_per_m

    # Middle z-layer bounds for the subsetMesh selection. With nz_3d=5
    # and z_thickness_3d=0.125, layer thickness = 0.025 m and the middle
    # layer spans z=[0.05, 0.075] (cell index 2 of 0..4).
    dz_3d = z_thickness_3d / nz_3d
    mid_layer = nz_3d // 2
    z_slice_lo = mid_layer * dz_3d
    z_slice_hi = (mid_layer + 1) * dz_3d

    # Scale snappy cell budgets with cells_per_m so that 80 / 100 cells/m
    # don't trip maxGlobalCells. xy scales quadratically with cells_per_m,
    # z stays at nz_3d, so the 3D scaffolding cell count scales as
    # (cells_per_m / 40)^2. Add a 1.5x safety margin.
    cell_scale = max(1.0, (cells_per_m / CELLS_PER_M) ** 2 * 1.5)
    max_local = int(MAX_LOCAL_CELLS * cell_scale)
    max_global = int(MAX_GLOBAL_CELLS * cell_scale)

    env = _jinja_env()
    block_mesh = env.get_template("blockMeshDict_chamber.j2").render(
        xmin=fluid_xmin, xmax=fluid_xmax,
        ymin=fluid_ymin, ymax=fluid_ymax,
        z_thickness_3d=z_thickness_3d,
        nx=nx, ny=ny, nz_3d=nz_3d,
    )
    snappy_dict = env.get_template("snappyHexMeshDict_chamber.j2").render(
        max_local_cells=max_local,
        max_global_cells=max_global,
        location_in_mesh_x=location_in_mesh[0],
        location_in_mesh_y=location_in_mesh[1],
        location_in_mesh_z=location_in_mesh[2],
    )
    features_dict = env.get_template("surfaceFeaturesDict.j2").render()
    # Inlet/outlet topoSet operates AFTER collapse_to_slab rescales z to
    # [0, Z_EXTENT_M], so the z bounds reference Z_EXTENT_M, not the
    # temporary 3D thickness.
    toposet_dict = env.get_template("topoSetDict.j2").render(
        selection_tol=selection_tol,
        inlet_box_xmin=fluid_xmin - 0.1,
        inlet_box_xmax=fluid_xmin + selection_tol,
        inlet_box_ymin=fluid_ymin - 1.0,
        inlet_box_ymax=fluid_ymax + 1.0,
        inlet_box_zmin=-1.0,
        inlet_box_zmax=Z_EXTENT_M + 1.0,
        outlet_box_xmin=fluid_xmax - selection_tol,
        outlet_box_xmax=fluid_xmax + 0.1,
        outlet_box_ymin=fluid_ymin - 1.0,
        outlet_box_ymax=fluid_ymax + 1.0,
        outlet_box_zmin=-1.0,
        outlet_box_zmax=Z_EXTENT_M + 1.0,
    )
    # Middle z-layer cellSet topoSet runs BEFORE collapse_to_slab, so
    # bounds reference the temporary 3D thickness.
    toposet_slice_dict = env.get_template("topoSetDict_slice.j2").render(
        z_slice_lo=z_slice_lo, z_slice_hi=z_slice_hi,
    )
    create_patch_dict = env.get_template("createPatchDict.j2").render()
    description = _render_description(
        env, output_name, input_bounds, out_bounds, flat_vectors,
        fluid_xmin, fluid_xmax, fluid_ymin, fluid_ymax,
        nx, ny, user_parameters, topology_label="chamber",
        ratio=ratio,
        location_in_mesh=location_in_mesh,
        descriptors_dict=descriptors_dict,
    )
    return {
        "system/blockMeshDict": _to_bytes(block_mesh),
        "system/snappyHexMeshDict": _to_bytes(snappy_dict),
        "system/surfaceFeaturesDict": _to_bytes(features_dict),
        "system/topoSetDict": _to_bytes(toposet_dict),
        "system/topoSetDict_slice": _to_bytes(toposet_slice_dict),
        "system/createPatchDict": _to_bytes(create_patch_dict),
        "constant/triSurface/baffles.stl": _emit_stl(flat_vectors),
        "zones.json": _to_bytes(json.dumps({"zones": []}, indent=2) + "\n"),
        "description.md": _to_bytes(description),
        "geometric_descriptors.json": _to_bytes(
            json.dumps(descriptors_dict, indent=2) + "\n"
        ),
    }


def _render_description(
    env: Environment,
    output_name: str,
    input_bounds: dict[str, float],
    out_bounds: dict[str, float],
    flat_vectors: np.ndarray,
    fluid_xmin: float, fluid_xmax: float,
    fluid_ymin: float, fluid_ymax: float,
    nx: int, ny: int,
    user_parameters: dict,
    *,
    topology_label: str,
    ratio: float | None,
    location_in_mesh: tuple[float, float, float] | None = None,
    descriptors_dict: dict,
) -> str:
    """Render description.md with provenance for the chosen topology branch."""
    return env.get_template("description.md.j2").render(
        output_name=output_name,
        generated_at=datetime.datetime.now(datetime.UTC).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
        input_xmin=input_bounds["xmin"], input_xmax=input_bounds["xmax"],
        input_ymin=input_bounds["ymin"], input_ymax=input_bounds["ymax"],
        input_zmin=input_bounds["zmin"], input_zmax=input_bounds["zmax"],
        out_xmin_stl=out_bounds["xmin"], out_xmax_stl=out_bounds["xmax"],
        out_ymin_stl=out_bounds["ymin"], out_ymax_stl=out_bounds["ymax"],
        z_extent_m=Z_EXTENT_M,
        n_triangles=int(len(flat_vectors) // 3),
        fluid_xmin=fluid_xmin, fluid_xmax=fluid_xmax,
        fluid_ymin=fluid_ymin, fluid_ymax=fluid_ymax,
        pad_x_m=PAD_X_M,
        nx=nx, ny=ny,
        cells_per_m=(
            CHAMBER_CELLS_PER_M if topology_label == "chamber" else CELLS_PER_M
        ),
        user_parameters_json=json.dumps(
            user_parameters, indent=2, sort_keys=True,
        ),
        byom_version=_BYOM_VERSION,
        topology_label=topology_label,
        volume_ratio=ratio,
        location_in_mesh=location_in_mesh,
        descriptors=descriptors_dict,
    )


# ── Internals (shared) ────────────────────────────────────────────────────────


def _parse_stl_vectors(stl_bytes: bytes) -> np.ndarray:
    mesh_obj = _stl_mesh.Mesh.from_file(
        "<bytes>", fh=io.BytesIO(stl_bytes), calculate_normals=False,
    )
    vectors = np.asarray(mesh_obj.vectors, dtype=np.float64)
    if vectors.size == 0:
        raise ValueError("STL has zero triangles")
    return vectors.reshape(-1, 3)


def _compute_bounds(vertices: np.ndarray) -> dict[str, float]:
    return {
        "xmin": float(vertices[:, 0].min()),
        "xmax": float(vertices[:, 0].max()),
        "ymin": float(vertices[:, 1].min()),
        "ymax": float(vertices[:, 1].max()),
        "zmin": float(vertices[:, 2].min()),
        "zmax": float(vertices[:, 2].max()),
    }


def _flatten_z_to_slab(vertices: np.ndarray, z_extent_m: float) -> np.ndarray:
    """Project each vertex to z = 0 or z = z_extent_m, whichever is nearer.

    Preserves the xy outline of the STL; discards the user's z-extent.
    Resulting STL has all vertices at exactly one of the two thin-slab z
    planes; downstream snappy + checkMesh accept it cleanly under the
    2D-depth-averaged "edges perpendicular to empty directions" rule.
    """
    out = vertices.copy()
    z = out[:, 2]
    z_min = float(z.min())
    z_max = float(z.max())
    z_range = z_max - z_min
    if z_range < 1e-9:
        out[:, 2] = 0.0
        return out
    z_mid = (z_min + z_max) / 2.0
    out[:, 2] = np.where(z >= z_mid, z_extent_m, 0.0)
    return out


def _emit_stl(vertices: np.ndarray) -> bytes:
    if vertices.shape[0] % 3 != 0:
        raise ValueError(
            f"vertex count {vertices.shape[0]} not divisible by 3"
        )
    n_tris = vertices.shape[0] // 3
    data = np.zeros(n_tris, dtype=_stl_mesh.Mesh.dtype)
    data["vectors"] = vertices.reshape(n_tris, 3, 3)
    m = _stl_mesh.Mesh(data, remove_empty_areas=False)
    buf = io.BytesIO()
    m.save("<bytes>", fh=buf, mode=_stl_mesh.stl.Mode.BINARY)
    return buf.getvalue()


def _to_bytes(text: str) -> bytes:
    return text.encode("utf-8")


def _jinja_env() -> Environment:
    return Environment(
        loader=FileSystemLoader(str(_TEMPLATE_DIR)),
        autoescape=select_autoescape(disabled_extensions=("j2",)),
        keep_trailing_newline=True,
    )


def _warn_unusual_bounds(bounds: dict[str, float]) -> None:
    dx = bounds["xmax"] - bounds["xmin"]
    dy = bounds["ymax"] - bounds["ymin"]
    diag = float(np.hypot(dx, dy))
    if diag > WARN_BBOX_DIAG_MAX_M:
        print(
            f"WARNING: STL bbox diagonal is {diag:.1f} m — unusually large; "
            f"BYOM assumes meters. Did you forget to convert from mm?",
            file=sys.stderr,
        )
    elif diag < WARN_BBOX_DIAG_MIN_M:
        print(
            f"WARNING: STL bbox diagonal is {diag:.3f} m — unusually small; "
            f"BYOM assumes meters. Did you forget to convert from inches/cm?",
            file=sys.stderr,
        )


# Legacy polyMesh z-projection helpers (``project_z_to_slab``,
# ``apply_z_projection_to_polymesh``, ``_project_z_cli``) were removed.
# They were superseded by ``byom.collapse_to_slab`` (v4 Path A:
# 3D snap → middle-z-layer subset → collapse + rescale). The v4 pipeline
# doesn't reach them; no in-repo caller remained.


__all__ = [
    "preprocess_stl",
    "detect_topology",
    "Z_EXTENT_M",
    "PAD_X_M",
    "CELLS_PER_M",
    "CHAMBER_RATIO_THRESHOLD",
    "OBSTACLES_RATIO_THRESHOLD",
]
