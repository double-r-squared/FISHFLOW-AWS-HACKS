"""Subtask 45 — chamber-type categorizer.

Maps ``ChamberDescriptors`` → ``ChamberCategory`` deterministically using
a literature-anchored decision tree. The categorizer is a **model** in
the ML-engineer sense (model architecture + feature selection + hyper-
parameter choice) even though the inference path is deterministic; the
classifier itself does no learning.

Taxonomy (subtask 45 scope):

- ``vertical_slot_fishway`` — Hameed-2021 §3 (vertical-slot review),
  Larinier-2002 Ch.6 §1 (baffle/Denil principles, distinguishes vertical-
  slot via discrete pools). Subtype matrix
  {centerline_jet, offset_jet} × {symmetric, asymmetric} = 4 leaves.
- ``custom_chamber`` — catch-all when one or more parent-category
  requirements fail. ``unmatched_criteria`` names which.

Out of scope (no instantiation on current BYOM inputs): ``pool_and_weir``,
``denil_fishway``, baffle-fishway variants. Reserve as future categories.

Provisional thresholds (``_provisional: true``; surfaced in
``docs/sources.md`` Pending section):

- ``OFFSET_THRESHOLD_RATIO`` = 0.2 (× pool_y_extent_m) — jet-centroid
  offset cutoff for centerline_jet vs offset_jet subtype. Hameed-2021
  cites Li-2018 for P/B-ratio-driven jet-position regimes (FP1 wall, FP2
  center, FP3 wall-opposite) but no numerical cutoff for "centered vs
  offset"; this is engineering judgment.
- ``HETEROGENEITY_RATIO_THRESHOLD`` = 2.0 (V_p95 / V_mean per pool) —
  fallback jet-presence proxy when ``jet_count == 0`` (the adult-chinook
  attraction_flow_min rule moved to patch_attraction in subtask 41; the
  feature_predicate jet detector no longer fires for adults). Hameed-2021
  §3 (Wu-1999, pattern 1) describes the 2D curved jet as producing
  V_max-in-jet much higher than mean plane-jet velocity — heterogeneity
  is the operative signal. The 2.0 ratio threshold is engineering
  judgment.
- ``TKE_BOUND_FACTOR`` = 1.0 (× tke_tolerable_max) — chamber-aggregate
  tke_p95 must be below this multiple of the species TKE threshold for
  the chamber to be biologically operative as a vertical-slot. Larinier-
  2002 §1 describes vertical-slot fishways as energy-dissipating; above
  the species TKE bound the chamber is not biologically a vertical-slot.
  The 1.0 multiplier is engineering judgment.
"""

from __future__ import annotations

from dataclasses import dataclass

from fishflow.metrics.chamber_descriptors import (
    ChamberDescriptors,
    PoolDescriptor,
)


# Hyperparameters — ML engineer's model architecture choices. Tuning these
# is a modeling decision, not a biology decision; thresholds.json values
# stay untouched. Each carries `_provisional` status in the audit note +
# docs/sources.md Pending section.
OFFSET_THRESHOLD_RATIO: float = 0.2
HETEROGENEITY_RATIO_THRESHOLD: float = 2.0
TKE_BOUND_FACTOR: float = 1.0

# Confidence-band cutoffs (fraction of evaluated criteria that match).
CONFIDENCE_HIGH_CUTOFF: float = 0.75
CONFIDENCE_MEDIUM_CUTOFF: float = 0.50
CONFIDENCE_LOW_CUTOFF: float = 0.25


@dataclass(frozen=True)
class ChamberCategory:
    """Categorical label + rubric for a CFD-extracted chamber.

    Subtask 45 output. Read by report template, biology agent prompt
    context, and the future GA optimizer's fitness function.
    """
    category: str
    subtype: str | None
    confidence: str
    matched_criteria: tuple[str, ...]
    unmatched_criteria: tuple[str, ...]
    rationale: str


# ── Per-criterion evaluators (literature-anchored) ──────────────────────────


def _criterion_dominant_jet_per_pool(
    pool: PoolDescriptor,
) -> tuple[bool, str]:
    """Each pool must show a single dominant jet — the defining hydraulic
    signature of vertical-slot fishways vs pool-and-weir (no concentrated
    jet) and vs Denil (continuous baffle-driven helical flow, no discrete
    pools).

    Primary signal: ``PoolDescriptor.jet_count >= 1`` (feature_predicate
    high-velocity-jet detection from subtask 19b).

    Fallback proxy (when jet_count == 0): velocity heterogeneity
    ``velocity_p95 / velocity_mean >= HETEROGENEITY_RATIO_THRESHOLD``.
    Rationale: adult-chinook's ``attraction_flow_min`` rule moved to
    ``patch_attraction`` in subtask 41, so the feature_predicate jet
    detector no longer fires for adults — yet the underlying flow regime
    is unchanged. Hameed-2021 §3 (citing Wu et al. 1999, pattern 1):
    *"The first pattern, or pattern 1, occurs at a slope of 5%. This flow
    can be considered as a 2D curved jet from one slot to the other with
    two recirculation areas with a total volume of about 73% of the water
    volume in the pool... the maximum velocity values that are measured
    in the jet through the pool was higher than the one measured in a
    plane jet."* Concentrated jets produce V_p95 ≫ V_mean — heterogeneity
    is the direct observable. The 2.0 ratio threshold is engineering
    judgment (``_provisional``; sources.md Pending).

    Citation: Hameed-2021 §3 (Wu et al. 1999); Larinier-2002 Ch.6 §1-2
    (vertical-slot principles).
    """
    if pool.jet_count >= 1:
        return True, "jet_count>=1"
    mean = pool.velocity_mean
    if mean <= 0:
        return False, "velocity_mean=0 (no flow signal)"
    ratio = pool.velocity_p95 / mean
    if ratio >= HETEROGENEITY_RATIO_THRESHOLD:
        return True, f"V_p95/V_mean={ratio:.2f} (heterogeneity proxy)"
    return False, f"V_p95/V_mean={ratio:.2f} < {HETEROGENEITY_RATIO_THRESHOLD}"


def _criterion_jet_within_chamber(
    pool: PoolDescriptor,
) -> tuple[bool, str]:
    """Detected jet's centroid lies inside the chamber's lateral extent —
    not at the wall boundary. Vertical-slot jets are bounded by the slot
    and propagate into the pool body (Larinier-2002 Ch.6 §2: baffles cause
    *"secondary helical currents to form which ensure an extremely
    efficient dissipation of energy in the flow through intense transfer
    of the momentum"* — implies the jet axis sits within the pool, not
    along the wall). A jet pinned to a wall is either (a) a flat
    wall-jet from poorly-detected feature centroids or (b) a Pattern-1
    spurious-jet artifact; either way disqualifies the vertical-slot
    classification.

    Operational check: ``|jet_centerline_offset_m| <= 0.5 × pool_y_extent_m``
    (jet centroid lies in the inner half of the pool's y-extent, not at
    the wall). Skipped (returns True with note) when no jet detected — the
    heterogeneity proxy already handled the parent-jet criterion.

    Citation: Larinier-2002 Ch.6 §1-2 (vertical-slot pool flow regime);
    Hameed-2021 §3 (Li et al. 2018, FP1 wall-jet → FP2 center-jet
    transition).
    """
    if pool.jet_centerline_offset_m is None:
        return True, "no jet detected (criterion vacuously satisfied)"
    half_y = 0.5 * pool.pool_y_extent_m
    if half_y <= 0:
        return True, "degenerate pool (y_extent=0)"
    offset_mag = abs(pool.jet_centerline_offset_m)
    if offset_mag <= half_y:
        return True, f"|offset|={offset_mag:.3f} <= half_y={half_y:.3f}"
    return False, f"|offset|={offset_mag:.3f} > half_y={half_y:.3f} (wall-pinned)"


def _criterion_pocket_per_pool(
    pool: PoolDescriptor,
) -> tuple[bool, str]:
    """Each pool contains at least one valid resting pocket (broader-tier,
    post subtask 51 lasso). NMFS-2023 §5.5.3.3 p.69 codifies the minimum
    vertical-slot pool dimensions (8 ft × 6 ft × 5 ft = 2.44 × 1.83 × 1.52
    m) as the structure that *"provides resting habitat for upstream
    migrating adult fish."* Vertical-slot fishways differ from Denil
    fishways precisely in providing discrete resting pools between energy-
    dissipating jets; absence of any resting pocket means the chamber is
    not operating as a vertical-slot regardless of geometry.

    Citation: NMFS-2023 §5.5.3.3 p.69 (vertical-slot pool dimensions and
    resting-habitat function); Larinier-2002 Ch.6 §1 (Denil principles,
    distinguishing vertical-slot pool-based design from continuous
    baffle channels); Hameed-2021 §3 (Wang et al. 2010): *"fish stayed
    most frequently in the region located just downstream from the
    slot."*
    """
    if pool.pocket_count >= 1:
        return True, f"pocket_count={pool.pocket_count} >= 1"
    return False, f"pocket_count={pool.pocket_count} = 0 (no resting habitat)"


def _criterion_tke_bounded(
    chamber: PoolDescriptor,
    thresholds: dict,
) -> tuple[bool, str]:
    """Chamber-aggregate TKE p95 below the species tolerance bound.
    Larinier-2002 Ch.6 §1: *"baffles, in shapes of varying complexity,
    cause secondary helical currents to form which ensure an extremely
    efficient dissipation of energy in the flow."* The vertical-slot
    design class is the canonical efficient-energy-dissipation chamber;
    above the species TKE tolerance bound the chamber is no longer
    biologically operative as a vertical-slot (the energy dissipation has
    overwhelmed the biological design intent). Hameed-2021 §3 (Tarrade
    et al. 2008/2011, Chorda et al. 2010) flag turbulent kinetic energy
    as the primary biological-stress signal for vertical-slot CFD.

    Operational check: ``tke_p95 < TKE_BOUND_FACTOR × tke_tolerable_max``
    from the species thresholds. The 1.0 multiplier is engineering
    judgment (``_provisional``; sources.md Pending). When the species
    thresholds.json lacks a ``tke_tolerable_max`` rule (e.g., juveniles
    today), criterion is vacuously satisfied — the categorizer does not
    invent a TKE bound.

    Citation: Larinier-2002 Ch.6 §1 (energy-dissipation framing); Hameed-
    2021 §3 (Tarrade 2008/2011, Chorda 2010, TKE as primary CFD signal);
    species ``tke_tolerable_max`` value sourced separately per
    docs/sources.md (currently provisional for adult chinook; engineer-
    convention pending Smith-2005/2006).
    """
    bound = _resolve_tke_bound(thresholds)
    if bound is None:
        return True, "tke_tolerable_max not in thresholds (vacuous)"
    scaled = TKE_BOUND_FACTOR * bound
    if chamber.tke_p95 < scaled:
        return True, f"tke_p95={chamber.tke_p95:.3f} < {scaled:.3f}"
    return False, f"tke_p95={chamber.tke_p95:.3f} >= {scaled:.3f} (energy overflow)"


def _resolve_tke_bound(thresholds: dict) -> float | None:
    """Look up ``turbulence_thresholds.tke_tolerable_max.value`` in the
    species thresholds dict. Returns None when absent (juveniles use
    tke_disorienting_max; missing rule = criterion-vacuous).
    """
    if not isinstance(thresholds, dict):
        return None
    group = thresholds.get("turbulence_thresholds")
    if not isinstance(group, dict):
        return None
    rule = group.get("tke_tolerable_max")
    if not isinstance(rule, dict):
        return None
    val = rule.get("value")
    try:
        return float(val) if val is not None else None
    except (TypeError, ValueError):
        return None


# ── Subtype evaluators ──────────────────────────────────────────────────────


def _subtype_jet_position(
    per_pool: tuple[PoolDescriptor, ...],
    symmetry_is_symmetric: bool,
) -> tuple[str, str]:
    """Determine centerline_jet vs offset_jet.

    Primary path: when any pool has a detected jet
    (``jet_centerline_offset_m is not None``), use the mean absolute
    offset / pool_y_extent ratio across pools. ratio < OFFSET_THRESHOLD_RATIO
    → centerline; >= → offset.

    Fallback: when no pools have detected jets, use the y-axis mirror-
    residual signal — asymmetric flow (residual >= 0.10) implies the
    underlying jet is biased toward one wall (offset_jet); symmetric
    implies centered (centerline_jet). Hameed-2021 §3 (Li-2018 FP2 vs
    FP1/FP3) supports the binding of jet-position to y-axis flow
    symmetry.

    Returns (subtype_label, rationale_fragment). ``subtype_label`` is one
    of ``"centerline_jet"`` or ``"offset_jet"``.
    """
    offsets_with_extent: list[tuple[float, float]] = []
    for p in per_pool:
        if p.jet_centerline_offset_m is None or p.pool_y_extent_m <= 0:
            continue
        offsets_with_extent.append(
            (abs(p.jet_centerline_offset_m), p.pool_y_extent_m)
        )
    if offsets_with_extent:
        ratios = [o / y for o, y in offsets_with_extent]
        mean_ratio = sum(ratios) / len(ratios)
        if mean_ratio < OFFSET_THRESHOLD_RATIO:
            return (
                "centerline_jet",
                f"mean |offset|/y_extent={mean_ratio:.3f} < {OFFSET_THRESHOLD_RATIO}",
            )
        return (
            "offset_jet",
            f"mean |offset|/y_extent={mean_ratio:.3f} >= {OFFSET_THRESHOLD_RATIO}",
        )
    # Fallback: no per-pool jet detected; defer to symmetry signal.
    if symmetry_is_symmetric:
        return (
            "centerline_jet",
            "no per-pool jet detected; y-axis symmetric → centered jet",
        )
    return (
        "offset_jet",
        "no per-pool jet detected; y-axis asymmetric → biased jet",
    )


# ── Top-level categorizer ───────────────────────────────────────────────────


def categorize_chamber(
    descriptors: ChamberDescriptors,
    user_parameters: dict,
    thresholds: dict,
) -> ChamberCategory:
    """Map ChamberDescriptors → ChamberCategory deterministically.

    Decision tree:
      1. Parent gate — evaluate four criteria across all pools +
         chamber-aggregate:
           - dominant_jet_per_pool (per pool)
           - jet_within_chamber (per pool; vacuous when no jet)
           - pocket_per_pool (per pool)
           - tke_bounded (chamber-aggregate)
         All-must-match → parent category = "vertical_slot_fishway".
         Else → "custom_chamber", subtype=None, unmatched_criteria names
         which gate failed.
      2. When parent matched, determine subtype on two axes:
           - jet position: centerline_jet vs offset_jet
             (mean |offset|/y_extent vs OFFSET_THRESHOLD_RATIO; symmetry
             fallback when no detected jets)
           - flow symmetry: symmetric vs asymmetric
             (SymmetryReport.is_symmetric)
         Subtype label = ``"<position>_<symmetry>"`` (e.g.,
         ``"centerline_jet_symmetric"``).
      3. Confidence = high/medium/low/uncertain bands per
         ``CONFIDENCE_*_CUTOFF`` over the fraction of evaluated criteria
         that matched cleanly.
    """
    per_pool = descriptors.per_pool
    chamber = descriptors.chamber_aggregate
    symmetry = descriptors.symmetry

    matched: list[str] = []
    unmatched: list[str] = []
    rationale_parts: list[str] = []

    # ── Parent gate: per-pool criteria ────────────────────────────────────
    per_pool_evals = {
        "dominant_jet_per_pool": [],
        "jet_within_chamber": [],
        "pocket_per_pool": [],
    }
    for i, pool in enumerate(per_pool):
        ok_jet, note_jet = _criterion_dominant_jet_per_pool(pool)
        per_pool_evals["dominant_jet_per_pool"].append((ok_jet, i, note_jet))
        ok_within, note_within = _criterion_jet_within_chamber(pool)
        per_pool_evals["jet_within_chamber"].append(
            (ok_within, i, note_within)
        )
        ok_pocket, note_pocket = _criterion_pocket_per_pool(pool)
        per_pool_evals["pocket_per_pool"].append(
            (ok_pocket, i, note_pocket)
        )

    # ── Parent gate: chamber-aggregate criteria ───────────────────────────
    ok_tke, note_tke = _criterion_tke_bounded(chamber, thresholds)

    # Aggregate per-pool results: criterion "matches" only if ALL pools
    # pass it (one weak pool drops the chamber to custom_chamber).
    def _all_pools_pass(key: str) -> tuple[bool, list[str]]:
        results = per_pool_evals[key]
        ok_all = all(r[0] for r in results)
        notes = [f"pool {idx}: {note}" for ok, idx, note in results]
        return ok_all, notes

    parent_criteria_results: list[tuple[str, bool, str]] = []
    for key in ("dominant_jet_per_pool", "jet_within_chamber",
                "pocket_per_pool"):
        ok, notes = _all_pools_pass(key)
        joined = "; ".join(notes) if notes else "(no pools)"
        parent_criteria_results.append((key, ok, joined))
    parent_criteria_results.append(("tke_bounded", ok_tke, note_tke))

    parent_match = all(ok for _, ok, _ in parent_criteria_results)

    if not parent_match:
        for name, ok, note in parent_criteria_results:
            (matched if ok else unmatched).append(name)
            rationale_parts.append(f"{name}: {note}")
        category = "custom_chamber"
        subtype = None
        rationale = (
            "Classified as custom_chamber — one or more vertical_slot_fishway "
            "parent-category criteria did not match. "
            + " | ".join(rationale_parts)
        )
        confidence = _confidence_band(
            len(matched), len(matched) + len(unmatched)
        )
        return ChamberCategory(
            category=category,
            subtype=subtype,
            confidence=confidence,
            matched_criteria=tuple(matched),
            unmatched_criteria=tuple(unmatched),
            rationale=rationale,
        )

    # All parent criteria matched.
    for name, ok, note in parent_criteria_results:
        matched.append(name)
        rationale_parts.append(f"{name} ✓ ({note})")

    # ── Subtype determination ─────────────────────────────────────────────
    jet_position_label, jet_position_note = _subtype_jet_position(
        per_pool, symmetry.is_symmetric,
    )
    symmetry_label = "symmetric" if symmetry.is_symmetric else "asymmetric"
    subtype = f"{jet_position_label}_{symmetry_label}"

    matched.append(f"jet_position={jet_position_label}")
    matched.append(f"flow_symmetry={symmetry_label}")
    rationale_parts.append(f"jet_position: {jet_position_note}")
    rationale_parts.append(
        f"flow_symmetry: y-axis mirror residual={symmetry.y_axis_mirror_residual:.3f} "
        f"(threshold 0.10) → {symmetry_label}"
    )

    rationale = (
        f"Classified as vertical_slot_fishway with {subtype} subtype. "
        + " | ".join(rationale_parts)
    )
    confidence = _confidence_band(
        len(matched), len(matched) + len(unmatched)
    )
    return ChamberCategory(
        category="vertical_slot_fishway",
        subtype=subtype,
        confidence=confidence,
        matched_criteria=tuple(matched),
        unmatched_criteria=tuple(unmatched),
        rationale=rationale,
    )


def _confidence_band(n_matched: int, n_total: int) -> str:
    """Map matched/total fraction to confidence label.

    Bands tuned at subtask 45 audit (audit_note §confidence-bands):
      high   ≥ 0.75
      medium ∈ [0.50, 0.75)
      low    ∈ [0.25, 0.50)
      uncertain < 0.25
    """
    if n_total <= 0:
        return "uncertain"
    frac = n_matched / n_total
    if frac >= CONFIDENCE_HIGH_CUTOFF:
        return "high"
    if frac >= CONFIDENCE_MEDIUM_CUTOFF:
        return "medium"
    if frac >= CONFIDENCE_LOW_CUTOFF:
        return "low"
    return "uncertain"
