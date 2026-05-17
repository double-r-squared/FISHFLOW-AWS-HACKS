"""Parse OpenFOAM field files and compute summary statistics.

For MVP we extract just the metrics that drive the most-important Biology
verdicts: peak / mean velocity magnitude and turbulent kinetic energy. These
are enough to drive the velocity-based and turbulence-based threshold checks.

Phase A additions (2026-05-05): distribution percentiles (p50/p90/p95/p99) and
spatial summary statistics (centroid + largest connected cluster of cells whose
value exceeds the field's p95) for each scalar field. Percentiles come from
numpy.percentile over the parsed values; spatial stats are computed from the
foamToVTK output (load via PyVista). If the VTK directory isn't present at
extraction time (extractor called before the render step), spatial fields stay
None and a warning is printed — the rest of the metrics are still produced.

Field file format (ASCII, OpenFOAM 12):

    internalField   nonuniform List<vector>
    3600
    (
    (0.5 0 0)
    (0.499 0.001 0)
    ...
    )
    ;

Or for scalar fields:

    internalField   nonuniform List<scalar>
    3600
    (
    0.001
    0.0008
    ...
    )
    ;

Uniform fields (single value, not per-cell) appear as:

    internalField   uniform 0;          // scalar
    internalField   uniform (0 0 0);    // vector
"""

from __future__ import annotations

import dataclasses
import math
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np


@dataclass(frozen=True)
class FieldStats:
    """Summary statistics for one field across the internal mesh.

    The non-spatial fields (min/max/mean/percentiles) are computed directly
    from the parsed values. The spatial fields are populated only when a VTK
    file is available at extraction time — they require cell-center positions
    and a connectivity computation that text parsing alone can't provide.

    All Phase A fields default to None for backward compatibility with existing
    callers (synthetic FieldStats in tests, etc.).
    """
    name: str
    n_cells: int
    min: float
    max: float
    mean: float
    is_uniform: bool = False
    # Phase A — distribution percentiles, computed from parsed values
    p50: float | None = None
    p90: float | None = None
    p95: float | None = None
    p99: float | None = None
    # Phase A — spatial summary of cells whose value exceeds p95 (the "elevated zone").
    # Centroid is in mesh coords (XY); size is cell count of the largest connected cluster.
    centroid_xy_above_p95: tuple[float, float] | None = None
    largest_cluster_n_cells_above_p95: int | None = None
    # Raw cell values (excluded from JSON serialization — see _metrics_to_dict in biology.py).
    # Used by the verdict engine for "volume fraction above threshold" rules.
    values: tuple[float, ...] | None = field(default=None, repr=False, compare=False)


@dataclass(frozen=True)
class Zone:
    """A named subset of the mesh, defined by a bounding box.

    Per-zone metrics let the verdict engine evaluate whether an elevated region
    (e.g., high-vorticity zone) lies inside a passage path or in a recirculation
    corner the fish actively avoids. Currently zones are axis-aligned bounding
    boxes; future zone types (polygon, cell_set, field_threshold) can extend
    the schema without changing the extractor's interface.

    Loaded from `meshes/<name>/zones.json` (per-mesh, optional). When a mesh
    has no zones.json, per-zone metrics simply aren't produced; whole-domain
    stats still are.

    Canonical zone names recognized by the verdict engine:
      - ``slot``      — (reserved/optional) slot acceleration zones. Not yet
        consumed by any rule but reserved for future slot-velocity rules.
      - ``pool_1`` / ``pool_2`` / ... — (optional) per-pool zones for
        multi-pool meshes; useful for analysis but not currently required by
        any rule.

    ``pool_body`` was retired in subtask 28 (Z2 of converge-and-detect,
    2026-05-08). The legacy ``design_max_in_pool`` rule used it as a search
    bbox for the resting-velocity check; that rule is now ``pocket_count_minimum``
    which consumes ``metrics.pockets`` (the strong-resting lasso output)
    directly, with no zone scoping.

    ``entrance`` was retired in subtask 29 (Z3 of converge-and-detect,
    2026-05-09). The legacy ``attraction_flow_min`` rule used it as a search
    bbox for jet detection; that rule is now ``outlet_attraction`` which
    consumes ``metrics.patches.outlet`` (the physical OpenFOAM patch face)
    directly. Older ``zones.json`` files may still declare ``entrance`` or
    ``pool_body``; the engine ignores them.

    A mesh's ``zones.json`` may declare any subset of these. If a rule
    requires a zone the mesh hasn't declared, the verdict engine surfaces an
    ``unassessed_thresholds`` entry rather than scoring against whole-domain
    fallback (which would produce misleading verdicts — see subtask 08).
    """
    name: str
    x_range: tuple[float, float] | None = None    # None → unconstrained on this axis
    y_range: tuple[float, float] | None = None
    z_range: tuple[float, float] | None = None
    description: str = ""


@dataclass(frozen=True)
class Feature:
    """A spatially-coherent connected-components region in the mesh.

    Subtask 19b: feature detection underpins ``rule_kind: feature_predicate``
    rules in the species thresholds. Each feature is a 4-neighbor-connected
    component of cells passing a feature-type-specific seed comparison
    (e.g., ``V < seed`` for low_velocity_pocket, ``V > seed`` for
    high_velocity_jet). Features carry their own per-cell statistics, the
    physical extent (centroid, bbox, area, bounding-circle diameter), the
    list of declared zones whose bbox they overlap, and a validity flag
    indicating whether the feature passes a biology / engineering size
    criterion. Features that fail the size criterion are still returned —
    the verdict engine excludes them from aggregation but the audit trail
    keeps them visible.
    """
    feature_type: str   # "low_velocity_pocket" | "high_velocity_jet" | "problematic_eddy"
    n_cells: int
    cell_indices: tuple[int, ...]
    # Per-cell statistics over the feature's velocity values
    min: float
    max: float
    mean: float
    p50: float
    p90: float
    p95: float
    p99: float
    # Spatial extent (xy, ignoring z — Slate-A and the engine are 2D-depth-averaged)
    centroid_xy: tuple[float, float]
    bbox_xy: tuple[float, float, float, float]   # (xmin, xmax, ymin, ymax)
    area_m2: float
    bounding_circle_diameter_m: float
    # Zone overlap: declared zone names whose bbox contains at least one
    # feature cell's xy center
    overlapping_zones: tuple[str, ...]
    # Validity vs the rule's size criterion. Subtask 24 added "too_large"
    # for problematic_eddy detection — eddies above the upper-bound diameter
    # are slow background structures the fish swims through (not destabilizing).
    validity: str   # "valid" | "too_small" | "too_large"
    invalidity_reason: str = ""
    # Raw per-cell velocity values — needed by the engine for union_mean
    # aggregation. Excluded from JSON serialization (see biology._field_to_dict
    # equivalent for features).
    values: tuple[float, ...] = field(default=(), repr=False, compare=False)


@dataclass(frozen=True)
class PocketSummary:
    """Subtask 27 (Z1) — a resting pocket detected by the lasso.

    Spatial summary of one connected lassoed region of cells where the fish
    can plausibly hold position with minimal effort:
      - V ≤ tier_multiplier × design_max_in_pool (strong: 0.5×, broader: 1.0×)
      - distance to nearest wall ≥ 0.2 × fork_length (clearance)
      - bbox short-axis ≥ 0.5 × fork_length (the species fits)

    Detection is done on a regular sampling grid (matches the source-of-truth
    render lasso); ``cell_indices`` are the mesh cell IDs that the grid points
    inside the lasso resolved to via cell-center nearest-neighbor. ``area_m2``
    is the *grid-area* of the lassoed region (regular dx·dy summed); a
    mesh-cell-derived area would differ slightly due to grid-resolution
    aliasing but is not load-bearing for Z1.

    Subtask 51 (2026-05-14): added ``tier`` (strong | broader), ``validity``
    (valid | too_small | too_uniform), ``area_ratio_strong_to_broader`` (the
    strong-tier sub-area divided by this broader-tier pocket's area; None
    for strong-tier entries — they carry the ratio of their enclosing
    broader pocket via the matched-pair semantics in the detector). The
    biology audit (1a) made broader the verdict-scored tier; strong is
    diagnostic-only and surfaces in the report table alongside.
    """
    centroid_xy: tuple[float, float]
    bbox_xy: tuple[float, float, float, float]   # (xmin, xmax, ymin, ymax)
    area_m2: float
    n_cells: int
    mean_velocity_mps: float
    min_bbox_dim_m: float            # the value the width filter checked
    cell_indices: tuple[int, ...]    # mesh cell IDs composing this pocket
    # Subtask 51 fields
    tier: str = "strong"             # "strong" (V ≤ 0.5×) | "broader" (V ≤ 1.0×)
    validity: str = "valid"          # "valid" | "too_small" | "too_uniform"
    invalidity_reason: str = ""
    # area_ratio_strong_to_broader — populated on broader-tier pockets that
    # have a paired strong-tier subset; None when no matching strong subset
    # exists (broader-only pocket: V ≤ 1.0× pocket_max but no cells below
    # 0.5×). On strong-tier entries this is the ratio of the strong pocket's
    # area to its ENCLOSING broader pocket's area (so paired strong/broader
    # rows carry the same ratio value).
    area_ratio_strong_to_broader: float | None = None


@dataclass(frozen=True)
class PatchStats:
    """Subtask 29 (Z3) — per-field stats over a single OpenFOAM patch.

    Patches are physical mesh surfaces (inlet / outlet / walls / baffles)
    written by ``foamToVTK`` into ``VTK/<patch_name>/<patch_name>_<time>.vtk``.
    For 2D depth-averaged vertical-slot meshes the outlet patch is a
    single-cell-thick strip across the cross-channel ``y`` axis at a
    constant streamwise ``x``. For 3D / free-surface meshes the same
    structure applies.

    The patch_attraction rule (subtask 41 + 43 reshapes) reads
    ``attraction_velocity_mps`` (the strongest stream component's p95
    |U| on the outlet) and ``attraction_width_m`` (the total y-extent
    the stream occupies on the outlet face). Other fields surface for
    diagnostic / future rules but aren't load-bearing today.
    """
    name: str
    n_cells: int
    fields: dict[str, FieldStats] = field(default_factory=dict)
    # Subtask 43 (2026-05-13): cross-section attraction metrics —
    # populated when ``extract_patch_metrics`` receives a non-None
    # ``velocity_min_mps`` (the caller's way of signalling "give me the
    # attraction-band fields"). The detection itself uses the SHARED
    # volumetric stream mask via
    # :func:`fishflow.metrics.geometry.identify_stream_mask` rather than
    # a per-cell threshold against ``velocity_min_mps`` — that mask is
    # the SAME one the render plates draw, so the verdict and the
    # rendered jet_compatibility plate can never disagree about what
    # counts as the jet.
    #
    # ``None`` means "the caller didn't ask for these fields" (no
    # velocity_min_mps supplied). ``0.0`` means "detector ran but found
    # nothing" — meaningful "no findable jet at the outlet" signal,
    # caught downstream by ``compute_parameter_change``'s "metric is
    # exactly 0" wording (subtask 42).
    #
    # ``attraction_width_m`` — sum of per-component widths over outlet
    # patch cells whose y falls within the stream's y-extent at the
    # outlet's x-location. For single-component streams this collapses
    # to ``max(y_matched) - min(y_matched)``. Multi-component (e.g.
    # asymmetric twin-jet entrances) sums the per-component
    # ``max-min`` widths, excluding inter-component gaps.
    attraction_width_m: float | None = None
    n_attraction_bands: int | None = None
    band_widths_m: tuple[float, ...] = ()
    # ``attraction_velocity_mps`` — p95 |U| of the strongest detected
    # stream component intersecting the outlet patch (equivalent to
    # ``max(band_p95_velocities_mps)``). Biological framing: salmon
    # orient to the dominant attraction signal (a jet), not to the
    # face-wide average that gets diluted by dead water flanking the
    # jet. Subtask 41 introduced the scalar; subtask 43 reshaped the
    # detector to read the shared volumetric stream mask instead of a
    # per-cell biology-floor threshold (the v4 paid run had a real
    # 1.4 m/s jet that the old detector missed because no cell cleared
    # the 2.0 floor).
    #
    # ``band_p95_velocities_mps`` / ``band_widths_m`` — per-component
    # diagnostic when the stream's outlet-slice yields multiple
    # disconnected runs. Sorted strongest-first by p95 so the LLM
    # prose can narrate asymmetric configs ("two jets, p95s [1.5, 2.8]
    # m/s; strongest 2.8 passes threshold but the weak jet flanks
    # dead water").
    band_p95_velocities_mps: tuple[float, ...] = ()
    attraction_velocity_mps: float | None = None


@dataclass(frozen=True)
class CaseMetrics:
    """Comprehensive case metrics for Biology agent input."""
    case_dir: str
    time_step: float           # which time directory was read
    velocity_magnitude: FieldStats   # |U| derived from U vector field
    turbulent_kinetic_energy: FieldStats   # k field
    # Optional fields — None if not present in the case
    omega: FieldStats | None = None
    nut: FieldStats | None = None
    pressure: FieldStats | None = None
    # Post-processed derived fields (computed by foamPostProcess after solve)
    vorticity_magnitude: FieldStats | None = None   # |ω| scalar
    q_criterion: FieldStats | None = None           # Q = 0.5(|Ω|² - |S|²)
    # Per-zone metrics (Phase A2). Populated only when a zones.json was found
    # alongside the mesh. Maps zone_name → field_name → FieldStats. Each
    # FieldStats is computed on the zone's clipped subset of cells.
    zones: dict[str, dict[str, FieldStats]] = field(default_factory=dict, compare=False)
    # Subtask 19b — connected-components features detected for each
    # rule_kind=feature_predicate threshold present in the supplied
    # thresholds.json. Empty when thresholds/user_parameters aren't passed
    # to extract_metrics (backwards-compatible).
    features: tuple[Feature, ...] = field(default=(), compare=False)
    # Subtask 27 (Z1) — strong-resting pockets detected by the unified
    # render-side lasso (V ≤ 0.5 × design_max_in_pool ∧ wall-clearance
    # ≥ 0.2 × FL ∧ bbox short axis ≥ 0.5 × FL). Ordered by centroid_xy[0]
    # ascending. Empty tuple when thresholds/user_parameters aren't supplied
    # OR the species lacks a `design_max_in_pool` rule (juveniles today).
    # No verdict consumes this yet — Z2 will switch `design_max_in_pool` to
    # score against this structure and remove `pool_body`.
    pockets: tuple[PocketSummary, ...] = field(default=(), compare=False)
    # Subtask 29 (Z3) — per-patch stats. Populated when a `patch_attraction`
    # rule is present in thresholds (today: adult `outlet_attraction` reads
    # ``patches["outlet"]``). Other patches deferred until a rule needs them.
    patches: dict[str, PatchStats] = field(default_factory=dict, compare=False)
    # Subtask 44 (2026-05-14) — chamber-level descriptors aggregated over
    # per-pool slices. Locked dataclass interface (see
    # ``fishflow.metrics.chamber_descriptors``); subtask 45's
    # chamber-type categorizer reads these fields by name. None on the
    # legacy / no-thresholds path (same trigger that gates ``features``,
    # ``pockets``, ``patches`` today).
    chamber_descriptors: "ChamberDescriptors | None" = field(  # noqa: F821
        default=None, compare=False,
    )
    # Subtask 45 (2026-05-14) — chamber-type categorical label produced
    # by the deterministic literature-anchored categorizer (Hameed-2021
    # taxonomy, vertical_slot_fishway × {centerline_jet, offset_jet} ×
    # {symmetric, asymmetric} = 4 leaves + custom_chamber catch-all).
    # None on the legacy / no-thresholds path (same gate as
    # chamber_descriptors).
    chamber_category: "ChamberCategory | None" = field(  # noqa: F821
        default=None, compare=False,
    )


def volume_fraction_above(field_values, threshold: float) -> float:
    """Fraction of cells whose value strictly exceeds `threshold`.

    Returns a float in [0.0, 1.0]. Empty input returns 0.0. Pure function —
    no I/O — so the verdict engine can use it deterministically.
    """
    if field_values is None:
        return 0.0
    arr = np.asarray(field_values, dtype=float)
    if arr.size == 0:
        return 0.0
    return float(np.count_nonzero(arr > threshold) / arr.size)


def find_latest_time(case_dir: Path) -> float | None:
    """Find the largest numeric-named directory in case_dir (the converged time)."""
    times = []
    for p in case_dir.iterdir():
        if not p.is_dir():
            continue
        try:
            times.append(float(p.name))
        except ValueError:
            continue
    if not times:
        return None
    return max(times)


def extract_metrics(
    case_dir: Path | str,
    time: float | None = None,
    zones: list[Zone] | None = None,
    thresholds: dict | None = None,
    user_parameters: dict | None = None,
    geometric_descriptors: dict | None = None,
) -> CaseMetrics:
    """Extract summary stats from the converged time directory of an OpenFOAM case.

    Args:
        case_dir: Path to the case directory (parent of `0/`, `system/`, `constant/`).
        time: Specific time to read. If None, uses the latest time directory.
        zones: Optional zone list. When provided, per-zone FieldStats are also
               computed and surfaced via CaseMetrics.zones. When None, the
               extractor auto-loads `<case_dir>/zones.json` if it exists; if
               the file is absent, only whole-domain metrics are produced.
        thresholds: Optional species thresholds dict. When supplied along
               with `user_parameters` AND any threshold has
               ``rule_kind: feature_predicate``, the extractor runs feature
               detection (subtask 19b) and surfaces results via
               ``CaseMetrics.features``. When omitted, ``features`` stays
               empty and the verdict engine routes feature_predicate rules to
               unassessed.
        user_parameters: Optional user-form input dict. Required for jet
               feature detection (the area filter is derived from
               slot_width × water_depth). Passed through unchanged.
    """
    case_dir = Path(case_dir)
    if zones is None:
        zones = load_zones_from_json(case_dir / "zones.json")
    if time is None:
        time = find_latest_time(case_dir)
        if time is None:
            raise FileNotFoundError(f"No time directory found in {case_dir}")
    time_dir = case_dir / _format_time(time)
    if not time_dir.is_dir():
        raise FileNotFoundError(f"Time directory not found: {time_dir}")

    u_stats = _read_velocity_magnitude(time_dir / "U")
    k_stats = _read_scalar_field(time_dir / "k")

    # Optional fields — present only if simulation included them
    omega_stats = _read_scalar_field(time_dir / "omega") if (time_dir / "omega").is_file() else None
    nut_stats = _read_scalar_field(time_dir / "nut") if (time_dir / "nut").is_file() else None
    p_stats = _read_scalar_field(time_dir / "p") if (time_dir / "p").is_file() else None

    # Post-processed derived fields (foamPostProcess output, optional)
    # File name `mag(vorticity)` includes parens — that's the literal OpenFOAM output name.
    vort_path = time_dir / "mag(vorticity)"
    q_path = time_dir / "Q"
    vort_stats = _read_scalar_field(vort_path) if vort_path.is_file() else None
    q_stats = _read_scalar_field(q_path) if q_path.is_file() else None

    field_map: dict[str, FieldStats] = {
        "velocity_magnitude": u_stats,
        "turbulent_kinetic_energy": k_stats,
    }
    if omega_stats is not None:
        field_map["omega"] = omega_stats
    if nut_stats is not None:
        field_map["nut"] = nut_stats
    if p_stats is not None:
        field_map["pressure"] = p_stats
    if vort_stats is not None:
        field_map["vorticity_magnitude"] = vort_stats
    if q_stats is not None:
        field_map["q_criterion"] = q_stats

    field_map = _enrich_with_spatial_stats(case_dir, field_map)
    zone_metrics = _build_zone_metrics(case_dir, zones, field_map)
    features = _detect_features(
        case_dir, zones, thresholds, user_parameters,
        geometric_descriptors=geometric_descriptors,
    )
    pockets = _detect_pockets(case_dir, thresholds, user_parameters)
    patches = _build_patch_metrics(case_dir, time, thresholds)

    # Subtask 44 (2026-05-14): chamber-level descriptors. Computed when
    # thresholds are supplied (same gate as features/pockets/patches —
    # backwards-compatible with the no-thresholds extractor path).
    chamber_descriptors = None
    if thresholds is not None:
        from fishflow.metrics.chamber_descriptors import (
            build_chamber_descriptors,
        )
        chamber_descriptors = build_chamber_descriptors(
            case_dir,
            zones=zones,
            features=features,
            pockets=pockets,
            user_parameters=user_parameters,
            geometric_descriptors=geometric_descriptors,
        )

    # Subtask 45 (2026-05-14): chamber-type categorical label. Runs only
    # when descriptors are populated AND user_parameters is supplied
    # (the categorizer's offset-ratio + heterogeneity-ratio criteria read
    # PoolDescriptor fields populated by build_chamber_descriptors).
    chamber_category = None
    if chamber_descriptors is not None and thresholds and user_parameters:
        from fishflow.metrics.categorizer import categorize_chamber
        chamber_category = categorize_chamber(
            chamber_descriptors, user_parameters, thresholds,
        )

    return CaseMetrics(
        case_dir=str(case_dir),
        time_step=time,
        velocity_magnitude=field_map["velocity_magnitude"],
        turbulent_kinetic_energy=field_map["turbulent_kinetic_energy"],
        omega=field_map.get("omega"),
        nut=field_map.get("nut"),
        pressure=field_map.get("pressure"),
        vorticity_magnitude=field_map.get("vorticity_magnitude"),
        q_criterion=field_map.get("q_criterion"),
        zones=zone_metrics,
        features=tuple(features),
        pockets=tuple(pockets),
        patches=patches,
        chamber_descriptors=chamber_descriptors,
        chamber_category=chamber_category,
    )


def _build_patch_metrics(
    case_dir: Path, time: float, thresholds: dict | None,
) -> dict[str, PatchStats]:
    """Subtask 29 (Z3): populate ``CaseMetrics.patches`` for each patch
    referenced by a ``rule_kind: patch_attraction`` rule in the supplied
    thresholds. The width-detection threshold (``velocity_min_mps``) is
    read from the rule so the extractor produces the same width number the
    verdict engine scores against.

    Returns an empty dict when no patch-aware rule is present, no thresholds
    were supplied (legacy callers), or the patch VTK directory is missing.
    """
    if not thresholds:
        return {}
    out: dict[str, PatchStats] = {}
    for group in thresholds.values():
        if not isinstance(group, dict):
            continue
        for rule_block in group.values():
            if not isinstance(rule_block, dict):
                continue
            if rule_block.get("rule_kind") != "patch_attraction":
                continue
            patch_name = rule_block.get("patch_name")
            if not isinstance(patch_name, str) or not patch_name:
                continue
            v_min = rule_block.get("velocity_min_mps")
            try:
                v_min_f = float(v_min) if v_min is not None else None
            except (TypeError, ValueError):
                v_min_f = None
            ps = extract_patch_metrics(
                case_dir, patch_name, time_step=time,
                velocity_min_mps=v_min_f,
            )
            if ps is not None:
                out[patch_name] = ps
    return out


def _format_time(t: float) -> str:
    """Match OpenFOAM's time-directory naming."""
    if t == int(t):
        return str(int(t))
    return str(t)


def _read_internal_field(path: Path) -> tuple[str, list]:
    """Parse the `internalField` block. Returns (kind, values).

    kind is "uniform" or "nonuniform"; values is the parsed list (scalars
    as floats, vectors as 3-tuples) or a single value for uniform fields.
    """
    text = path.read_text(encoding="utf-8", errors="replace")

    # Try uniform first (single value)
    uniform_scalar = re.search(r"internalField\s+uniform\s+([-\d.eE+]+)\s*;", text)
    if uniform_scalar:
        return ("uniform", [float(uniform_scalar.group(1))])

    uniform_vector = re.search(
        r"internalField\s+uniform\s+\(\s*([-\d.eE+]+)\s+([-\d.eE+]+)\s+([-\d.eE+]+)\s*\)\s*;",
        text,
    )
    if uniform_vector:
        return ("uniform", [tuple(float(uniform_vector.group(i)) for i in (1, 2, 3))])

    # Nonuniform: List<scalar> or List<vector>
    nonuniform_match = re.search(
        r"internalField\s+nonuniform\s+List<(\w+)>\s*\n\s*(\d+)\s*\n\s*\(",
        text,
    )
    if not nonuniform_match:
        raise ValueError(f"Could not parse internalField in {path}")

    list_kind = nonuniform_match.group(1)
    n_expected = int(nonuniform_match.group(2))
    body_start = nonuniform_match.end()

    # Find the matching closing paren of the list
    depth = 1
    pos = body_start
    while depth > 0 and pos < len(text):
        c = text[pos]
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        pos += 1
    body = text[body_start:pos - 1]

    if list_kind == "scalar":
        values = [float(x) for x in re.findall(r"[-\d.eE+]+", body)]
    elif list_kind == "vector":
        # Each entry is `(x y z)`
        values = [
            tuple(float(g) for g in m.groups())
            for m in re.finditer(r"\(\s*([-\d.eE+]+)\s+([-\d.eE+]+)\s+([-\d.eE+]+)\s*\)", body)
        ]
    else:
        raise ValueError(f"Unsupported list kind {list_kind!r} in {path}")

    if len(values) != n_expected:
        raise ValueError(
            f"Field {path.name}: header says {n_expected} entries, parsed {len(values)}"
        )
    return ("nonuniform", values)


def _percentiles(values) -> dict[str, float]:
    arr = np.asarray(values, dtype=float)
    p = np.percentile(arr, [50, 90, 95, 99])
    return {"p50": float(p[0]), "p90": float(p[1]), "p95": float(p[2]), "p99": float(p[3])}


def _read_scalar_field(path: Path) -> FieldStats:
    kind, values = _read_internal_field(path)
    if kind == "uniform":
        v = float(values[0])
        return FieldStats(
            name=path.name, n_cells=1,
            min=v, max=v, mean=v, is_uniform=True,
            p50=v, p90=v, p95=v, p99=v,
            values=(v,),
        )
    n = len(values)
    pcts = _percentiles(values)
    return FieldStats(
        name=path.name,
        n_cells=n,
        min=min(values),
        max=max(values),
        mean=sum(values) / n,
        is_uniform=False,
        values=tuple(float(v) for v in values),
        **pcts,
    )


def _read_velocity_magnitude(path: Path) -> FieldStats:
    """Compute |U| stats from the U vector field."""
    kind, values = _read_internal_field(path)
    if kind == "uniform":
        u = values[0]
        mag = math.sqrt(u[0] ** 2 + u[1] ** 2 + u[2] ** 2)
        return FieldStats(
            name="|U|", n_cells=1,
            min=mag, max=mag, mean=mag, is_uniform=True,
            p50=mag, p90=mag, p95=mag, p99=mag,
            values=(mag,),
        )
    mags = [math.sqrt(u[0] ** 2 + u[1] ** 2 + u[2] ** 2) for u in values]
    n = len(mags)
    pcts = _percentiles(mags)
    return FieldStats(
        name="|U|",
        n_cells=n,
        min=min(mags),
        max=max(mags),
        mean=sum(mags) / n,
        is_uniform=False,
        values=tuple(mags),
        **pcts,
    )


# ── Spatial stats from VTK ────────────────────────────────────────────────────

# Maps our logical FieldStats key → the array name produced by foamToVTK.
_VTK_ARRAY_NAMES: dict[str, str] = {
    "velocity_magnitude": "U",          # vector — magnitude derived
    "turbulent_kinetic_energy": "k",
    "omega": "omega",
    "nut": "nut",
    "pressure": "p",
    "vorticity_magnitude": "mag(vorticity)",
    "q_criterion": "Q",
}


def _find_vtk_path(case_dir: Path) -> Path | None:
    vtk_dir = case_dir / "VTK"
    if not vtk_dir.is_dir():
        return None
    candidates = sorted(vtk_dir.glob(f"{case_dir.name}_*.vtk"))
    if not candidates:
        return None
    return candidates[-1]


def _enrich_with_spatial_stats(
    case_dir: Path, field_map: dict[str, FieldStats]
) -> dict[str, FieldStats]:
    """Add centroid_xy_above_p95 + largest_cluster_n_cells_above_p95 where possible.

    Returns a new dict with the same keys; values that couldn't be enriched are
    returned unchanged. If the VTK file is missing, prints a warning and returns
    the input dict as-is.
    """
    vtk_path = _find_vtk_path(case_dir)
    if vtk_path is None:
        print(
            f"WARNING: spatial stats unavailable — no VTK files in {case_dir}/VTK/. "
            "Run foamToVTK (via scripts/run_render.py) before metric extraction "
            "to enable percentile-zone centroid + cluster stats.",
            file=sys.stderr,
        )
        return field_map

    try:
        import pyvista as pv  # local import — keeps extractor importable in lean envs
        mesh = pv.read(str(vtk_path))
    except Exception as e:  # pragma: no cover — depends on installed pyvista version
        print(f"WARNING: could not load VTK {vtk_path}: {e}", file=sys.stderr)
        return field_map

    cell_centers = _safe_cell_centers(mesh)

    out = dict(field_map)
    for logical_name, stats in field_map.items():
        if stats is None or stats.is_uniform or stats.p95 is None:
            continue
        scalars = _extract_scalar_array(mesh, logical_name)
        if scalars is None or cell_centers is None:
            continue
        # Sanity: scalar length should match cell count if the array lives on cells
        if len(scalars) != len(cell_centers):
            continue
        spatial = _spatial_summary(mesh, scalars, cell_centers, stats.p95, logical_name)
        if spatial is None:
            continue
        centroid_xy, cluster_size = spatial
        out[logical_name] = dataclasses.replace(
            stats,
            centroid_xy_above_p95=centroid_xy,
            largest_cluster_n_cells_above_p95=cluster_size,
        )
    return out


def _safe_cell_centers(mesh) -> np.ndarray | None:
    try:
        cc = mesh.cell_centers().points
        return np.asarray(cc)
    except Exception:  # pragma: no cover
        return None


def _extract_scalar_array(mesh, logical_name: str) -> np.ndarray | None:
    """Return a per-cell scalar array for the given logical field name.

    For velocity_magnitude the U vector is converted to magnitude here. For
    other fields the stored cell-data array is returned. Point-data fallback
    returns None — spatial centroid math requires cell positions to align with
    the parsed n_cells.
    """
    vtk_name = _VTK_ARRAY_NAMES.get(logical_name)
    if vtk_name is None:
        return None
    if vtk_name not in mesh.cell_data:
        return None
    arr = np.asarray(mesh.cell_data[vtk_name])
    if logical_name == "velocity_magnitude":
        if arr.ndim != 2 or arr.shape[1] < 3:
            return None
        return np.linalg.norm(arr[:, :3], axis=1)
    if arr.ndim != 1:
        return None
    return arr


def _spatial_summary(
    mesh, scalars: np.ndarray, cell_centers: np.ndarray, p95_value: float, logical_name: str
) -> tuple[tuple[float, float], int] | None:
    """Return (centroid_xy, largest_cluster_n_cells) for cells with scalars > p95."""
    mask = scalars > p95_value
    if not mask.any():
        return None
    masked_centers = cell_centers[mask]
    centroid_xy = (
        float(np.mean(masked_centers[:, 0])),
        float(np.mean(masked_centers[:, 1])),
    )
    cluster = _largest_cluster_size(mesh, scalars, p95_value, logical_name)
    if cluster is None:
        cluster = int(mask.sum())
    return centroid_xy, cluster


def _largest_cluster_size(
    mesh, scalars: np.ndarray, p95_value: float, logical_name: str
) -> int | None:
    """Cell count of the largest connected cluster of cells with scalars > p95."""
    try:
        # Stash a sentinel scalar on the mesh, threshold, then connectivity.
        # Use a unique key to avoid clobbering the user's data.
        sentinel = f"__phase_a_{logical_name}__"
        mesh.cell_data[sentinel] = scalars
        try:
            # threshold(value, scalars) returns cells where scalar >= value.
            subset = mesh.threshold(value=p95_value, scalars=sentinel, preference="cell")
            if subset.n_cells == 0:
                return 0
            labeled = subset.connectivity()
            region_ids = labeled.cell_data.get("RegionId")
            if region_ids is None:
                return int(subset.n_cells)
            _unique, counts = np.unique(np.asarray(region_ids), return_counts=True)
            return int(counts.max())
        finally:
            if sentinel in mesh.cell_data:
                del mesh.cell_data[sentinel]
    except Exception:  # pragma: no cover — depends on PyVista internals
        return None


# ── Per-zone metric extraction (Phase A2) ─────────────────────────────────────

def load_zones_from_json(zones_json_path: Path) -> list[Zone]:
    """Parse a zones.json file into a list of Zone objects.

    Schema (minimum):
        {
          "version": "0.1",
          "zones": [
            {
              "name": "pool_1",
              "x_range": [0.0, 3.0],
              "y_range": [0.0, 2.5],
              "z_range": null,                  // null = unconstrained
              "description": "First pool"       // optional
            }
          ]
        }

    Returns an empty list if the file is missing or malformed (with a stderr
    warning) — per-zone metrics are an optional capability.
    """
    import json
    if not zones_json_path.is_file():
        return []
    try:
        data = json.loads(zones_json_path.read_text(encoding="utf-8"))
    except Exception as e:  # pragma: no cover — bad json
        print(f"WARNING: could not parse {zones_json_path}: {e}", file=sys.stderr)
        return []
    zone_list = data.get("zones", [])
    out: list[Zone] = []
    for z in zone_list:
        if "name" not in z:
            continue
        out.append(Zone(
            name=z["name"],
            x_range=tuple(z["x_range"]) if z.get("x_range") else None,
            y_range=tuple(z["y_range"]) if z.get("y_range") else None,
            z_range=tuple(z["z_range"]) if z.get("z_range") else None,
            description=z.get("description", ""),
        ))
    return out


# ── Subtask 29 (Z3): patch-aggregate metrics ──────────────────────────────────


def _detect_outlet_jet_via_stream(
    case_dir: Path,
    time_step: float | int | None,
    patch_cell_centers_x: np.ndarray,
    patch_cell_centers_y: np.ndarray,
    patch_velocity_magnitude: np.ndarray,
) -> tuple[float, int, tuple[float, ...], tuple[float, ...]]:
    """Detect the outlet's jet by intersecting the volumetric stream mask
    with the outlet patch's y-range.

    Subtask 43 (2026-05-13): replaces the legacy ``_detect_attraction_bands``
    which used the biology floor (``velocity_min_mps``) as the
    band-detection gate. That conflated "no jet exists" with "jet exists
    but is sub-threshold" — the v4 paid run had ``attraction_velocity_mps
    = 0.0`` despite a real ~1.4 m/s jet on the outlet, because no cell
    cleared the threshold (then 2.0 m/s; now 2.4 m/s per subtask 54).

    New detector:

      1. Read the volumetric VTK (``case_<time>.vtk``); sample |U| on a
         regular xy grid (same path the renderer uses, via
         :func:`fishflow.metrics.geometry.sample_field_on_grid`).
      2. Build the stream mask via the shared
         :func:`fishflow.metrics.geometry.identify_stream_mask` — the
         SAME mask the rendered ``jet_compatibility`` /
         ``pocket_compatibility`` plates draw. Single source of truth.
      3. Find the rightmost ~1-cell-wide x-slice of the grid (the
         "outlet column").
      4. Walk connected y-runs in that column to enumerate stream
         components touching the outlet.
      5. For each component: map its y-range back to outlet patch cells
         whose centroid y lies in that range; compute per-component
         ``(width, p95 |U|)`` over the matched patch cells.

    Returns ``(attraction_width_m, n_components, band_widths_m,
    band_p95_velocities_mps)``:

    - ``attraction_width_m`` — sum of per-component widths (the total
      y-extent the stream occupies on the outlet, gaps excluded). Same
      summation convention as the legacy detector.
    - ``n_components`` — number of disconnected stream runs touching the
      outlet patch.
    - ``band_widths_m`` / ``band_p95_velocities_mps`` — per-component
      tuples, sorted strongest-first by p95 |U| so the verdict's
      ``max(band_p95s)`` reads the strongest component.

    Empty-cases (all return ``(0.0, 0, (), ())``):

    - Volumetric VTK missing for this time step → silently degrade
      (the patch path still emits whatever PatchStats fields it can).
    - Stream mask empty (still water).
    - Stream mask exists but no component reaches the outlet column.
    - Outlet column has stream presence but no outlet-patch cells fall
      in its y-range (mesh / patch mismatch).

    These mirror the legacy "0.0 width / 0.0 velocity" semantics that
    subtask 42's ``compute_parameter_change`` "metric is exactly 0"
    wording handles cleanly.
    """
    # Resolve the volumetric VTK path.
    if patch_cell_centers_x.size == 0 or patch_velocity_magnitude.size == 0:
        return 0.0, 0, (), ()
    if time_step is None:
        candidates = sorted((case_dir / "VTK").glob(f"{case_dir.name}_*.vtk"))
        if not candidates:
            return 0.0, 0, (), ()
        def _t_of(p: Path) -> int:
            try:
                return int(p.stem.split("_")[-1])
            except (ValueError, IndexError):
                return -1
        case_vtk = max(candidates, key=_t_of)
    else:
        case_vtk = case_dir / "VTK" / f"{case_dir.name}_{int(time_step)}.vtk"
        if not case_vtk.is_file():
            # Fall back to the latest <case_dir.name>_*.vtk.
            candidates = sorted((case_dir / "VTK").glob(f"{case_dir.name}_*.vtk"))
            if not candidates:
                return 0.0, 0, (), ()
            case_vtk = candidates[-1]

    import pyvista as pv  # local import — heavy dep
    from fishflow.metrics.geometry import (
        identify_stream_mask, sample_field_on_grid,
    )
    try:
        mesh = pv.read(str(case_vtk))
    except Exception:
        return 0.0, 0, (), ()
    # Ensure U_magnitude is on point data so sample_field_on_grid can read it.
    if "U" in mesh.point_data and "U_magnitude" not in mesh.point_data:
        mesh.point_data["U_magnitude"] = np.linalg.norm(
            mesh.point_data["U"], axis=1,
        )
    if "U_magnitude" not in mesh.point_data:
        # Try cell→point average as a fallback.
        if "U" in mesh.cell_data:
            cell_to_pt = mesh.cell_data_to_point_data()
            mesh.point_data["U_magnitude"] = np.linalg.norm(
                cell_to_pt.point_data["U"], axis=1,
            )
        else:
            return 0.0, 0, (), ()
    X, Y, Umag, valid = sample_field_on_grid(mesh, "U_magnitude")
    stream_mask = identify_stream_mask(Umag, valid)
    if not stream_mask.any():
        return 0.0, 0, (), ()

    # Outlet x-location = max of patch cell x. Take the rightmost grid
    # column(s) whose x is within one cell-width of the outlet.
    x_outlet = float(patch_cell_centers_x.max())
    x_grid = X[0, :]  # X is shape (n_y, n_x); x varies along columns
    dx_grid = float(x_grid[1] - x_grid[0]) if x_grid.size > 1 else 0.0
    if dx_grid <= 0:
        return 0.0, 0, (), ()
    col_mask = x_grid >= (x_outlet - dx_grid)
    if not col_mask.any():
        return 0.0, 0, (), ()
    outlet_columns = stream_mask[:, col_mask]
    # Collapse to 1D along y: True wherever ANY column in the outlet slab
    # has stream presence.
    outlet_slice = outlet_columns.any(axis=1)
    if not outlet_slice.any():
        return 0.0, 0, (), ()

    # Walk connected y-runs in the outlet slice. Each run is one stream
    # component touching the outlet (the volumetric mask may have many
    # components elsewhere; we only care about those reaching the outlet).
    y_grid = Y[:, 0]  # Y is shape (n_y, n_x); y varies along rows
    runs: list[tuple[float, float]] = []  # (y_start, y_end) per run
    i = 0
    n_rows = outlet_slice.size
    while i < n_rows:
        if not outlet_slice[i]:
            i += 1
            continue
        run_start = i
        while i < n_rows and outlet_slice[i]:
            i += 1
        run_end = i - 1
        runs.append((float(y_grid[run_start]), float(y_grid[run_end])))

    if not runs:
        return 0.0, 0, (), ()

    # Map each grid y-range back to outlet patch cells. Per-component
    # p95 |U| + width are computed over the matched patch cells, not
    # over the volumetric grid — biology framing is "the jet on the
    # outlet face," not "the jet in the chamber interior."
    component_widths: list[float] = []
    component_p95s: list[float] = []
    # A small y-tolerance so cells centred ON the run's edge are
    # included. Use half a grid spacing (well below typical mesh dy).
    dy_grid = float(y_grid[1] - y_grid[0]) if y_grid.size > 1 else 0.0
    y_tol = max(0.5 * dy_grid, 1e-6)
    for y_lo, y_hi in runs:
        match = (
            (patch_cell_centers_y >= y_lo - y_tol)
            & (patch_cell_centers_y <= y_hi + y_tol)
        )
        if not match.any():
            continue
        matched_y = patch_cell_centers_y[match]
        matched_v = patch_velocity_magnitude[match]
        component_widths.append(
            float(matched_y.max() - matched_y.min())
        )
        # p95 on a 1-element array returns that element (matches the
        # legacy single-cell-band contract).
        component_p95s.append(float(np.percentile(matched_v, 95)))

    if not component_p95s:
        return 0.0, 0, (), ()

    # Sort strongest-first by p95 so the verdict's
    # ``max(band_p95_velocities_mps)`` and ``band_p95_velocities_mps[0]``
    # both point to the dominant attraction signal.
    order = np.argsort(-np.asarray(component_p95s))
    p95s_sorted = tuple(component_p95s[i] for i in order)
    widths_sorted = tuple(component_widths[i] for i in order)
    total_width = float(sum(widths_sorted))
    return total_width, len(p95s_sorted), widths_sorted, p95s_sorted


_PATCH_FIELD_NAME_MAP = (
    # (logical_field_name_for_FieldStats, vtk_array_name)
    # `velocity_magnitude` is derived from the U vector field (norm per cell).
    ("velocity_magnitude", "U"),
    ("turbulent_kinetic_energy", "k"),
    ("vorticity_magnitude", "mag(vorticity)"),
    ("q_criterion", "Q"),
)


def extract_patch_metrics(
    case_dir: Path,
    patch_name: str,
    time_step: float | int | None = None,
    velocity_min_mps: float | None = None,
) -> PatchStats | None:
    """Read ``VTK/<patch_name>/<patch_name>_<time>.vtk`` and compute patch stats.

    Subtask 29 (Z3) — first-class extractor surface for OpenFOAM patches
    (physical mesh surfaces written by ``foamToVTK``). Today only the outlet
    patch is consumed (by the ``outlet_attraction`` rule); the function is
    generic so future rules on inlet / walls / baffles can call it the same way.

    Args:
      case_dir: case directory containing ``VTK/<patch_name>/``.
      patch_name: physical patch name (e.g. ``"outlet"``).
      time_step: explicit time step to read; if ``None``, picks the largest
        ``<patch_name>_<time>.vtk`` (the converged step).
      velocity_min_mps: when supplied, runs the cross-section band detector
        at this velocity floor and populates ``attraction_width_m``,
        ``n_attraction_bands``, ``band_widths_m``. When ``None`` the attraction
        fields stay ``None`` (caller didn't ask for the width measurement).

    Returns ``None`` when the patch VTK directory is missing — keeps legacy
    callers (no patch-aware rule in thresholds) happy without surfacing an
    error.

    2D-only today (depth-averaged thin slab); see
    ``_detect_outlet_jet_via_stream`` docstring for the outlet attraction
    detection contract.
    """
    case_dir = Path(case_dir)
    patch_dir = case_dir / "VTK" / patch_name
    if not patch_dir.is_dir():
        return None

    # Pick the VTK file matching time_step or the latest converged step.
    candidates = sorted(patch_dir.glob(f"{patch_name}_*.vtk"))
    if not candidates:
        return None
    if time_step is not None:
        target = patch_dir / f"{patch_name}_{int(time_step)}.vtk"
        vtk_path = target if target.is_file() else candidates[-1]
    else:
        # Pick the largest time step (converged final iteration).
        def _t_of(p: Path) -> int:
            try:
                return int(p.stem.split("_")[-1])
            except (ValueError, IndexError):
                return -1
        vtk_path = max(candidates, key=_t_of)

    import pyvista as pv  # local import — heavy dep; only loaded when extractor runs
    mesh = pv.read(str(vtk_path))

    fields: dict[str, FieldStats] = {}
    cell_data = mesh.cell_data
    point_data = mesh.point_data

    def _array(name: str) -> np.ndarray | None:
        if name in cell_data:
            return np.asarray(cell_data[name])
        if name in point_data:
            return np.asarray(point_data[name])
        return None

    for logical_name, vtk_name in _PATCH_FIELD_NAME_MAP:
        arr = _array(vtk_name)
        if arr is None:
            continue
        if vtk_name == "U":
            # Velocity vector → per-cell magnitude
            if arr.ndim != 2 or arr.shape[1] != 3:
                continue
            values = np.linalg.norm(arr, axis=1)
        else:
            values = np.asarray(arr).reshape(-1)
        fs = _field_stats_from_values(logical_name, values)
        if fs is not None:
            fields[logical_name] = fs

    velocity_field = fields.get("velocity_magnitude")
    if velocity_field is None:
        # Patch has no U field — return what we have, no attraction width.
        return PatchStats(name=patch_name, n_cells=int(mesh.n_cells), fields=fields)

    attraction_width_m: float | None = None
    n_attraction_bands: int | None = None
    band_widths_m: tuple[float, ...] = ()
    band_p95_velocities_mps: tuple[float, ...] = ()
    attraction_velocity_mps: float | None = None
    if velocity_min_mps is not None:
        # ``velocity_min_mps`` is no longer used as a band-DETECTION gate
        # (subtask 43, 2026-05-13). Its presence still flags that the
        # caller wants the attraction-band fields populated; the
        # detection itself uses the shared volumetric stream mask. The
        # biology floor stays load-bearing in the verdict engine where
        # the rule scores ``attraction_velocity_mps >= velocity_min_mps``.
        cell_centers = mesh.cell_centers().points
        # Velocity values aligned to cells (FieldStats.values preserves order).
        v_per_cell = np.asarray(velocity_field.values, dtype=float)
        # If FieldStats values came from the cell array directly the alignment
        # holds. If U was on points (rare for foamToVTK patches), fall back
        # to recomputing from cell-data when available; otherwise use point-
        # averaged values, which is acceptable for the depth-averaged strip.
        if v_per_cell.size != mesh.n_cells:
            U = mesh.cell_data.get("U")
            if U is None:
                U_pts = mesh.point_data.get("U")
                if U_pts is None:
                    return PatchStats(
                        name=patch_name, n_cells=int(mesh.n_cells), fields=fields,
                    )
                # Average point velocity to cells via PyVista helper.
                cell_mesh = mesh.point_data_to_cell_data()
                U = cell_mesh.cell_data["U"]
            v_per_cell = np.linalg.norm(np.asarray(U), axis=1)
        (
            attraction_width_m,
            n_attraction_bands,
            band_widths_m,
            band_p95_velocities_mps,
        ) = _detect_outlet_jet_via_stream(
            case_dir=case_dir,
            time_step=time_step,
            patch_cell_centers_x=cell_centers[:, 0],
            patch_cell_centers_y=cell_centers[:, 1],
            patch_velocity_magnitude=v_per_cell,
        )
        # Strongest component's p95 — biological framing for "jet" V.
        # When no components touch the outlet, set to 0.0 (mirrors the
        # attraction_width_m=0.0 "no findable attraction" convention
        # rather than None / unassessed). Subtask 42's
        # ``compute_parameter_change`` "metric is exactly 0" wording
        # catches the genuinely-empty case downstream.
        attraction_velocity_mps = (
            float(max(band_p95_velocities_mps))
            if band_p95_velocities_mps
            else 0.0
        )

    return PatchStats(
        name=patch_name,
        n_cells=int(mesh.n_cells),
        fields=fields,
        attraction_width_m=attraction_width_m,
        n_attraction_bands=n_attraction_bands,
        band_widths_m=band_widths_m,
        band_p95_velocities_mps=band_p95_velocities_mps,
        attraction_velocity_mps=attraction_velocity_mps,
    )


def _cells_in_zone(cell_centers: np.ndarray, zone: Zone) -> np.ndarray:
    """Boolean mask: True for cells whose center is inside the zone's bbox."""
    mask = np.ones(len(cell_centers), dtype=bool)
    if zone.x_range is not None:
        mask &= (cell_centers[:, 0] >= zone.x_range[0]) & (cell_centers[:, 0] <= zone.x_range[1])
    if zone.y_range is not None:
        mask &= (cell_centers[:, 1] >= zone.y_range[0]) & (cell_centers[:, 1] <= zone.y_range[1])
    if zone.z_range is not None:
        mask &= (cell_centers[:, 2] >= zone.z_range[0]) & (cell_centers[:, 2] <= zone.z_range[1])
    return mask


def _field_stats_from_values(name: str, values: np.ndarray) -> FieldStats | None:
    """Build a FieldStats from a numpy array of cell values. Returns None if empty."""
    if values.size == 0:
        return None
    is_uniform = bool(np.ptp(values) < 1e-12)
    p = np.percentile(values, [50, 90, 95, 99])
    return FieldStats(
        name=name,
        n_cells=int(values.size),
        min=float(values.min()),
        max=float(values.max()),
        mean=float(values.mean()),
        is_uniform=is_uniform,
        p50=float(p[0]),
        p90=float(p[1]),
        p95=float(p[2]),
        p99=float(p[3]),
        values=tuple(float(v) for v in values),
    )


def _zone_spatial_summary(
    cell_centers_in_zone: np.ndarray, scalars_in_zone: np.ndarray, p95_value: float
) -> tuple[tuple[float, float], int] | None:
    """Lightweight per-zone analog of `_spatial_summary`.

    Computes the above-p95 centroid by direct numpy masking (no PyVista clip),
    and approximates `largest_cluster_n_cells_above_p95` as the count of cells
    above p95 within the zone. Skipping connected-components here is a
    simplification — within a single zone the elevated cells tend to cluster
    naturally so the count is a useful proxy. If a future zone produces
    biologically meaningful disjoint clusters and we care about
    distinguishing them, we'd refactor to clip the PyVista mesh per-zone and
    run connectivity on the clip.
    """
    mask = scalars_in_zone > p95_value
    if not mask.any():
        return None
    masked_centers = cell_centers_in_zone[mask]
    centroid_xy = (
        float(np.mean(masked_centers[:, 0])),
        float(np.mean(masked_centers[:, 1])),
    )
    return centroid_xy, int(mask.sum())


def _build_zone_metrics(
    case_dir: Path,
    zones: list[Zone],
    field_map: dict[str, FieldStats],
) -> dict[str, dict[str, FieldStats]]:
    """Compute per-zone FieldStats by clipping the VTK to each zone's bbox.

    Returns {zone_name: {field_name: FieldStats}}. Empty dict if zones is
    empty, the VTK isn't present, or per-zone extraction failed.
    """
    if not zones:
        return {}
    vtk_path = _find_vtk_path(case_dir)
    if vtk_path is None:
        return {}
    try:
        import pyvista as pv
        mesh = pv.read(str(vtk_path))
    except Exception:  # pragma: no cover
        return {}
    cell_centers = _safe_cell_centers(mesh)
    if cell_centers is None:
        return {}

    out: dict[str, dict[str, FieldStats]] = {}
    for zone in zones:
        zone_mask = _cells_in_zone(cell_centers, zone)
        if not zone_mask.any():
            continue
        zone_centers = cell_centers[zone_mask]
        per_field: dict[str, FieldStats] = {}
        for logical_name, _stats in field_map.items():
            scalars = _extract_scalar_array(mesh, logical_name)
            if scalars is None or len(scalars) != len(cell_centers):
                continue
            zone_scalars = scalars[zone_mask]
            zone_stats = _field_stats_from_values(logical_name, zone_scalars)
            if zone_stats is None or zone_stats.is_uniform or zone_stats.p95 is None:
                if zone_stats is not None:
                    per_field[logical_name] = zone_stats
                continue
            spatial = _zone_spatial_summary(zone_centers, zone_scalars, zone_stats.p95)
            if spatial is not None:
                centroid_xy, cluster_size = spatial
                zone_stats = dataclasses.replace(
                    zone_stats,
                    centroid_xy_above_p95=centroid_xy,
                    largest_cluster_n_cells_above_p95=cluster_size,
                )
            per_field[logical_name] = zone_stats
        if per_field:
            out[zone.name] = per_field
    return out


# ── Subtask 19b: feature detection (low-velocity pockets, high-velocity jets) ─

def _detect_features(
    case_dir: Path,
    zones: list[Zone],
    thresholds: dict | None,
    user_parameters: dict | None,
    geometric_descriptors: dict | None = None,
) -> list[Feature]:
    """Detect connected-components features for every rule_kind=feature_predicate.

    Walks `thresholds` for blocks with `rule_kind: feature_predicate`, derives
    each rule's seed velocity (``sustained_swim_max × seed_velocity_multiplier``)
    and size criterion (``min_diameter_multiplier_fork_length × fork_length`` for
    pockets; ``slot_width × water_depth × min_area_factor_slot_cross_section``
    for jets), runs 4-neighbor connectivity over cells passing the seed test,
    and returns the resulting `Feature` objects (valid + too_small alike).

    De-duplicates by (feature_type, seed) so two rules sharing the same
    feature_type and seed produce one detection, not two.

    Returns an empty list when:
      * no thresholds dict is supplied (legacy callers; backwards-compatible)
      * no rule has rule_kind=feature_predicate
      * the VTK file isn't present (foamToVTK hasn't run)
      * sustained_swim_max isn't declared in the species thresholds
    """
    if not thresholds:
        return []

    velocity_th = thresholds.get("velocity_thresholds_mps", {})
    sustained_block = velocity_th.get("sustained_swim_max")
    if not isinstance(sustained_block, dict) or "value" not in sustained_block:
        return []
    sustained = float(sustained_block["value"])

    fork_length_mm = (
        thresholds.get("size_assumptions", {})
        .get("fork_length_mm", {})
        .get("typical")
    )
    fork_length_m = float(fork_length_mm) / 1000.0 if fork_length_mm else None

    # Subtask 47: slot width sourced from STL-measured descriptors.
    slot_width_m: float | None = None
    if isinstance(geometric_descriptors, dict):
        slots = geometric_descriptors.get("slots") or []
        if slots:
            try:
                slot_width_m = float(slots[0]["width_m"])
            except (TypeError, ValueError, KeyError):
                slot_width_m = None
    water_depth_m = (user_parameters or {}).get("water_depth_m")

    # Walk the thresholds dict; gather (feature_type, seed_v, size_criterion)
    # tuples without evaluating the rule yet.
    detection_jobs: dict[tuple[str, float], dict] = {}
    for group_name, group in thresholds.items():
        if not isinstance(group, dict):
            continue
        for tname, tobj in group.items():
            if not isinstance(tobj, dict):
                continue
            if tobj.get("rule_kind") != "feature_predicate":
                continue
            ftype = tobj.get("feature_type")
            fp = tobj.get("filter_params") or {}
            # Two seed-derivation paths, gated by feature_type:
            #   - Velocity-based (pockets / jets): seed = sustained × multiplier
            #   - Q-criterion-based (problematic_eddy): seed read directly from
            #     `seed_threshold_min` in filter_params (no sustained multiplier;
            #     Q is in 1/s², not body-length-velocity-relative)
            seed_mult = fp.get("seed_velocity_multiplier_sustained_swim_max")
            if ftype in ("low_velocity_pocket", "high_velocity_jet"):
                if seed_mult is None:
                    continue
                seed = sustained * float(seed_mult)
                key = (ftype, seed)
                if key in detection_jobs:
                    continue   # already queued — same type+seed dedup
            elif ftype == "problematic_eddy":
                # Q-criterion seed; key is (ftype, seed_min) — see Q-criterion
                # branch below for derivation.
                seed_threshold_min = fp.get("seed_threshold_min")
                if seed_threshold_min is None:
                    continue
                seed = float(seed_threshold_min)
                key = (ftype, seed)
                if key in detection_jobs:
                    continue
            else:
                # Unknown feature_type — silently skip; future subtasks may add more.
                continue

            if ftype == "low_velocity_pocket":
                if fork_length_m is None:
                    continue
                n_fork = float(fp.get("min_diameter_multiplier_fork_length", 2))
                detection_jobs[key] = {
                    "feature_type": ftype,
                    "seed_velocity": seed,
                    "direction": "below",
                    "size_criterion": ("min_diameter_m", fork_length_m * n_fork),
                }
            elif ftype == "high_velocity_jet":
                if slot_width_m is None or water_depth_m is None:
                    continue
                area_factor = float(fp.get("min_area_factor_slot_cross_section", 0.5))
                detection_jobs[key] = {
                    "feature_type": ftype,
                    "seed_velocity": seed,
                    "direction": "above",
                    "size_criterion": (
                        "min_area_m2",
                        float(slot_width_m) * float(water_depth_m) * area_factor,
                    ),
                }
            elif ftype == "problematic_eddy":
                # Subtask 24: vortex detection using Q-criterion (Q > 0 = rotation-
                # dominated cells per Hunt-Wray-Moin 1988). Tritico-Cotel-2010's
                # 76% × FL spill threshold motivates the size filter — eddies
                # with diameter in [min, max] m destabilize the fish; smaller
                # are too small to topple the fish, larger are slow background
                # structures the fish swims through.
                seed_field = fp.get("seed_field", "Q_criterion")
                min_d = fp.get("min_diameter_m")
                max_d = fp.get("max_diameter_m")
                if min_d is None or max_d is None:
                    continue
                detection_jobs[key] = {
                    "feature_type": ftype,
                    "seed_velocity": seed,  # repurposed: seed value for Q field
                    "direction": "above",
                    "size_criterion": ("size_in_range_m", float(min_d), float(max_d)),
                    "seed_field_name": seed_field,
                    "min_cell_count": int(fp.get("min_cell_count", 1)),
                }

    if not detection_jobs:
        return []

    vtk_path = _find_vtk_path(case_dir)
    if vtk_path is None:
        print(
            f"WARNING: feature detection unavailable — no VTK files in "
            f"{case_dir}/VTK/. Run foamToVTK before metric extraction.",
            file=sys.stderr,
        )
        return []

    try:
        import pyvista as pv  # local import — keeps extractor importable lean
        mesh = pv.read(str(vtk_path))
    except Exception as e:  # pragma: no cover
        print(f"WARNING: feature detection: could not load VTK {vtk_path}: {e}",
              file=sys.stderr)
        return []

    cell_centers = _safe_cell_centers(mesh)
    if cell_centers is None:
        return []

    # Velocity magnitude per cell from the U vector field
    U_arr = None
    if "U" in mesh.cell_data:
        U_arr = np.asarray(mesh.cell_data["U"])
    if U_arr is None or U_arr.ndim != 2 or U_arr.shape[1] < 3:
        return []
    Umag = np.linalg.norm(U_arr[:, :3], axis=1)

    # Per-cell xy area: cell volume / mesh z-extent (uniform-z 2D-depth-averaged
    # convention). For non-uniform-z cells this is a lower bound but adequate
    # for screening.
    cell_areas = _per_cell_xy_areas(mesh)

    out: list[Feature] = []
    for job in detection_jobs.values():
        out.extend(_detect_components(
            mesh, cell_centers, Umag, cell_areas, zones, **job,
        ))
    # Diagnostic counts of the distinct feature_types we ended up generating.
    # Useful when extending to new feature_types — fails loud on accidental
    # type collisions in detection_jobs.
    return out


def _per_cell_xy_areas(mesh) -> np.ndarray:
    """Cell-wise xy area = cell volume / mesh z-extent.

    For our 2D-depth-averaged meshes (single cell layer in z) this gives the
    true xy area. For multi-layer 3D meshes it's a lower-bound proxy adequate
    for screening — feature detection lives at xy-projected screening
    confidence anyway.
    """
    try:
        sized = mesh.compute_cell_sizes(length=False, area=False, volume=True)
        volumes = np.asarray(sized.cell_data["Volume"])
    except Exception:  # pragma: no cover
        return np.ones(mesh.n_cells, dtype=float)
    bounds = mesh.bounds
    z_thickness = max(bounds[5] - bounds[4], 1e-9)
    return np.abs(volumes) / z_thickness


def _detect_components(
    mesh,
    cell_centers: np.ndarray,
    Umag: np.ndarray,
    cell_areas: np.ndarray,
    zones: list[Zone],
    *,
    feature_type: str,
    seed_velocity: float,
    direction: str,
    size_criterion: tuple,
    seed_field_name: str | None = None,
    min_cell_count: int = 1,
) -> list[Feature]:
    """4-neighbor connectivity on cells passing the seed test; returns Features.

    ``seed_field_name`` selects the per-cell scalar used for the threshold
    test. ``None`` (default) → use Umag (subtask 19b pocket / jet detection).
    ``"Q_criterion"`` → use the foamPostProcess-output Q-criterion field
    stored as cell_data["Q"] (subtask 24 problematic_eddy detection;
    rotation-dominated cells where Q > 0 per Hunt-Wray-Moin 1988).
    """
    import pyvista as pv  # noqa: F401  (only used via mesh methods)

    # Resolve which field array is our seed scalar, then stamp it onto the
    # mesh under a unique sentinel name to avoid clobbering callers' data.
    sentinel = f"__feature_{feature_type}_{int(seed_velocity * 1000)}__"
    origid_key = "__feature_origid__"
    if seed_field_name == "Q_criterion":
        # foamPostProcess writes the Q field under the literal name "Q".
        if "Q" not in mesh.cell_data:
            return []
        seed_array = np.asarray(mesh.cell_data["Q"])
    else:
        # Default: velocity magnitude (pocket / jet seeds — subtask 19b).
        seed_array = Umag
    mesh.cell_data[sentinel] = seed_array
    # Stamp our own cell IDs — PyVista's threshold filter doesn't auto-attach
    # `vtkOriginalCellIds` in our installed version (0.48). The stamp is
    # propagated through threshold + connectivity as ordinary cell data.
    mesh.cell_data[origid_key] = np.arange(mesh.n_cells, dtype=np.int64)
    try:
        # PyVista threshold is inclusive: cells where scalar >= value (above)
        # or scalar <= value (invert=True, below). We treat the boundary as
        # included on whichever side the rule cares about; biology-side
        # difference is negligible at the seed.
        if direction == "above":
            subset = mesh.threshold(
                value=seed_velocity, scalars=sentinel, preference="cell",
            )
        else:  # below
            subset = mesh.threshold(
                value=seed_velocity, scalars=sentinel, preference="cell",
                invert=True,
            )
        if subset.n_cells == 0:
            return []
        labeled = subset.connectivity()
    finally:
        if sentinel in mesh.cell_data:
            del mesh.cell_data[sentinel]
        if origid_key in mesh.cell_data:
            del mesh.cell_data[origid_key]

    region_ids = labeled.cell_data.get("RegionId")
    if region_ids is None:
        return []
    region_ids = np.asarray(region_ids)

    # Recover original cell indices from our self-stamped array
    orig_ids_arr = labeled.cell_data.get(origid_key)
    if orig_ids_arr is None:
        orig_ids_arr = subset.cell_data.get(origid_key)
    if orig_ids_arr is None:
        return []
    original_ids = np.asarray(orig_ids_arr, dtype=int)

    out: list[Feature] = []
    for region in np.unique(region_ids):
        mask = region_ids == region
        cell_ids = original_ids[mask]
        if cell_ids.size == 0:
            continue
        # Sub-grid noise pre-filter (subtask 24 follow-up, 2026-05-07): drop
        # components whose cell count is below the resolution at which the
        # feature_type is meaningful. For problematic_eddy with Q > 0 on a
        # discrete mesh, this strips ~12 zero-diameter single-cell "eddies"
        # plus several 5–15 cm sub-fish noise structures before they hit the
        # bounding-circle size filter. Default 1 = no filter (preserves
        # backwards-compat for pocket / jet detection where rule-level
        # min_diameter / min_area criteria already shape the output).
        if cell_ids.size < min_cell_count:
            continue
        feature = _build_feature(
            cell_ids, cell_centers, Umag, cell_areas, zones,
            feature_type, size_criterion,
        )
        out.append(feature)
    return out


def _build_feature(
    cell_ids: np.ndarray,
    cell_centers: np.ndarray,
    Umag: np.ndarray,
    cell_areas: np.ndarray,
    zones: list[Zone],
    feature_type: str,
    size_criterion: tuple[str, float],
) -> Feature:
    """Compute per-feature stats, extent, zone overlap, validity for one component."""
    centers = cell_centers[cell_ids]
    values = Umag[cell_ids]
    areas = cell_areas[cell_ids]

    p = np.percentile(values, [50, 90, 95, 99])
    centroid_xy = (float(centers[:, 0].mean()), float(centers[:, 1].mean()))
    bbox_xy = (
        float(centers[:, 0].min()), float(centers[:, 0].max()),
        float(centers[:, 1].min()), float(centers[:, 1].max()),
    )
    area_m2 = float(areas.sum())
    # Bounding-circle diameter approximation: bbox diagonal of cell centers.
    # Defensible for screening — a region whose bbox diagonal is below the
    # criterion definitely doesn't fit a fish in any orientation; one whose
    # diagonal is above may or may not, but that's the right side of the
    # screening question.
    diag = math.sqrt(
        (bbox_xy[1] - bbox_xy[0]) ** 2 + (bbox_xy[3] - bbox_xy[2]) ** 2
    )
    bounding_circle_diameter_m = float(diag)

    # Zone overlap: cell with center in zone's xy bbox
    overlapping = []
    for zone in zones:
        x0, x1 = zone.x_range if zone.x_range is not None else (-math.inf, math.inf)
        y0, y1 = zone.y_range if zone.y_range is not None else (-math.inf, math.inf)
        in_zone = (
            (centers[:, 0] >= x0) & (centers[:, 0] <= x1)
            & (centers[:, 1] >= y0) & (centers[:, 1] <= y1)
        )
        if bool(in_zone.any()):
            overlapping.append(zone.name)

    # Validity vs the rule's size criterion. Three criterion kinds:
    #   * "min_diameter_m" — feature valid iff diameter ≥ threshold (pockets)
    #   * "min_area_m2" — feature valid iff area ≥ threshold (jets)
    #   * "size_in_range_m" — feature valid iff min ≤ diameter ≤ max
    #     (subtask 24 problematic_eddy: too-small eddies pass through, too-
    #     large eddies are slow background structures the fish swims through;
    #     only mid-scale eddies destabilize per Tritico-Cotel-2010's 76% × FL)
    crit_kind = size_criterion[0]
    if crit_kind == "min_diameter_m":
        crit_value = size_criterion[1]
        if bounding_circle_diameter_m < crit_value:
            validity = "too_small"
            invalidity_reason = (
                f"bounding-circle diameter {bounding_circle_diameter_m:.3f} m "
                f"< {crit_value:.3f} m minimum"
            )
        else:
            validity = "valid"
            invalidity_reason = ""
    elif crit_kind == "min_area_m2":
        crit_value = size_criterion[1]
        if area_m2 < crit_value:
            validity = "too_small"
            invalidity_reason = (
                f"area {area_m2:.4f} m² < {crit_value:.4f} m² minimum"
            )
        else:
            validity = "valid"
            invalidity_reason = ""
    elif crit_kind == "size_in_range_m":
        min_d, max_d = size_criterion[1], size_criterion[2]
        if bounding_circle_diameter_m < min_d:
            validity = "too_small"
            invalidity_reason = (
                f"bounding-circle diameter {bounding_circle_diameter_m:.3f} m "
                f"< {min_d:.3f} m minimum (eddy too small to destabilize)"
            )
        elif bounding_circle_diameter_m > max_d:
            validity = "too_large"
            invalidity_reason = (
                f"bounding-circle diameter {bounding_circle_diameter_m:.3f} m "
                f"> {max_d:.3f} m maximum (eddy too large; slow background "
                "structure fish swims through, not a destabilizing vortex)"
            )
        else:
            validity = "valid"
            invalidity_reason = ""
    else:  # pragma: no cover — defensive
        validity = "valid"
        invalidity_reason = ""

    return Feature(
        feature_type=feature_type,
        n_cells=int(cell_ids.size),
        cell_indices=tuple(int(i) for i in cell_ids),
        min=float(values.min()),
        max=float(values.max()),
        mean=float(values.mean()),
        p50=float(p[0]),
        p90=float(p[1]),
        p95=float(p[2]),
        p99=float(p[3]),
        centroid_xy=centroid_xy,
        bbox_xy=bbox_xy,
        area_m2=area_m2,
        bounding_circle_diameter_m=bounding_circle_diameter_m,
        overlapping_zones=tuple(overlapping),
        validity=validity,
        invalidity_reason=invalidity_reason,
        values=tuple(float(v) for v in values),
    )


# ── Subtask 27 (Z1): strong-resting pocket detection ─────────────────────────

def _resolve_pocket_velocity_max(thresholds: dict) -> float | None:
    """Find the lasso's velocity ceiling in the species thresholds.

    Subtask 28 (Z2) moved the lasso constant from the old
    ``design_max_in_pool.value`` into
    ``pocket_count_minimum.filter_params.pocket_velocity_max_mps``. This
    helper checks the new location first and falls back to the legacy
    location for thresholds.json files that haven't migrated. Returns
    None when neither is present (juvenile thresholds today).
    """
    velocity = thresholds.get("velocity_thresholds_mps", {})

    pcm = velocity.get("pocket_count_minimum")
    if isinstance(pcm, dict):
        fp = pcm.get("filter_params") or {}
        v = fp.get("pocket_velocity_max_mps")
        if isinstance(v, (int, float)):
            return float(v)

    legacy = velocity.get("design_max_in_pool")
    if isinstance(legacy, dict) and "value" in legacy:
        return float(legacy["value"])

    return None


def _detect_pockets(
    case_dir: Path,
    thresholds: dict | None,
    user_parameters: dict | None,
) -> list[PocketSummary]:
    """Run the strong-resting lasso and return pockets ordered entrance→exit.

    Returns an empty list when:
      * thresholds aren't supplied (legacy callers; backwards-compatible)
      * the species lacks a `pocket_count_minimum` block — or the legacy
        `design_max_in_pool` block (juveniles today; the migration path
        keeps backwards-compat with thresholds.json files that haven't
        moved to the subtask 28 schema yet)
      * fork_length isn't declared in the thresholds (can't size the
        clearance / width filters)
      * the VTK file isn't present (foamToVTK hasn't run)

    Detection algorithm — samples the mesh onto a regular grid (default
    n_x=200), runs the AND-gate (V ≤ 0.5 × pocket_velocity_max ∧
    wall-clearance ≥ 0.2 × FL), 4-conn connected components, drops
    components whose narrowest bbox dim < 0.5 × FL, then maps grid points
    inside each surviving component back to mesh cells via cell-center
    nearest-neighbor. The mapping introduces grid-resolution aliasing on
    the order of one grid cell; bumping ``n_x`` shrinks it.
    """
    if not thresholds:
        return []
    pocket_max = _resolve_pocket_velocity_max(thresholds)
    if pocket_max is None:
        return []

    fork_length_mm = (
        thresholds.get("size_assumptions", {})
        .get("fork_length_mm", {})
        .get("typical")
    )
    if not fork_length_mm:
        return []
    fork_length_m = float(fork_length_mm) / 1000.0

    vtk_path = _find_vtk_path(case_dir)
    if vtk_path is None:
        print(
            f"WARNING: pocket detection unavailable — no VTK files in "
            f"{case_dir}/VTK/. Run foamToVTK first.",
            file=sys.stderr,
        )
        return []

    try:
        import pyvista as pv
        from fishflow.metrics.geometry import (
            detect_resting_components, pair_strong_into_broader,
        )
        mesh = pv.read(str(vtk_path))
    except Exception as e:  # pragma: no cover
        print(f"WARNING: pocket detection: could not load VTK {vtk_path}: {e}",
              file=sys.stderr)
        return []

    # Make sure |U| is on the mesh — `sample_field_on_grid` reads it as
    # `U_magnitude` from the sampled point data, which requires the field to
    # exist on the mesh first.
    if "U_magnitude" not in mesh.point_data and "U" in mesh.point_data:
        U = np.asarray(mesh.point_data["U"])
        mesh.point_data["U_magnitude"] = np.linalg.norm(U, axis=1)
    if "U_magnitude" not in mesh.point_data and "U" in mesh.cell_data:
        # cell-centered U → derive a point-centered magnitude via PyVista's
        # cell-to-point conversion. Cheaper alternative: build U_magnitude on
        # cells, sample the mesh; we only need it on points for `sample`.
        try:
            mesh = mesh.cell_data_to_point_data()
            U = np.asarray(mesh.point_data["U"])
            mesh.point_data["U_magnitude"] = np.linalg.norm(U, axis=1)
        except Exception:
            pass
    if "U_magnitude" not in mesh.point_data:
        return []

    # Subtask 51: read tier multipliers + area-ratio cutoff from filter_params
    # (with safe defaults matching the biology audit's locked values).
    rule_block = thresholds.get("velocity_thresholds_mps", {}).get(
        "pocket_count_minimum", {}
    )
    fp = rule_block.get("filter_params", {}) if isinstance(rule_block, dict) else {}
    strong_mult = float(fp.get("strong_resting_multiplier", 0.5))
    broader_mult = float(fp.get("broader_resting_multiplier", 1.0))
    area_ratio_cutoff = float(fp.get("area_ratio_too_uniform_cutoff", 0.7))

    strong_comps, broader_comps, _X, _Y, _Umag, _valid, _sm, _bm = (
        detect_resting_components(
            mesh, pocket_max=pocket_max, fork_length_m=fork_length_m,
            strong_multiplier=strong_mult, broader_multiplier=broader_mult,
        )
    )
    if not strong_comps and not broader_comps:
        return []

    cell_centers = _safe_cell_centers(mesh)
    if cell_centers is None or len(cell_centers) == 0:
        return []
    cc2d = cell_centers[:, :2].astype(np.float32)

    def _grid_to_mesh_cell_ids(grid_xy: np.ndarray) -> list[int]:
        """Map grid points → mesh cells via vectorized nearest-neighbor."""
        if grid_xy.size == 0:
            return []
        grid_pts = grid_xy.astype(np.float32)
        chunk = 1024
        nearest_cell_ids = np.empty(grid_pts.shape[0], dtype=np.int64)
        for i in range(0, grid_pts.shape[0], chunk):
            seg = grid_pts[i:i + chunk]
            d2 = ((seg[:, None, 0] - cc2d[None, :, 0]) ** 2
                  + (seg[:, None, 1] - cc2d[None, :, 1]) ** 2)
            nearest_cell_ids[i:i + chunk] = np.argmin(d2, axis=1)
        return sorted({int(i) for i in nearest_cell_ids})

    # Subtask 51 — pair strong components into their enclosing broader.
    # Each strong gets either a matching broader index or -1 (orphan).
    pairs = pair_strong_into_broader(strong_comps, broader_comps)

    # Per-broader-index: area_ratio = (sum of paired strong areas) / broader area
    # A broader pocket may enclose zero, one, or multiple strong pockets;
    # multi-strong is rare but the ratio sums them faithfully.
    broader_strong_area: dict[int, float] = {}
    for si, bi in pairs:
        if bi < 0:
            continue
        broader_strong_area[bi] = (
            broader_strong_area.get(bi, 0.0)
            + float(strong_comps[si].area_m2)
        )

    # Compute area_ratio per broader pocket. A broader pocket with no
    # strong children has ratio 0.0 (no preferred-resting core) — valid
    # but unusual; surfaces as a diagnostic.
    broader_area_ratio: dict[int, float] = {}
    for bi, b in enumerate(broader_comps):
        if b.area_m2 <= 0.0:
            broader_area_ratio[bi] = 0.0
        else:
            broader_area_ratio[bi] = (
                broader_strong_area.get(bi, 0.0) / float(b.area_m2)
            )

    # Apply too_uniform validity to coupled pairs. The filter operates at
    # the broader-pocket level: if a broader pocket's area_ratio > cutoff,
    # both the broader pocket AND any strong pocket(s) inside it get
    # marked "too_uniform" (they're a coupled pair — disqualifying one
    # disqualifies its partner).
    broader_validity: dict[int, tuple[str, str]] = {}
    for bi, ratio in broader_area_ratio.items():
        if ratio > area_ratio_cutoff:
            broader_validity[bi] = (
                "too_uniform",
                f"area ratio {ratio:.2f} > {area_ratio_cutoff:.2f} cutoff "
                "(flat slow zone — strong/broader regions nearly identical, "
                "no velocity gradient; fish wouldn't recognize as shelter)",
            )
        else:
            broader_validity[bi] = ("valid", "")

    # Build PocketSummary entries for BOTH tiers.
    pockets: list[PocketSummary] = []

    # Broader tier (verdict-scored) — emit first per spec emphasis.
    for bi, b in enumerate(broader_comps):
        cell_ids = _grid_to_mesh_cell_ids(b.grid_xy)
        if not cell_ids:
            continue
        validity, reason = broader_validity.get(bi, ("valid", ""))
        ratio = broader_area_ratio.get(bi)
        pockets.append(PocketSummary(
            centroid_xy=b.centroid_xy,
            bbox_xy=b.bbox_xy,
            area_m2=b.area_m2,
            n_cells=len(cell_ids),
            mean_velocity_mps=b.mean_velocity_mps,
            min_bbox_dim_m=b.min_bbox_dim_m,
            cell_indices=tuple(cell_ids),
            tier="broader",
            validity=validity,
            invalidity_reason=reason,
            area_ratio_strong_to_broader=ratio,
        ))

    # Strong tier (diagnostic) — inherit validity from enclosing broader pocket
    # so the coupled pair carries consistent disqualification semantics.
    strong_to_broader_idx = {si: bi for si, bi in pairs}
    for si, s in enumerate(strong_comps):
        cell_ids = _grid_to_mesh_cell_ids(s.grid_xy)
        if not cell_ids:
            continue
        bi = strong_to_broader_idx.get(si, -1)
        if bi >= 0:
            validity, reason = broader_validity.get(bi, ("valid", ""))
            ratio = broader_area_ratio.get(bi)
        else:
            # Orphan strong (no enclosing broader — should be rare; happens
            # only if broader width filter rejected the parent). Treat as
            # valid since the strong pocket is genuinely a preferred-resting
            # cell set; surface ratio as None (no broader pair).
            validity, reason = "valid", ""
            ratio = None
        pockets.append(PocketSummary(
            centroid_xy=s.centroid_xy,
            bbox_xy=s.bbox_xy,
            area_m2=s.area_m2,
            n_cells=len(cell_ids),
            mean_velocity_mps=s.mean_velocity_mps,
            min_bbox_dim_m=s.min_bbox_dim_m,
            cell_indices=tuple(cell_ids),
            tier="strong",
            validity=validity,
            invalidity_reason=reason,
            area_ratio_strong_to_broader=ratio,
        ))

    # Order: broader first (verdict-scored), then strong (diagnostic).
    # Within each tier, sort entrance→exit by centroid_x.
    pockets.sort(key=lambda p: (0 if p.tier == "broader" else 1, p.centroid_xy[0]))
    return pockets
