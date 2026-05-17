"""Subtask 44 — chamber-level descriptors aggregated over per-pool slices.

Per-feature detectors (``Feature``, ``PocketSummary``, ``PatchStats``,
``identify_stream_mask``, declared ``zones``) are flat: they don't talk
to each other. The verdict engine + biology agent + future GA optimizer
all want **chamber-level descriptors** at a level higher than per-rule
scalars: jet-to-pool ratios, feature adjacencies, symmetry, pool-by-pool
breakdown.

This module builds that surface. The dataclass interface is **locked**
(subtask 45's chamber-type categorizer consumes these fields by name —
do not rename without flagging Nate). Pairs with subtask 45 (categorizer
on top of this descriptor surface).

Approach: pure-numpy aggregation over the volumetric grid sampled by
``fishflow.metrics.geometry.sample_field_on_grid`` (same path the
renderer + the patch-attraction extractor use — single source of truth
for "what cells are in the chamber"). No new physics, no LLM in the
descriptor path.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np


# Default thresholds for "is symmetric" / "is periodic" flags. Surfaced
# as module constants so future tuning is one-line.
SYMMETRY_RESIDUAL_THRESHOLD: float = 0.10
STREAMWISE_PERIODICITY_THRESHOLD: float = 0.80
# Proximity multiplier for feature adjacency — 1.5 × slot_width captures
# pocket+jet pairs without flooding the list. Spec §4.
ADJACENCY_PROXIMITY_FACTOR_SLOT_WIDTH: float = 1.5


@dataclass(frozen=True)
class PoolDescriptor:
    """Descriptors aggregated over one pool (or the whole chamber when
    ``chamber_aggregate`` is read instead of ``per_pool[i]``).

    Subtask 44 (2026-05-14) — interface locked; subtask 45's categorizer
    reads these fields by name.
    """
    pool_index: int | None   # 0-indexed; None for the chamber_aggregate block
    x_range: tuple[float, float]
    n_cells: int
    # Velocity / TKE stats restricted to cells in this pool's x-range
    velocity_p95: float
    velocity_p99: float
    velocity_max: float
    velocity_mean: float
    tke_p95: float
    # Feature presence within the pool. Post-subtask-51 PocketSummary
    # carries tier (strong | broader) + validity (valid | too_small |
    # too_uniform). The primary ``pocket_count`` counts the verdict-
    # scored tier (broader-valid); the strong-valid + too_uniform fields
    # surface as diagnostics.
    jet_count: int
    pocket_count: int                # broader-tier valid (rule-criterion)
    pocket_count_strong_valid: int   # diagnostic
    pocket_count_too_uniform: int    # diagnostic
    eddy_count: int
    # Geometric ratios
    jet_to_pool_area_ratio: float | None
    pool_y_extent_m: float
    pool_x_extent_m: float
    # Jet centerline offset (signed): strongest-jet centroid_y minus
    # pool centerline_y. Positive = jet biased toward higher-y wall.
    # None if no jet detected in pool.
    jet_centerline_offset_m: float | None


@dataclass(frozen=True)
class FeatureAdjacency:
    """One pair of detected features within proximity_threshold_m of each
    other. Biology framing: pocket-adjacent-to-jet means fish can rest
    near the attraction stream; jet-adjacent-to-eddy means the jet's
    energy may be feeding a disorienting recirculation."""
    feature_a_type: str
    feature_b_type: str
    feature_a_centroid_xy: tuple[float, float]
    feature_b_centroid_xy: tuple[float, float]
    distance_m: float
    # "rest_adjacent_jet" | "jet_adjacent_eddy" | "other"
    interpretation: str


@dataclass(frozen=True)
class SymmetryReport:
    """y-axis mirror symmetry test on the velocity field + streamwise
    periodicity score between consecutive pools.

    Cheap-to-compute consistency check that surfaces flow-regime traits
    independently of any verdict rule. "Symmetric within 5%" is a useful
    descriptor on its own and a sanity belt against asymmetric-snap
    artifacts (the v3/v4 chamber-mode failure mode).
    """
    # Mean |U(x,y) - U(x, y_max - y)| / chamber_mean_|U|. 0 = perfect.
    y_axis_mirror_residual: float
    is_symmetric: bool
    # Cosine-similarity-based score between consecutive per-pool descriptor
    # vectors. None when len(per_pool) < 2.
    streamwise_periodicity_score: float | None
    streamwise_is_periodic: bool | None


@dataclass(frozen=True)
class ChamberDescriptors:
    """Top-level container — added to ``CaseMetrics.chamber_descriptors``."""
    per_pool: tuple[PoolDescriptor, ...]
    chamber_aggregate: PoolDescriptor
    symmetry: SymmetryReport
    adjacency: tuple[FeatureAdjacency, ...]


# ── Helpers ──────────────────────────────────────────────────────────────────


def _resolve_pool_partitions(
    case_dir: Path,
    zones,
    user_parameters: dict | None,
    chamber_bounds: tuple[float, float, float, float],
) -> list[tuple[float, float]]:
    """Return a list of (x_lo, x_hi) tuples — one per pool, streamwise.

    Priority order (subtask 44 spec §1):
      1. ``zones.json`` zones whose name starts with ``pool_`` (e.g.
         ``pool_1``, ``pool_2``) — read their ``x_range`` fields
         directly. Sort by x_lo.
      2. ``user_parameters.biological_pool_count`` — uniform streamwise
         slicing across the chamber's x extent. (Subtask 47 renamed from
         ``pool_count`` to make the biological-vs-geometric grouping
         explicit; geometric pool count derives from the STL.)
      3. Single pool spanning the whole chamber (fallback).
    """
    x_min, x_max, _, _ = chamber_bounds
    # Path 1: declared pool_* zones
    if zones:
        pool_zones = []
        for z in zones:
            name = getattr(z, "name", None)
            x_range = getattr(z, "x_range", None)
            if (
                isinstance(name, str)
                and name.startswith("pool_")
                and isinstance(x_range, tuple)
                and len(x_range) == 2
            ):
                pool_zones.append(
                    (float(x_range[0]), float(x_range[1]))
                )
        if pool_zones:
            pool_zones.sort(key=lambda r: r[0])
            return pool_zones
    # Path 2: uniform slicing by user_parameters.biological_pool_count
    n_pools = None
    if isinstance(user_parameters, dict):
        raw = user_parameters.get("biological_pool_count")
        try:
            n_pools = int(raw) if raw is not None else None
        except (TypeError, ValueError):
            n_pools = None
    if n_pools is not None and n_pools >= 1:
        if n_pools == 1:
            return [(x_min, x_max)]
        edges = np.linspace(x_min, x_max, n_pools + 1)
        return [
            (float(edges[i]), float(edges[i + 1])) for i in range(n_pools)
        ]
    # Path 3: single-pool fallback
    return [(x_min, x_max)]


def _pool_descriptor_from_slice(
    pool_index: int | None,
    x_range: tuple[float, float],
    cell_centers_xy: np.ndarray,
    umag_per_cell: np.ndarray,
    cell_areas: np.ndarray | None,
    tke_per_cell: np.ndarray | None,
    chamber_y_bounds: tuple[float, float],
    features: list,
    pockets: list,
) -> PoolDescriptor:
    """Build a PoolDescriptor over cells whose x is in ``x_range``."""
    x_lo, x_hi = x_range
    in_pool = (
        (cell_centers_xy[:, 0] >= x_lo) & (cell_centers_xy[:, 0] <= x_hi)
    )
    n_cells = int(in_pool.sum())
    if n_cells == 0 or umag_per_cell.size == 0:
        # Degenerate slice — emit a zero-filled descriptor so downstream
        # consumers can still iterate per_pool without missing entries.
        y_lo, y_hi = chamber_y_bounds
        return PoolDescriptor(
            pool_index=pool_index,
            x_range=x_range,
            n_cells=0,
            velocity_p95=0.0,
            velocity_p99=0.0,
            velocity_max=0.0,
            velocity_mean=0.0,
            tke_p95=0.0,
            jet_count=0,
            pocket_count=0,
            pocket_count_strong_valid=0,
            pocket_count_too_uniform=0,
            eddy_count=0,
            jet_to_pool_area_ratio=None,
            pool_y_extent_m=float(y_hi - y_lo),
            pool_x_extent_m=float(x_hi - x_lo),
            jet_centerline_offset_m=None,
        )
    u_slice = umag_per_cell[in_pool]
    velocity_p95 = float(np.percentile(u_slice, 95))
    velocity_p99 = float(np.percentile(u_slice, 99))
    velocity_max = float(u_slice.max())
    velocity_mean = float(u_slice.mean())
    if tke_per_cell is not None and tke_per_cell.size == umag_per_cell.size:
        tke_slice = tke_per_cell[in_pool]
        tke_p95 = float(np.percentile(tke_slice, 95))
    else:
        tke_p95 = 0.0

    # Feature counts: by feature_type with centroid in pool's x_range.
    # Restrict to validity=valid so dropouts don't inflate counts.
    jet_count = 0
    eddy_count = 0
    jet_area_sum = 0.0
    strongest_jet_centroid: tuple[float, float] | None = None
    strongest_jet_p95 = -float("inf")
    for f in features or ():
        cx = float(f.centroid_xy[0])
        if cx < x_lo or cx > x_hi:
            continue
        if getattr(f, "validity", "valid") != "valid":
            continue
        ft = f.feature_type
        if ft == "high_velocity_jet":
            jet_count += 1
            jet_area_sum += float(getattr(f, "area_m2", 0.0) or 0.0)
            p95 = float(getattr(f, "p95", 0.0) or 0.0)
            if p95 > strongest_jet_p95:
                strongest_jet_p95 = p95
                strongest_jet_centroid = (cx, float(f.centroid_xy[1]))
        elif ft == "problematic_eddy":
            eddy_count += 1

    # Pocket counts: post-subtask-51 tier + validity. Primary
    # `pocket_count` = broader-tier valid (rule-criterion). Diagnostics:
    # strong-tier valid + too_uniform (any tier).
    pocket_count_broader_valid = 0
    pocket_count_strong_valid = 0
    pocket_count_too_uniform = 0
    for p in pockets or ():
        cx = float(p.centroid_xy[0])
        if cx < x_lo or cx > x_hi:
            continue
        tier = getattr(p, "tier", "broader")
        validity = getattr(p, "validity", "valid")
        if validity == "valid" and tier == "broader":
            pocket_count_broader_valid += 1
        elif validity == "valid" and tier == "strong":
            pocket_count_strong_valid += 1
        if validity == "too_uniform":
            pocket_count_too_uniform += 1

    # Geometric ratios
    y_lo, y_hi = chamber_y_bounds
    pool_x_extent = float(x_hi - x_lo)
    pool_y_extent = float(y_hi - y_lo)
    pool_area = pool_x_extent * pool_y_extent
    if jet_count > 0 and pool_area > 0:
        jet_to_pool_area_ratio = float(jet_area_sum / pool_area)
    else:
        jet_to_pool_area_ratio = None

    if strongest_jet_centroid is not None:
        center_y = 0.5 * (y_lo + y_hi)
        jet_centerline_offset_m = float(
            strongest_jet_centroid[1] - center_y
        )
    else:
        jet_centerline_offset_m = None

    return PoolDescriptor(
        pool_index=pool_index,
        x_range=x_range,
        n_cells=n_cells,
        velocity_p95=velocity_p95,
        velocity_p99=velocity_p99,
        velocity_max=velocity_max,
        velocity_mean=velocity_mean,
        tke_p95=tke_p95,
        jet_count=jet_count,
        pocket_count=pocket_count_broader_valid,
        pocket_count_strong_valid=pocket_count_strong_valid,
        pocket_count_too_uniform=pocket_count_too_uniform,
        eddy_count=eddy_count,
        jet_to_pool_area_ratio=jet_to_pool_area_ratio,
        pool_y_extent_m=pool_y_extent,
        pool_x_extent_m=pool_x_extent,
        jet_centerline_offset_m=jet_centerline_offset_m,
    )


def _y_axis_mirror_residual(
    cell_centers_xy: np.ndarray,
    umag_per_cell: np.ndarray,
    chamber_y_bounds: tuple[float, float],
) -> float:
    """Mean |U(x, y) - U(x, y_max - y)| over the chamber, normalized by
    chamber mean |U|. 0 = perfectly y-axis-symmetric.

    Implementation: build a KDTree over cell centres; for each cell,
    query the nearest cell to its mirror coordinate. Skips cells whose
    mirror lookup returns themselves (rare degenerate case for cells
    on the y-axis midline). Uses scipy.spatial.cKDTree when available,
    falls back to numpy brute-force for small grids when scipy is
    missing.
    """
    if umag_per_cell.size == 0:
        return 0.0
    mean_u = float(umag_per_cell.mean())
    if mean_u <= 0:
        return 0.0
    y_lo, y_hi = chamber_y_bounds
    y_mirror = (y_lo + y_hi) - cell_centers_xy[:, 1]
    mirror_targets = np.column_stack([cell_centers_xy[:, 0], y_mirror])
    try:
        from scipy.spatial import cKDTree as _KDTree
        tree = _KDTree(cell_centers_xy)
        _, idx = tree.query(mirror_targets, k=1)
    except ImportError:
        # Pure-numpy brute-force fallback — O(N²); used only when scipy
        # isn't available (test environments usually have it).
        idx = np.empty(cell_centers_xy.shape[0], dtype=np.int64)
        for i in range(cell_centers_xy.shape[0]):
            d = np.linalg.norm(
                cell_centers_xy - mirror_targets[i], axis=1,
            )
            idx[i] = int(np.argmin(d))
    diff = np.abs(umag_per_cell - umag_per_cell[idx])
    return float(diff.mean() / mean_u)


def _streamwise_periodicity_score(
    per_pool: list[PoolDescriptor],
) -> float | None:
    """Cosine similarity between consecutive pools' numeric-descriptor
    vectors. Returns the MIN over all (i, i+1) pairs — captures the
    weakest link, biology-meaningful for "is the chamber's flow regime
    repeating cleanly?"

    Returns None when len(per_pool) < 2.
    """
    if len(per_pool) < 2:
        return None
    # Flatten each pool's numeric descriptors to a vector. Skip fields
    # that are None (jet_to_pool_area_ratio when no jets); replace with
    # zero so the cosine is well-defined.
    def _vec(d: PoolDescriptor) -> np.ndarray:
        return np.asarray([
            d.velocity_p95, d.velocity_p99, d.velocity_max, d.velocity_mean,
            d.tke_p95,
            float(d.jet_count), float(d.pocket_count),
            float(d.pocket_count_strong_valid),
            float(d.pocket_count_too_uniform),
            float(d.eddy_count),
            float(d.jet_to_pool_area_ratio or 0.0),
            d.pool_y_extent_m, d.pool_x_extent_m,
            float(d.jet_centerline_offset_m or 0.0),
        ], dtype=float)
    scores: list[float] = []
    for i in range(len(per_pool) - 1):
        a = _vec(per_pool[i])
        b = _vec(per_pool[i + 1])
        na = float(np.linalg.norm(a))
        nb = float(np.linalg.norm(b))
        if na == 0 or nb == 0:
            scores.append(0.0)
            continue
        scores.append(float(np.dot(a, b) / (na * nb)))
    return float(min(scores))


def _adjacency_pairs(
    features: list,
    pockets: list,
    slot_width_m: float,
) -> list[FeatureAdjacency]:
    """Enumerate feature pairs within ``ADJACENCY_PROXIMITY_FACTOR_SLOT_WIDTH ×
    slot_width_m`` of each other. Pockets count as
    ``low_velocity_pocket`` for the interpretation labelling.

    Pairs only — no chain-of-three relationships in v1.
    """
    proximity = ADJACENCY_PROXIMITY_FACTOR_SLOT_WIDTH * slot_width_m
    if proximity <= 0:
        return []

    # Collect (type, centroid_xy) tuples. Only valid features +
    # valid pockets — invalid ones aren't biologically operative.
    nodes: list[tuple[str, tuple[float, float]]] = []
    for f in features or ():
        if getattr(f, "validity", "valid") != "valid":
            continue
        nodes.append((f.feature_type, tuple(f.centroid_xy)))
    for p in pockets or ():
        if getattr(p, "validity", "valid") != "valid":
            continue
        # Pockets are "low_velocity_pocket"-class for adjacency labeling —
        # the strong/broader tier distinction is about resting-pool rule
        # scoring, not biology-adjacency framing.
        nodes.append(("low_velocity_pocket", tuple(p.centroid_xy)))

    if len(nodes) < 2:
        return []
    out: list[FeatureAdjacency] = []
    pocket_types = {"low_velocity_pocket", "strong_resting_pocket"}
    for i in range(len(nodes)):
        ta, ca = nodes[i]
        for j in range(i + 1, len(nodes)):
            tb, cb = nodes[j]
            d = float(
                np.hypot(ca[0] - cb[0], ca[1] - cb[1])
            )
            if d > proximity:
                continue
            # Interpretation per spec §4.
            types = {ta, tb}
            if types & pocket_types and "high_velocity_jet" in types:
                interp = "rest_adjacent_jet"
            elif "high_velocity_jet" in types and "problematic_eddy" in types:
                interp = "jet_adjacent_eddy"
            else:
                interp = "other"
            out.append(FeatureAdjacency(
                feature_a_type=ta,
                feature_b_type=tb,
                feature_a_centroid_xy=ca,
                feature_b_centroid_xy=cb,
                distance_m=d,
                interpretation=interp,
            ))
    return out


def build_chamber_descriptors(
    case_dir: Path,
    *,
    zones,
    features,
    pockets,
    user_parameters: dict | None,
    geometric_descriptors: dict | None = None,
) -> ChamberDescriptors | None:
    """Build the ChamberDescriptors container for the given case.

    Reads the volumetric VTK once via the same path the patch-attraction
    extractor uses (``case_dir/VTK/case_<time>.vtk``), samples |U| and k
    on a regular xy grid, then aggregates per-pool + chamber-wide
    descriptors. Returns ``None`` if the volumetric VTK can't be
    read — caller treats that as "descriptors not computed" rather than
    raising (backwards-compatible with the legacy
    no-thresholds-no-extractor path).
    """
    # Resolve the volumetric VTK path. foamToVTK uses the case_dir basename
    # as filename prefix, so pattern is <case_dir.name>_<t>.vtk.
    vtk_dir = case_dir / "VTK"
    if not vtk_dir.is_dir():
        return None
    candidates = sorted(vtk_dir.glob(f"{case_dir.name}_*.vtk"))
    if not candidates:
        return None
    def _t_of(p: Path) -> int:
        try:
            return int(p.stem.split("_")[-1])
        except (ValueError, IndexError):
            return -1
    case_vtk = max(candidates, key=_t_of)

    import pyvista as pv  # local — heavy dep
    from fishflow.metrics.geometry import sample_field_on_grid
    try:
        mesh = pv.read(str(case_vtk))
    except Exception:
        return None
    if "U" in mesh.point_data and "U_magnitude" not in mesh.point_data:
        mesh.point_data["U_magnitude"] = np.linalg.norm(
            mesh.point_data["U"], axis=1,
        )
    if "U_magnitude" not in mesh.point_data:
        if "U" in mesh.cell_data:
            cell_to_pt = mesh.cell_data_to_point_data()
            mesh.point_data["U_magnitude"] = np.linalg.norm(
                cell_to_pt.point_data["U"], axis=1,
            )
        else:
            return None
    X, Y, Umag, valid = sample_field_on_grid(mesh, "U_magnitude")
    # Restrict to valid cells (inside the chamber).
    if not valid.any():
        return None
    cell_centers_xy = np.column_stack([X[valid], Y[valid]])
    umag_per_cell = Umag[valid].astype(float)
    # Sample k for tke_p95 if available.
    if "k" in mesh.point_data or "k" in mesh.cell_data:
        _, _, K_grid, k_valid = sample_field_on_grid(mesh, "k")
        # Use the same valid mask the U sampling produced — they share
        # the same grid so the masks align.
        tke_per_cell = K_grid[valid].astype(float) if k_valid.any() else None
    else:
        tke_per_cell = None

    # Chamber bounds — use the valid cells' xy extent so out-of-mesh
    # corners of the bbox don't widen the pool slices artificially.
    chamber_x_bounds = (
        float(cell_centers_xy[:, 0].min()),
        float(cell_centers_xy[:, 0].max()),
    )
    chamber_y_bounds = (
        float(cell_centers_xy[:, 1].min()),
        float(cell_centers_xy[:, 1].max()),
    )
    chamber_bounds = (
        chamber_x_bounds[0], chamber_x_bounds[1],
        chamber_y_bounds[0], chamber_y_bounds[1],
    )
    pool_ranges = _resolve_pool_partitions(
        case_dir, zones, user_parameters, chamber_bounds,
    )

    features_list = list(features) if features else []
    pockets_list = list(pockets) if pockets else []
    per_pool: list[PoolDescriptor] = []
    for i, x_range in enumerate(pool_ranges):
        per_pool.append(_pool_descriptor_from_slice(
            pool_index=i,
            x_range=x_range,
            cell_centers_xy=cell_centers_xy,
            umag_per_cell=umag_per_cell,
            cell_areas=None,
            tke_per_cell=tke_per_cell,
            chamber_y_bounds=chamber_y_bounds,
            features=features_list,
            pockets=pockets_list,
        ))

    chamber_aggregate = _pool_descriptor_from_slice(
        pool_index=None,
        x_range=chamber_x_bounds,
        cell_centers_xy=cell_centers_xy,
        umag_per_cell=umag_per_cell,
        cell_areas=None,
        tke_per_cell=tke_per_cell,
        chamber_y_bounds=chamber_y_bounds,
        features=features_list,
        pockets=pockets_list,
    )

    residual = _y_axis_mirror_residual(
        cell_centers_xy, umag_per_cell, chamber_y_bounds,
    )
    is_symmetric = residual < SYMMETRY_RESIDUAL_THRESHOLD
    periodicity = _streamwise_periodicity_score(per_pool)
    is_periodic = (
        periodicity is not None
        and periodicity >= STREAMWISE_PERIODICITY_THRESHOLD
    )
    if periodicity is None:
        is_periodic_flag: bool | None = None
    else:
        is_periodic_flag = bool(is_periodic)
    symmetry = SymmetryReport(
        y_axis_mirror_residual=residual,
        is_symmetric=bool(is_symmetric),
        streamwise_periodicity_score=periodicity,
        streamwise_is_periodic=is_periodic_flag,
    )

    # Subtask 47: slot width sourced from STL-measured descriptors instead
    # of user_parameters.slot_width_m. When descriptors are absent or report
    # no slot (e.g., rectangular vertical_slot template), fall back to a
    # soft heuristic — chamber_width / 10 — since adjacency is a non-load-
    # bearing diagnostic, not a verdict-driving threshold.
    slot_width_m = 0.0
    if isinstance(geometric_descriptors, dict):
        slots = geometric_descriptors.get("slots") or []
        if slots:
            try:
                slot_width_m = float(slots[0]["width_m"])
            except (TypeError, ValueError, KeyError):
                slot_width_m = 0.0
        else:
            try:
                chamber_w = float(geometric_descriptors.get("chamber_width_m", 0.0))
                slot_width_m = chamber_w / 10.0
            except (TypeError, ValueError):
                slot_width_m = 0.0
    adjacency = tuple(_adjacency_pairs(
        features_list, pockets_list, slot_width_m,
    ))

    return ChamberDescriptors(
        per_pool=tuple(per_pool),
        chamber_aggregate=chamber_aggregate,
        symmetry=symmetry,
        adjacency=adjacency,
    )
