"""Shared geometry helpers for the strong-resting-pocket lasso.

Subtask 27 (Z1 of converge-and-detect): the strong-resting lasso logic was
originally written in ``fishflow.render.plates.render_pocket_compatibility``;
that's still the source-of-truth visual. The engine needs the same
detection on the unstructured mesh so the verdict (Z2) can score on what
the engineer sees lassoed. This module hosts the shared regular-grid
implementation; the render imports it for plotting and the extractor
imports it for measurement, so the two definitions can never diverge.

Approach (per subtask 27 spec recommendation a): both consumers run the
detection on a regular sampling grid; the extractor maps grid components
back to mesh cells via cell-center nearest-neighbor. Render-grid choice
(``n_x``) becomes a verdict input — keep it tight (default 200) so the
sampling-resolution dependency is bounded.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pyvista as pv


def sample_field_on_grid(mesh: pv.DataSet, field_name: str, n_x: int = 200,
                         inset_frac: float = 0.0):
    """Sample a scalar field on a uniform xy grid; return (X, Y, F, valid).

    ``inset_frac > 0`` insets the grid from the mesh bounds — useful when
    you want to avoid sampling exactly on the wall (set 0.02 for ~2%
    inset). ``valid`` is the boolean mask from ``vtkValidPointMask``.
    """
    bounds = mesh.bounds
    x_extent = bounds[1] - bounds[0]
    y_extent = bounds[3] - bounds[2]
    inset_x = inset_frac * x_extent
    inset_y = inset_frac * y_extent
    n_y = max(20, int(round(n_x * (y_extent - 2 * inset_y) /
                            max(x_extent - 2 * inset_x, 1e-9))))
    x_grid = np.linspace(bounds[0] + inset_x, bounds[1] - inset_x, n_x)
    y_grid = np.linspace(bounds[2] + inset_y, bounds[3] - inset_y, n_y)
    X, Y = np.meshgrid(x_grid, y_grid)
    Z = np.full_like(X, (bounds[4] + bounds[5]) / 2.0)
    sample_points = np.column_stack([X.ravel(), Y.ravel(), Z.ravel()])
    sampled = pv.PolyData(sample_points).sample(mesh)
    if field_name not in sampled.point_data:
        return X, Y, np.full_like(X, np.nan), np.zeros_like(X, dtype=bool)
    F = np.asarray(sampled[field_name]).reshape(X.shape)
    if "vtkValidPointMask" in sampled.point_data:
        valid = np.asarray(sampled["vtkValidPointMask"]).reshape(X.shape).astype(bool)
    else:
        valid = np.ones_like(X, dtype=bool)
    return X, Y, F, valid


# Subtask 43 (2026-05-13): promoted from ``fishflow.render.plates`` so the
# render plates and the metrics extractor share a single stream-mask
# definition. The plates draw what this function returns; the
# ``outlet_attraction`` rule scores cells in the same mask. Single source
# of truth for "the jet" — no risk of the verdict and the rendered plate
# disagreeing about what counts as the stream.
#
# Fraction-of-max stream identification: 0.5 lands the stream around the
# upper half of whatever flow regime is delivered. Adaptive to Q —
# at low Q the threshold drops with the peak, so a sub-floor jet still
# shows up as "stream" relative to its surroundings (the failure mode
# subtask 43 fixes for the verdict path).
STREAM_FRACTION_OF_MAX: float = 0.5


def identify_stream_mask(
    V: np.ndarray, valid: np.ndarray, *,
    fraction_of_max: float = STREAM_FRACTION_OF_MAX,
    min_cell_count: int = 8,
) -> np.ndarray:
    """Identify the stream cells: V ≥ ``fraction_of_max × max(V_valid)``,
    then drop connected components below ``min_cell_count``.

    Adaptive to flow regime — at low Q the threshold drops with the peak,
    so the slow outlet stream still shows up as "stream" relative to its
    surroundings. Returns a boolean mask aligned to the input grid; an
    empty mask only when ``valid`` itself is empty (all cells invalid).

    Subtask 36: the singleton-component filter (default
    ``min_cell_count=8`` matches the ``problematic_eddy`` detection in
    the biology engine — same scale, same rationale: anything smaller
    than a coherent fluid feature is numerical noise) defends plate
    visualisations against staircase-corner spurious-high-V cells and
    other single-cell numerical artefacts.

    Subtask 43 (2026-05-13): promoted from ``fishflow.render.plates`` to
    this shared home so the render path and the extractor path use the
    same detector. The underscore-private name in the old location
    became this public ``identify_stream_mask``; renderers re-import it
    by the new name.
    """
    if V.size == 0 or not valid.any():
        return np.zeros(V.shape, dtype=bool)
    finite = valid & np.isfinite(V)
    if not finite.any():
        return np.zeros(V.shape, dtype=bool)
    v_max = float(np.nanmax(np.where(finite, V, -np.inf)))
    if v_max <= 0:
        return np.zeros(V.shape, dtype=bool)
    threshold = fraction_of_max * v_max
    mask = finite & (V >= threshold)
    if not mask.any() or min_cell_count <= 1 or mask.ndim != 2:
        # The connected-components labeller is 2D only; 1D inputs (used by
        # some unit-test profiles) skip the singleton filter entirely.
        return mask
    # Singleton filter — reuse the engine's 4-connected labeller. Drop any
    # component whose cell count is below the threshold. The 4-conn rule
    # matches the biology engine's pocket / eddy detection.
    labels, n_comps = _label_4conn(mask)
    if n_comps == 0:
        return mask
    counts = np.bincount(labels.ravel())
    keep_labels = np.where(counts >= min_cell_count)[0]
    # Label 0 is background; mask already excludes background cells so
    # leaving 0 in keep_labels is harmless.
    keep_mask = np.isin(labels, keep_labels)
    return mask & keep_mask


def wall_distance_grid(valid: np.ndarray, X: np.ndarray, Y: np.ndarray) -> np.ndarray:
    """Per-cell physical distance to the nearest wall.

    "Wall" means EITHER an invalid grid cell (baffles / mesh holes) OR the
    outer rim of the sampling grid (top / bottom / inlet / outlet edges of
    the domain). The latter matters because a fluid cell sampled right at
    y=ymin still has fluid above it but a real channel wall below — the
    valid-mask test alone misses domain-bound walls.

    Distance is computed brute-force against the *boundary* of the invalid
    region plus the outer rim — much smaller than the full invalid set and
    exact for min-distance queries. Returned in physical metres; zero for
    invalid cells.
    """
    H, W = valid.shape
    if not valid.any():
        return np.zeros_like(X, dtype=np.float32)

    # Boundary-of-invalid: an invalid cell adjacent (4-conn) to a valid cell.
    inv = ~valid
    boundary = np.zeros_like(inv)
    boundary[1:, :] |= inv[1:, :] & valid[:-1, :]
    boundary[:-1, :] |= inv[:-1, :] & valid[1:, :]
    boundary[:, 1:] |= inv[:, 1:] & valid[:, :-1]
    boundary[:, :-1] |= inv[:, :-1] & valid[:, 1:]

    bx_list = [X[boundary]]
    by_list = [Y[boundary]]

    # Domain rim: include any valid cell sitting on the outer grid edge as a
    # wall reference. Fish don't rest pressed against the channel side walls
    # (y=ymin, y=ymax) or the inlet/outlet faces (x=xmin, x=xmax).
    rim_mask = np.zeros_like(valid)
    rim_mask[0, :] = valid[0, :]
    rim_mask[-1, :] = valid[-1, :]
    rim_mask[:, 0] |= valid[:, 0]
    rim_mask[:, -1] |= valid[:, -1]
    if rim_mask.any():
        bx_list.append(X[rim_mask])
        by_list.append(Y[rim_mask])

    bx = np.concatenate(bx_list)
    by = np.concatenate(by_list)
    if bx.size == 0:
        return np.zeros_like(X, dtype=np.float32)
    boundary_pts = np.column_stack([bx, by]).astype(np.float32)

    out = np.zeros((H, W), dtype=np.float32)
    valid_pts = np.column_stack([X[valid], Y[valid]]).astype(np.float32)

    # Chunk the (n_valid, n_boundary, 2) broadcast to keep memory bounded.
    chunk = 1024
    distances = np.empty(valid_pts.shape[0], dtype=np.float32)
    for i in range(0, valid_pts.shape[0], chunk):
        seg = valid_pts[i:i + chunk]
        diff = seg[:, None, :] - boundary_pts[None, :, :]
        d = np.sqrt((diff * diff).sum(axis=2))
        distances[i:i + chunk] = d.min(axis=1)
    out[valid] = distances
    return out


@dataclass(frozen=True)
class StrongRestingComponent:
    """One connected lassoed resting region on the regular grid.

    Geometry-side aggregate; the extractor maps these back to mesh cells.

    Subtask 51 (2026-05-14): the class name is retained for backwards
    compatibility but now represents EITHER a strong-tier (V ≤ 0.5 ×
    pocket_max) or a broader-tier (V ≤ 1.0 × pocket_max) component —
    the `tier` field distinguishes them. The detector emits both in a
    single pass; the strong tier's grid_mask is a subset of the matched
    broader tier's grid_mask.
    """
    grid_mask: np.ndarray            # (H, W) bool — which grid cells belong
    bbox_xy: tuple[float, float, float, float]
    centroid_xy: tuple[float, float]
    area_m2: float
    min_bbox_dim_m: float
    n_grid_cells: int
    mean_velocity_mps: float
    grid_xy: np.ndarray              # (k, 2) — xy of every grid point inside
    # Subtask 51 — which tier this component belongs to:
    #   "strong"  — V ≤ 0.5 × pocket_max (preferred resting; diagnostic)
    #   "broader" — V ≤ 1.0 × pocket_max (tolerable resting; verdict-scored)
    tier: str = "strong"


def detect_resting_components(
    mesh: pv.DataSet,
    pocket_max: float,
    fork_length_m: float,
    n_x: int = 200,
    *,
    strong_multiplier: float = 0.5,
    broader_multiplier: float = 1.0,
) -> tuple[
    list[StrongRestingComponent],   # strong tier (V ≤ strong_multiplier × pocket_max)
    list[StrongRestingComponent],   # broader tier (V ≤ broader_multiplier × pocket_max)
    np.ndarray, np.ndarray, np.ndarray, np.ndarray,
    np.ndarray, np.ndarray,
]:
    """Subtask 51 — single-pass detector emitting BOTH tiers.

    AND-gate per tier (identical wall-clearance + width filters):
      - cell is valid (inside the mesh)
      - V ≤ (tier_multiplier × pocket_max)
      - distance to nearest wall ≥ 0.2 × fork_length (clearance)
    Width filter:
      - drop components whose narrowest bbox dimension < 0.5 × fork_length

    The strong tier's cell mask is a subset of the broader tier's cell
    mask (same wall-clearance gate, same width filter, tighter velocity
    threshold). One canonical pass guarantees the render plate's
    lasso + the extractor's PocketSummary list cannot drift.

    Returns ``(strong_components, broader_components, X, Y, Umag, valid,
    strong_mask, broader_mask)``. Masks are post-component-width-filter
    (i.e., only cells belonging to a surviving component are True), so
    callers can render the exact lasso contours the components describe.
    """
    X, Y, Umag, valid = sample_field_on_grid(mesh, "U_magnitude", n_x=n_x)
    wall_d = wall_distance_grid(valid, X, Y)

    clearance_min_m = float(fork_length_m) * 0.2

    def _detect_at_multiplier(multiplier: float, tier_label: str):
        thresh_v = float(multiplier) * float(pocket_max)
        raw_mask = (
            valid
            & (np.where(valid, Umag, np.inf) <= thresh_v)
            & (wall_d >= clearance_min_m)
        )
        comps = _label_and_filter_components(
            raw_mask, X, Y, Umag, fork_length_m, tier=tier_label,
        )
        # Post-width-filter mask: only cells inside a surviving component.
        H, W = raw_mask.shape
        kept_mask = np.zeros((H, W), dtype=bool)
        for c in comps:
            kept_mask |= c.grid_mask
        return comps, kept_mask

    strong_comps, strong_mask = _detect_at_multiplier(strong_multiplier, "strong")
    broader_comps, broader_mask = _detect_at_multiplier(broader_multiplier, "broader")

    return (
        strong_comps, broader_comps, X, Y, Umag, valid,
        strong_mask, broader_mask,
    )


def _label_4conn(mask: np.ndarray) -> tuple[np.ndarray, int]:
    """4-connected connected-components labelling on a 2D bool array.

    Pure-numpy implementation (scipy.ndimage isn't a project dep). BFS from
    each unvisited true cell. For the typical 200×80 grid this is O(N)
    with N ≈ 16k cells — fast enough that calling it once per detection
    pass is unmeasurable next to the PyVista resampling cost.
    """
    from collections import deque
    H, W = mask.shape
    labels = np.zeros((H, W), dtype=np.int32)
    next_label = 0
    for i0 in range(H):
        for j0 in range(W):
            if not mask[i0, j0] or labels[i0, j0] != 0:
                continue
            next_label += 1
            q = deque()
            q.append((i0, j0))
            labels[i0, j0] = next_label
            while q:
                i, j = q.popleft()
                # 4-conn neighbours
                if i > 0 and mask[i - 1, j] and labels[i - 1, j] == 0:
                    labels[i - 1, j] = next_label
                    q.append((i - 1, j))
                if i + 1 < H and mask[i + 1, j] and labels[i + 1, j] == 0:
                    labels[i + 1, j] = next_label
                    q.append((i + 1, j))
                if j > 0 and mask[i, j - 1] and labels[i, j - 1] == 0:
                    labels[i, j - 1] = next_label
                    q.append((i, j - 1))
                if j + 1 < W and mask[i, j + 1] and labels[i, j + 1] == 0:
                    labels[i, j + 1] = next_label
                    q.append((i, j + 1))
    return labels, next_label


def _label_and_filter_components(
    mask: np.ndarray, X: np.ndarray, Y: np.ndarray, Umag: np.ndarray,
    fork_length_m: float,
    *,
    tier: str = "strong",
) -> list[StrongRestingComponent]:
    """Run connected-components on a binary mask; filter by min bbox dimension."""
    labels, n_comps = _label_4conn(mask)
    if n_comps == 0:
        return []

    # Per-grid-cell area (regular grid → constant)
    dx = float(X[0, 1] - X[0, 0]) if X.shape[1] > 1 else 0.0
    dy = float(Y[1, 0] - Y[0, 0]) if X.shape[0] > 1 else 0.0
    cell_area = abs(dx * dy)

    min_lasso_width_m = float(fork_length_m) * 0.5

    components: list[StrongRestingComponent] = []
    for i in range(1, n_comps + 1):
        comp_mask = labels == i
        if not comp_mask.any():
            continue
        x_in = X[comp_mask]
        y_in = Y[comp_mask]
        v_in = Umag[comp_mask]
        bbox = (
            float(x_in.min()), float(x_in.max()),
            float(y_in.min()), float(y_in.max()),
        )
        w = bbox[1] - bbox[0]
        h = bbox[3] - bbox[2]
        min_dim = min(w, h)
        if min_dim < min_lasso_width_m:
            continue   # width filter — spec / render
        components.append(StrongRestingComponent(
            grid_mask=comp_mask,
            bbox_xy=bbox,
            centroid_xy=(float(x_in.mean()), float(y_in.mean())),
            area_m2=float(comp_mask.sum() * cell_area),
            min_bbox_dim_m=float(min_dim),
            n_grid_cells=int(comp_mask.sum()),
            mean_velocity_mps=float(np.nanmean(v_in)) if np.isfinite(np.nanmean(v_in)) else 0.0,
            grid_xy=np.column_stack([x_in, y_in]).astype(np.float32),
            tier=tier,
        ))
    return components


def pair_strong_into_broader(
    strong_components: list[StrongRestingComponent],
    broader_components: list[StrongRestingComponent],
) -> list[tuple[int, int]]:
    """Subtask 51 — match each strong-tier component to its enclosing broader one.

    Spatial containment via grid_mask overlap: a strong component is paired
    with the broader component whose grid_mask covers the most of its cells.
    Since strong cells are a subset of broader cells (same wall-clearance
    gate; tighter velocity threshold), the overlap is typically 100% — but
    width-filter rejection in the broader tier can technically leave a
    strong component without a surviving broader parent. That edge case
    yields ``(strong_idx, -1)`` in the returned list (orphan strong);
    callers compute ``area_ratio = 0.0`` (no broader enclosure).

    Returns ``[(strong_idx, broader_idx_or_-1), ...]`` for every strong
    component. ``-1`` marks orphans (strong with no enclosing broader).
    """
    pairs: list[tuple[int, int]] = []
    for si, s in enumerate(strong_components):
        best_idx = -1
        best_overlap = 0
        for bi, b in enumerate(broader_components):
            # Strong cells inside this broader's mask.
            overlap = int(np.sum(s.grid_mask & b.grid_mask))
            if overlap > best_overlap:
                best_overlap = overlap
                best_idx = bi
        pairs.append((si, best_idx))
    return pairs
