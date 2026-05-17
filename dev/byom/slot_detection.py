"""Subtask 47 — STL geometric measurement (slot widths, chamber bbox).

Pre-subtask-47 the pipeline trusted ``user_parameters.slot_width_m`` etc.
from input.json. On sketch-2.stl the user declared ``slot_width_m = 0.30``
while the STL's actual slot opening was 0.381 m. The drift silently fed
into the omega-init mixing length, the outlet_attraction width threshold,
and the feature-adjacency proximity factor.

Fix: STL is canonical. This module walks the baffle boundary polylines
in the xy projection and emits a list of detected slot pairs.

Lives in ``byom/`` (not ``fishflow/``) so that the byom package can
import it without breaking the "byom is fishflow-independent" deployable
rule. ``fishflow/geometry/slot_detection.py`` re-exports the public API
for downstream consumers.

## Algorithm

The spec proposed "find interior boundary loops = baffles." That works
for STLs where each baffle is a physically-separate closed surface
(multi-region STL). The actual BYOM CAD-export workflow (sketch-2.stl)
produces a SINGLE closed outer surface whose footprint has re-entrant
corners forming the baffles — one boundary loop, concave polygon.

Updated algorithm handles BOTH topologies:

1. Parse STL → triangles via numpy-stl.
2. Filter to one cap (z=z_min triangles only — avoid double-counting
   the front + back caps of a 2D-extruded STL).
3. Project to xy + dedupe vertices by snapping to 1e-6 m tolerance.
4. Build edge graph; boundary edges = edges in only one cap triangle.
5. Chain boundary edges into closed loops.

  **Case A — multiple loops** (interior baffle islands):
    6a. Outer loop = largest |signed area| (Shoelace).
    7a. Interior loops = baffles. Classify each by centroid y vs
        ``channel_midline_y``.
    8a. Walk each baffle's xy polyline; for top baffles take min-y
        vertex as the inner-edge extremum; for bottom baffles take
        max-y.

  **Case B — single concave outer loop** (re-entrant baffles):
    6b. The single boundary loop IS the chamber outline. Walk it;
        identify "wall segments" (consecutive vertices that sit on one
        of the chamber bbox edges within tolerance) and "baffle
        segments" (the intervening runs departing inward).
    7b. Classify each baffle segment by which wall it departs from:
        top wall (y≈y_max) → top baffle; bottom wall (y≈y_min) →
        bottom baffle; inlet (x≈x_min) / outlet (x≈x_max) → ignore
        (end walls aren't slot-forming).
    8b. Inner-edge extremum: for top baffles, min y over the segment's
        vertices; for bottom baffles, max y.

9. Pair top + bottom baffle extrema by streamwise x-proximity (sort
   each side by centroid x, pair index-i with index-i).
10. Emit a SlotMeasurement per pair, ordered by streamwise x.

## Robustness fallbacks

When the algorithm can't produce a clean pairing, ``measurement_confidence``
flips to ``"low"`` and ``confidence_notes`` carries a human-readable
explanation. Three known degenerate cases:

- Unbalanced top/bottom baffle counts → best-effort pairing.
- Baffle's leftmost/rightmost vertex IS its extremum (no inner-edge
  protrusion) → "non-slot pier".
- Zero baffle polylines → ``slots=()``, confidence ``"high"`` (rectangular
  chamber, the ``vertical_slot`` template case).

2D-only today. The algorithm operates on xy-projected vertices; 3D
extension is deferred.
"""

from __future__ import annotations

import io
import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np


# Snap tolerance for vertex deduplication (m). 1e-6 = 1 micron. STL writers
# sometimes emit ostensibly-identical vertices with float-precision drift;
# without dedupe the edge graph fragments and boundary-loop chaining fails.
_VERTEX_SNAP_TOLERANCE_M: float = 1e-6


@dataclass(frozen=True)
class SlotMeasurement:
    """One detected slot pair from the STL geometry.

    Subtask 47 (2026-05-15) — locked interface; downstream consumers
    (verdict engine, biology prompt, derived_values) read these fields
    by name.
    """
    x: float                              # streamwise mean of upper + lower edge x
    width_m: float                        # y-distance between upper + lower edges
    midline_y: float                      # (upper_y + lower_y) / 2
    upper_edge_xy: tuple[float, float]
    lower_edge_xy: tuple[float, float]
    slope: float                          # (upper_y − lower_y) / (upper_x − lower_x), 0 if x's match


@dataclass(frozen=True)
class GeometricDescriptors:
    """Top-level container — emitted as ``geometric_descriptors.json``
    alongside each BYOM mesh (or hand-authored alongside template
    meshes). The companion JSON serialisation is via
    :func:`to_json_dict` / :func:`from_json_dict`."""
    slots: tuple[SlotMeasurement, ...]
    chamber_bbox: tuple[float, float, float, float]   # (x_min, x_max, y_min, y_max)
    chamber_length_m: float
    chamber_width_m: float
    channel_midline_y: float
    measurement_confidence: str            # "high" | "low"
    confidence_notes: tuple[str, ...]


# ── Public detection entry point ─────────────────────────────────────────────


def detect_slots(stl_bytes: bytes) -> GeometricDescriptors:
    """Parse STL bytes and detect slot geometry in the xy projection.

    Pure function — no FS side effects, no logging. Returns a
    :class:`GeometricDescriptors` whose ``slots`` is empty when the
    chamber has no interior boundary loops (rectangular pool template),
    or populated with one ``SlotMeasurement`` per detected baffle pair
    ordered by streamwise x.
    """
    triangles = _parse_stl_xy_triangles(stl_bytes)
    if triangles.size == 0:
        # Empty STL — pathological input. Return a "high" confidence
        # result with empty slots so the caller can surface a clear
        # diagnostic upstream.
        return GeometricDescriptors(
            slots=(),
            chamber_bbox=(0.0, 0.0, 0.0, 0.0),
            chamber_length_m=0.0,
            chamber_width_m=0.0,
            channel_midline_y=0.0,
            measurement_confidence="high",
            confidence_notes=("STL has zero triangles",),
        )
    # Chamber bbox lives in the projected triangle vertices' xy extent.
    flat_pts = triangles.reshape(-1, 2)
    x_min = float(flat_pts[:, 0].min())
    x_max = float(flat_pts[:, 0].max())
    y_min = float(flat_pts[:, 1].min())
    y_max = float(flat_pts[:, 1].max())
    chamber_bbox = (x_min, x_max, y_min, y_max)
    channel_midline_y = 0.5 * (y_min + y_max)

    # Dedupe + index vertices.
    vertex_id, vertices_xy = _dedupe_vertices(triangles)
    # Build edge graph — count each edge's appearance across triangles.
    edge_counts: dict[tuple[int, int], int] = defaultdict(int)
    n_tris = triangles.shape[0]
    for t in range(n_tris):
        v0 = vertex_id[t, 0]
        v1 = vertex_id[t, 1]
        v2 = vertex_id[t, 2]
        for a, b in ((v0, v1), (v1, v2), (v2, v0)):
            edge = (a, b) if a < b else (b, a)
            # Skip degenerate (zero-length) edges (collinear projections
            # from 2D-collapsed STLs).
            if edge[0] == edge[1]:
                continue
            edge_counts[edge] += 1

    boundary_edges = {e for e, c in edge_counts.items() if c == 1}
    if not boundary_edges:
        # Closed manifold with no boundary — should be unreachable for
        # the typical 2D-extruded STL, but defensive.
        return GeometricDescriptors(
            slots=(),
            chamber_bbox=chamber_bbox,
            chamber_length_m=x_max - x_min,
            chamber_width_m=y_max - y_min,
            channel_midline_y=channel_midline_y,
            measurement_confidence="low",
            confidence_notes=(
                "no boundary edges detected — STL appears to be a closed "
                "manifold without xy-projected boundary loops",
            ),
        )

    # Chain boundary edges into closed loops.
    loops = _chain_boundary_loops(boundary_edges)
    if not loops:
        return GeometricDescriptors(
            slots=(),
            chamber_bbox=chamber_bbox,
            chamber_length_m=x_max - x_min,
            chamber_width_m=y_max - y_min,
            channel_midline_y=channel_midline_y,
            measurement_confidence="low",
            confidence_notes=(
                "boundary edges did not chain into any closed loop",
            ),
        )

    # Outer loop = largest |signed area|. Other loops = interior baffles.
    loop_areas = [
        abs(_signed_area(vertices_xy, loop)) for loop in loops
    ]
    outer_idx = int(np.argmax(loop_areas))
    baffle_loops_interior = [
        loops[i] for i in range(len(loops)) if i != outer_idx
    ]

    top_baffles: list[dict] = []
    bottom_baffles: list[dict] = []
    notes: list[str] = []

    if baffle_loops_interior:
        # Case A — multi-region STL: each baffle is its own closed loop.
        for loop in baffle_loops_interior:
            polyline_xy = vertices_xy[np.asarray(loop)]
            cx = float(polyline_xy[:, 0].mean())
            cy = float(polyline_xy[:, 1].mean())
            extremum = _inner_edge_extremum(
                polyline_xy,
                channel_midline_y=channel_midline_y,
            )
            baffle = {
                "polyline_xy": polyline_xy,
                "centroid_x": cx,
                "centroid_y": cy,
                "extremum_xy": extremum["xy"],
                "is_pier": extremum["is_pier"],
                "pier_reason": extremum["pier_reason"],
            }
            if cy >= channel_midline_y:
                top_baffles.append(baffle)
            else:
                bottom_baffles.append(baffle)
            if extremum["is_pier"]:
                notes.append(
                    f"baffle near (x={cx:.3f}, y={cy:.3f}) has no detected "
                    f"inner-edge protrusion ({extremum['pier_reason']}); "
                    "treating as a non-slot pier"
                )
    else:
        # Case B — single concave outer loop with re-entrant baffles
        # (the BYOM CAD-export topology). Walk the loop, segment by
        # which chamber wall each vertex sits on, treat each gap-between-
        # walls run as a baffle protrusion.
        outer_loop_pts = vertices_xy[np.asarray(loops[outer_idx])]
        segments = _segment_concave_boundary(
            outer_loop_pts,
            chamber_bbox=chamber_bbox,
            channel_midline_y=channel_midline_y,
        )
        for seg in segments:
            wall = seg["wall"]
            if wall in ("inlet", "outlet"):
                # End walls don't form slots; ignore their protrusions.
                continue
            polyline_xy = seg["polyline_xy"]
            cx = float(polyline_xy[:, 0].mean())
            cy = float(polyline_xy[:, 1].mean())
            if wall == "top":
                idx = int(np.argmin(polyline_xy[:, 1]))
                extremum_xy = (
                    float(polyline_xy[idx, 0]),
                    float(polyline_xy[idx, 1]),
                )
                top_baffles.append({
                    "polyline_xy": polyline_xy,
                    "centroid_x": cx,
                    "centroid_y": cy,
                    "extremum_xy": extremum_xy,
                    "is_pier": False,
                    "pier_reason": "",
                })
            else:  # bottom
                idx = int(np.argmax(polyline_xy[:, 1]))
                extremum_xy = (
                    float(polyline_xy[idx, 0]),
                    float(polyline_xy[idx, 1]),
                )
                bottom_baffles.append({
                    "polyline_xy": polyline_xy,
                    "centroid_x": cx,
                    "centroid_y": cy,
                    "extremum_xy": extremum_xy,
                    "is_pier": False,
                    "pier_reason": "",
                })

    if not (top_baffles or bottom_baffles):
        return GeometricDescriptors(
            slots=(),
            chamber_bbox=chamber_bbox,
            chamber_length_m=x_max - x_min,
            chamber_width_m=y_max - y_min,
            channel_midline_y=channel_midline_y,
            measurement_confidence="high",
            confidence_notes=(
                "no baffle protrusions detected — chamber has no "
                "slot geometry",
            ),
        )

    # Pair top + bottom baffles by streamwise x-proximity.
    top_baffles_real = [b for b in top_baffles if not b["is_pier"]]
    bottom_baffles_real = [b for b in bottom_baffles if not b["is_pier"]]
    top_baffles_real.sort(key=lambda b: b["centroid_x"])
    bottom_baffles_real.sort(key=lambda b: b["centroid_x"])

    if len(top_baffles_real) != len(bottom_baffles_real):
        notes.append(
            f"unbalanced top/bottom baffle count: "
            f"{len(top_baffles_real)} top vs {len(bottom_baffles_real)} bottom"
        )

    n_pairs = min(len(top_baffles_real), len(bottom_baffles_real))
    slots: list[SlotMeasurement] = []
    for i in range(n_pairs):
        top = top_baffles_real[i]
        bot = bottom_baffles_real[i]
        ux, uy = top["extremum_xy"]
        lx, ly = bot["extremum_xy"]
        # Slot width = cross-channel y-distance between the two inner-edge
        # extrema. Biology: flow contracts through the slot in the
        # cross-channel direction; fish navigate the y-gap. For diagonal
        # slots (top + bottom extrema at different x), the streamwise
        # offset is captured by `slope`; the biologically-meaningful
        # narrowest dimension is still the y-distance.
        width_m = float(abs(uy - ly))
        midline_y = 0.5 * (uy + ly)
        if abs(ux - lx) < 1e-9:
            slope = 0.0
        else:
            slope = float((uy - ly) / (ux - lx))
        slots.append(SlotMeasurement(
            x=0.5 * (ux + lx),
            width_m=width_m,
            midline_y=midline_y,
            upper_edge_xy=(ux, uy),
            lower_edge_xy=(lx, ly),
            slope=slope,
        ))
    slots.sort(key=lambda s: s.x)

    confidence = "low" if notes else "high"
    return GeometricDescriptors(
        slots=tuple(slots),
        chamber_bbox=chamber_bbox,
        chamber_length_m=x_max - x_min,
        chamber_width_m=y_max - y_min,
        channel_midline_y=channel_midline_y,
        measurement_confidence=confidence,
        confidence_notes=tuple(notes),
    )


# ── JSON serialization ───────────────────────────────────────────────────────


def to_json_dict(d: GeometricDescriptors) -> dict[str, Any]:
    """Serialize a :class:`GeometricDescriptors` to a JSON-friendly dict.

    Schema mirrors the dataclass interface: ``slots`` is a list of dicts
    with ``x``, ``width_m``, ``midline_y``, ``upper_edge_xy``,
    ``lower_edge_xy``, ``slope``. Tuples are converted to lists for
    JSON compatibility.
    """
    return {
        "slots": [
            {
                "x": s.x,
                "width_m": s.width_m,
                "midline_y": s.midline_y,
                "upper_edge_xy": list(s.upper_edge_xy),
                "lower_edge_xy": list(s.lower_edge_xy),
                "slope": s.slope,
            }
            for s in d.slots
        ],
        "chamber_bbox": list(d.chamber_bbox),
        "chamber_length_m": d.chamber_length_m,
        "chamber_width_m": d.chamber_width_m,
        "channel_midline_y": d.channel_midline_y,
        "measurement_confidence": d.measurement_confidence,
        "confidence_notes": list(d.confidence_notes),
    }


def from_json_dict(d: dict[str, Any]) -> GeometricDescriptors:
    """Inverse of :func:`to_json_dict`. Validates required keys + types
    minimally; raises ``KeyError`` / ``TypeError`` on malformed input
    so callers fail loudly rather than silently producing default-filled
    descriptors.
    """
    slots = tuple(
        SlotMeasurement(
            x=float(s["x"]),
            width_m=float(s["width_m"]),
            midline_y=float(s["midline_y"]),
            upper_edge_xy=(
                float(s["upper_edge_xy"][0]),
                float(s["upper_edge_xy"][1]),
            ),
            lower_edge_xy=(
                float(s["lower_edge_xy"][0]),
                float(s["lower_edge_xy"][1]),
            ),
            slope=float(s["slope"]),
        )
        for s in d["slots"]
    )
    bbox = d["chamber_bbox"]
    return GeometricDescriptors(
        slots=slots,
        chamber_bbox=(
            float(bbox[0]), float(bbox[1]),
            float(bbox[2]), float(bbox[3]),
        ),
        chamber_length_m=float(d["chamber_length_m"]),
        chamber_width_m=float(d["chamber_width_m"]),
        channel_midline_y=float(d["channel_midline_y"]),
        measurement_confidence=str(d["measurement_confidence"]),
        confidence_notes=tuple(d.get("confidence_notes", [])),
    )


def load_geometric_descriptors(
    case_dir: Path | str,
) -> GeometricDescriptors | None:
    """Read ``<case_dir>/geometric_descriptors.json`` and parse it.

    Returns ``None`` when the file is absent — caller decides whether
    that's an error (modern BYOM cases should always have one) or a
    pre-subtask-47 legacy state (which the wider migration removes).
    """
    p = Path(case_dir) / "geometric_descriptors.json"
    if not p.is_file():
        return None
    return from_json_dict(json.loads(p.read_text(encoding="utf-8")))


# ── Internal helpers ─────────────────────────────────────────────────────────


def _parse_stl_xy_triangles(stl_bytes: bytes) -> np.ndarray:
    """Parse STL bytes; return CAP triangles' xy vertices as shape
    (N, 3, 2).

    BYOM STLs are 2D-extruded closed surfaces: the chamber footprint is
    duplicated on a front cap (z=z_lo) and back cap (z=z_hi), connected
    by vertical side-wall triangles. The xy chamber outline lives in
    the cap triangulation, not in the full 3D surface (whose
    boundary-edges-of-the-2-manifold set is empty).

    Filter: keep triangles whose vertices all share the same z value
    (z-range across triangle < 1e-6 m). When two distinct cap planes
    exist (front + back), pick the smaller-z cap to avoid double-
    counting the same xy chamber footprint. Resulting triangulation
    tessellates the chamber's xy footprint; its boundary edges form
    the chamber outline + baffle outlines.

    For an already-2D STL (all triangles flat at one z), this collapses
    to "keep everything" — no filtering needed.
    """
    from stl import mesh as _stl_mesh
    m = _stl_mesh.Mesh.from_file(
        "<bytes>", fh=io.BytesIO(stl_bytes), calculate_normals=False,
    )
    vectors = np.asarray(m.vectors, dtype=np.float64)
    if vectors.size == 0:
        return np.empty((0, 3, 2), dtype=np.float64)
    # Per-triangle z range. Cap triangles have zero z-range.
    z_ranges = vectors[:, :, 2].max(axis=1) - vectors[:, :, 2].min(axis=1)
    cap_mask = z_ranges < 1e-6
    if cap_mask.sum() == 0:
        # No flat-z triangles — the STL is genuinely 2.5D or pathological.
        # Fall back to using all triangles (the original behavior).
        return vectors[:, :, :2]
    cap_tris = vectors[cap_mask]
    # If both front + back caps are present, keep only the smaller-z cap
    # to avoid duplicating the chamber footprint in the boundary graph.
    z_means = cap_tris[:, :, 2].mean(axis=1)
    z_min_cap = float(np.min(z_means))
    pick_mask = np.abs(z_means - z_min_cap) < 1e-6
    return cap_tris[pick_mask][:, :, :2]


def _dedupe_vertices(
    triangles: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Snap xy vertices to a 1e-6 grid; return (vertex_id_per_tri,
    unique_xy)."""
    flat = triangles.reshape(-1, 2)
    snapped = np.round(flat / _VERTEX_SNAP_TOLERANCE_M).astype(np.int64)
    unique, inverse = np.unique(snapped, axis=0, return_inverse=True)
    unique_xy = unique.astype(np.float64) * _VERTEX_SNAP_TOLERANCE_M
    vertex_id = inverse.reshape(triangles.shape[0], 3)
    return vertex_id, unique_xy


def _chain_boundary_loops(
    boundary_edges: set[tuple[int, int]],
) -> list[list[int]]:
    """Walk boundary edges into closed loops (lists of vertex IDs in
    order). Each loop's first and last IDs are the same vertex,
    represented implicitly by closure (the returned list does NOT
    duplicate the start vertex)."""
    adj: dict[int, set[int]] = defaultdict(set)
    for a, b in boundary_edges:
        adj[a].add(b)
        adj[b].add(a)
    unvisited = set(boundary_edges)
    loops: list[list[int]] = []
    while unvisited:
        # Start at any vertex still on an unvisited edge.
        start_edge = next(iter(unvisited))
        unvisited.discard(start_edge)
        start, nxt = start_edge
        loop = [start, nxt]
        # Walk forward.
        while True:
            neighbours = adj[nxt] - {loop[-2]}
            if not neighbours:
                break
            # Pick any neighbour (most boundary loops are simple, so
            # the choice is forced; for non-simple loops we just pick
            # one and trust the geometry).
            next_v = next(iter(neighbours))
            edge = (nxt, next_v) if nxt < next_v else (next_v, nxt)
            if edge not in unvisited:
                # Closed the loop.
                break
            unvisited.discard(edge)
            loop.append(next_v)
            nxt = next_v
            if next_v == start:
                break
        if len(loop) >= 3:
            # Drop the trailing duplicate-of-start if the walk closed.
            if loop[0] == loop[-1]:
                loop = loop[:-1]
            loops.append(loop)
    return loops


def _signed_area(
    vertices_xy: np.ndarray,
    loop: list[int],
) -> float:
    """Shoelace formula on the given vertex sequence (loop closes
    implicitly between loop[-1] and loop[0])."""
    pts = vertices_xy[np.asarray(loop)]
    x = pts[:, 0]
    y = pts[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _segment_concave_boundary(
    outer_loop_pts: np.ndarray,
    *,
    chamber_bbox: tuple[float, float, float, float],
    channel_midline_y: float,
    wall_tolerance_m: float = 0.005,
) -> list[dict[str, Any]]:
    """Walk a concave outer-boundary loop; segment into wall vs baffle
    runs. Returns a list of baffle segments with the originating wall.

    Each chamber-bbox edge defines a "wall." A vertex is "on a wall" if
    it sits within ``wall_tolerance_m`` of that wall's coordinate:
      - top wall: y ≈ y_max
      - bottom wall: y ≈ y_min
      - inlet wall: x ≈ x_min
      - outlet wall: x ≈ x_max

    Wall runs are contiguous vertices on the same wall. A baffle segment
    is the run between two wall-run boundaries; it inherits the wall
    that BOTH endpoints sit on (typical BYOM topology: baffles protrude
    from one wall and return to the same wall). When endpoints sit on
    DIFFERENT walls (e.g., a corner traversal), the segment is labeled
    by the wall its midpoint is closest to, but is most likely a corner
    artifact and gets dropped from slot detection downstream.

    Returns ``[{"wall": "top|bottom|inlet|outlet", "polyline_xy":
    np.ndarray}, ...]``. Endpoint vertices (the wall-run boundaries
    themselves) are INCLUDED in the segment's polyline so the inner-edge
    extremum search has the full protrusion shape.
    """
    x_min, x_max, y_min, y_max = chamber_bbox
    n = outer_loop_pts.shape[0]

    def _wall_for(p):
        x, y = p
        on_top = abs(y - y_max) < wall_tolerance_m
        on_bottom = abs(y - y_min) < wall_tolerance_m
        on_inlet = abs(x - x_min) < wall_tolerance_m
        on_outlet = abs(x - x_max) < wall_tolerance_m
        # If a vertex sits on multiple walls (corner), pick the wall
        # whose direction it's most "on" the long axis of.
        if on_top:
            return "top"
        if on_bottom:
            return "bottom"
        if on_inlet:
            return "inlet"
        if on_outlet:
            return "outlet"
        return None

    walls = [_wall_for(outer_loop_pts[i]) for i in range(n)]
    on_wall = [w is not None for w in walls]
    if not any(on_wall):
        return []
    if all(on_wall):
        # Rectangular chamber: every vertex on a wall, no baffles.
        return []

    # Find transitions from on-wall to off-wall (segment starts) and
    # from off-wall to on-wall (segment ends). Process each transition
    # pair once. Closed-loop semantics: a baffle may straddle index
    # n-1 → 0, but we still process each off-wall run exactly once.
    transitions_start: list[int] = []   # indices i where on_wall[i]=T and on_wall[(i+1)%n]=F
    transitions_end: list[int] = []     # indices j where on_wall[j]=F and on_wall[(j+1)%n]=T (j is last off-wall)
    for i in range(n):
        j = (i + 1) % n
        if on_wall[i] and not on_wall[j]:
            transitions_start.append(i)
        if not on_wall[i] and on_wall[j]:
            transitions_end.append(i)
    # transitions_start[k] and transitions_end[k] should be paired — but
    # if the loop starts/ends in the middle of an off-wall run, the
    # ordering may need to be rotated. Match each start to the NEXT end
    # in walk order.
    segments: list[dict[str, Any]] = []
    for start in transitions_start:
        # Find the next end >= start (modulo n).
        end_candidate = None
        for e in transitions_end:
            if e > start or (start == n - 1):
                end_candidate = e
                break
        if end_candidate is None:
            # Wrap-around case: the off-wall run straddles index 0.
            end_candidate = transitions_end[0]
        # Build the segment: include the wall-anchor on each side
        # (start is the last on-wall vertex; end+1 is the first on-wall
        # vertex after the run).
        if end_candidate >= start:
            seg_indices = list(range(start, end_candidate + 2))
        else:
            # Wrap-around: indices from start to n-1, then 0 to end+1.
            seg_indices = list(range(start, n)) + list(range(0, end_candidate + 2))
        # Wrap last index for the closing anchor.
        seg_indices = [k % n for k in seg_indices]
        entry_wall = walls[seg_indices[0]]
        exit_wall = walls[seg_indices[-1]]
        # Classify by entry wall when entry+exit agree; when they
        # differ (corner traversal), use the wall whose protrusion-into-
        # channel direction matches the segment's actual y-deflection.
        if entry_wall == exit_wall:
            wall = entry_wall
        else:
            # Corner-traversing segment (e.g., entering on top wall,
            # leaving via outlet wall). Skip these — they're not baffle
            # protrusions, they're corner geometry. Label with None so
            # the caller's wall filter drops them.
            wall = None
        if wall is None or wall not in ("top", "bottom", "inlet", "outlet"):
            continue
        polyline_xy = outer_loop_pts[np.asarray(seg_indices)]
        segments.append({"wall": wall, "polyline_xy": polyline_xy})
    return segments


def _inner_edge_extremum(
    polyline_xy: np.ndarray,
    *,
    channel_midline_y: float,
) -> dict[str, Any]:
    """Find the point on a baffle's xy polyline that protrudes furthest
    INTO the channel (the inner-edge extremum). For top baffles (centroid
    above midline), the extremum is the point with the smallest y; for
    bottom baffles, the largest y. Returns dict with ``xy`` and
    ``is_pier`` (True when the extremum coincides with the leftmost or
    rightmost vertex — indicating no inner-edge protrusion).
    """
    cy = float(polyline_xy[:, 1].mean())
    if cy >= channel_midline_y:
        # Top baffle — extremum = min y.
        idx_extremum = int(np.argmin(polyline_xy[:, 1]))
        pier_reason = "smallest-y vertex coincides with x-end of polyline"
    else:
        # Bottom baffle — extremum = max y.
        idx_extremum = int(np.argmax(polyline_xy[:, 1]))
        pier_reason = "largest-y vertex coincides with x-end of polyline"
    idx_xmin = int(np.argmin(polyline_xy[:, 0]))
    idx_xmax = int(np.argmax(polyline_xy[:, 0]))
    is_pier = idx_extremum in (idx_xmin, idx_xmax)
    return {
        "xy": (
            float(polyline_xy[idx_extremum, 0]),
            float(polyline_xy[idx_extremum, 1]),
        ),
        "is_pier": is_pier,
        "pier_reason": pier_reason if is_pier else "",
    }
