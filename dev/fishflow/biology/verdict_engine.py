"""verdict_engine.py — Deterministic verdict computation for fish-passage assessment.

This module replaces the LLM's arithmetic role in the Biology agent. Given:
  - extracted CFD metrics (deterministic, from fishflow.metrics.extractor)
  - species + life-stage thresholds (deterministic, from knowledge/species/.../thresholds.json)
  - simulation fidelity hint (a constant for now)

it produces:
  - drivers: per-threshold {status, value, margin_pct, source, ...}
  - verdict: enum from worst driver status (no LLM override possible)
  - confidence: rubric-based (proximity, source confidence, sim fidelity)
  - screening_only: True iff confidence ≤ 0.7
  - unassessed_thresholds: thresholds whose metric isn't computed yet

The LLM's narrowed role (in fishflow.agents.biology) is to interpret these
deterministic facts: write recommendations, summary, limitations, and
spatial location hints. The LLM cannot author or override numeric drivers
or the verdict itself.

Phase A (2026-05-05): rules now select richer per-field statistics — `p95`,
`p99`, or `vfat:<value>` (volume fraction above threshold) — instead of being
restricted to `max` / `mean`. Drivers carry an optional spatial summary
(centroid + connected-cluster size of the elevated zone) for non-max stats.

Why this exists:
  Past failure modes from LLM-driven verdict logic — margin_pct sign errors,
  hydraulic-relationship inversions in recommendations, lead-number
  contradictions, verdict-rule violations (LLM rationalizing a `failed`
  driver into `fish_friendly`) — were architecture problems, not prompt
  problems. Each was an attempt to coerce probabilistic LLM output into
  deterministic behavior. The fix is to do deterministic things in code.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any

from fishflow.metrics.extractor import volume_fraction_above


# ── Threshold-to-metric rule table ────────────────────────────────────────────
# Each rule says: "look up THIS threshold; compare against THIS metric stat;
# fail if the value crosses the threshold in THIS direction."
#
# Adding a new threshold to thresholds.json without adding a rule here means
# it won't be scored — by design. We surface the omission in `unassessed_thresholds`
# rather than letting the LLM improvise.
#
# `metric_stat` accepts:
#   - "max", "mean"        — read FieldStats.max / .mean (legacy behavior)
#   - "p95", "p99"         — read FieldStats.p95 / .p99 (Phase A)
#   - "vfat:<numeric>"     — fraction of cells whose value > <numeric>; the
#                            rule's "value" becomes that fraction; status is
#                            decided by `vfat_max_fraction` rather than the
#                            threshold's `value` field.

@dataclass(frozen=True)
class ThresholdRule:
    threshold_group: str        # e.g. "velocity_thresholds_mps"
    threshold_name: str         # e.g. "burst_swim_max"
    check_category: str         # e.g. "velocity" — for grouping in the report
    metric_field: str           # e.g. "velocity_magnitude" — key in metrics dict
    metric_stat: str            # "max" | "mean" | "p95" | "p99" | "vfat:<value>"
    direction: str              # "upper" (failed if value > threshold) or "lower"
    location_hint: str          # default location text; LLM may refine
    vfat_max_fraction: float = 0.10  # only used when metric_stat starts with "vfat:"
    # Subtask 08 — when set, the rule scores against
    # `metrics["zones"][zone_name][metric_field]` instead of the whole-domain
    # field stats. Used for adult rules that have spatially-conflicting
    # constraints (entrance must be high-velocity, pool body must be
    # low-velocity — same metric, opposite signs, different regions). When
    # the active mesh's zones.json doesn't declare the named zone, the rule
    # surfaces in `unassessed_thresholds` rather than falling back to
    # whole-domain (which would be biologically misleading).
    zone_name: str | None = None


RULES: tuple[ThresholdRule, ...] = (
    # Velocity thresholds — peak velocity comparisons
    ThresholdRule("velocity_thresholds_mps", "burst_swim_max",
                  "velocity", "velocity_magnitude", "max", "upper",
                  "Peak velocity in domain"),
    # Engineering target: not single cells but a robust "essentially everywhere not exceeded"
    ThresholdRule("velocity_thresholds_mps", "design_max_in_slot",
                  "velocity", "velocity_magnitude", "p99", "upper",
                  "Slot region (99th-percentile velocity)"),
    # Sustained behavior — single-cell outliers shouldn't fail this
    ThresholdRule("velocity_thresholds_mps", "sustained_swim_max",
                  "velocity", "velocity_magnitude", "p95", "upper",
                  "Sustained velocity (95th-percentile of |U|)"),
    # Sustained-flow region for adults (fatigue at Ucrit over ~10 min)
    ThresholdRule("velocity_thresholds_mps", "critical_swim_speed_ucrit",
                  "velocity", "velocity_magnitude", "p99", "upper",
                  "Sustained-flow region (99th-percentile velocity vs U_crit)"),
    # Pool-resting check (subtask 28 / Z2): consumes `metrics.pockets`
    # (the strong-resting lasso output from subtask 27 / Z1) and compares
    # the detected pocket count against `user_parameters.pool_count`. The
    # threshold name is intentionally `pocket_count_minimum` (not the
    # legacy `design_max_in_pool` velocity check) — the rule shape is now
    # a count check, not a velocity check, and the name should describe
    # what's measured. The threshold's `metric_field` / `metric_stat`
    # fields are unused by the `pocket_count` dispatch; left as
    # placeholders for the audit trail.
    ThresholdRule("velocity_thresholds_mps", "pocket_count_minimum",
                  "pocket_count", "pockets", "count", "lower",
                  "Detected resting-pocket count vs declared pool_count"),
    # Outlet-attraction check (subtask 29 / Z3): consumes
    # `metrics.patches.<patch>.velocity_magnitude.mean` AND
    # `metrics.patches.<patch>.velocity_magnitude.attraction_width_m` from the
    # patch extractor. Replaces the prior `attraction_flow_min` feature_predicate
    # (subtask 19b → 28) which routed to UNASSESSED at Q below the jet seed
    # (1.0 m/s for adult chinook), producing biologically misleading
    # FISH_FRIENDLY verdicts at low discharge. The patch-aggregate rule always
    # has cell V values to compare so the verdict is biology-faithful at all
    # Q. The threshold's `metric_field` / `metric_stat` are unused by the
    # `patch_attraction` dispatch; left as placeholders for the audit trail.
    ThresholdRule("velocity_thresholds_mps", "outlet_attraction",
                  "attraction_flow", "patches", "mean+width", "lower",
                  "Outlet patch (mean velocity AND attraction-band width)"),
    # Turbulence — use 95th percentile so single-cell shear-layer spikes don't drive verdict
    ThresholdRule("turbulence_thresholds", "tke_disorienting_max",
                  "turbulence", "turbulent_kinetic_energy", "p95", "upper",
                  "TKE 95th percentile (sustained-exposure proxy)"),
    ThresholdRule("turbulence_thresholds", "tke_tolerable_max",
                  "turbulence", "turbulent_kinetic_energy", "p95", "upper",
                  "TKE 95th percentile (sustained-exposure proxy)"),
    # Vorticity is volumetric: a single-cell spike at a baffle leading edge isn't biologically
    # meaningful, but a 15% volume of disorienting vorticity is. Allow up to 10% above threshold.
    ThresholdRule("turbulence_thresholds", "vorticity_threshold_per_s",
                  "turbulence", "vorticity_magnitude", "vfat:5.0", "upper",
                  "Volume fraction above vorticity threshold (disorienting region)",
                  vfat_max_fraction=0.10),
    # eddy_size_problematic_m removed 2026-05-08 — superseded by the
    # converge-and-detect pipeline (pocket / jet detection drives passage
    # verdicts now). The engine still detects problematic_eddy features
    # (extractor.py:_collect_features) for diagnostic purposes; the rule
    # entry is gone so no driver fires from eddy count.
)


# ── Driver scoring ────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Driver:
    check: str
    metric: str
    value: float
    units: str
    threshold_name: str
    threshold_value: float
    threshold_source: str
    status: str           # "passed" | "marginal" | "failed"
    margin_pct: float
    location_hint: str
    source_confidence: str  # "high" | "medium" | "low-medium" | "low"
    # Phase A — spatial summary of the elevated zone (cells above field's p95).
    # Populated only for drivers whose stat is p95 / p99 / vfat — the spatial
    # info is inherently about a "where is the high-value region" question, which
    # max- and mean-stat drivers don't pose.
    spatial_centroid_xy: tuple[float, float] | None = None
    spatial_cluster_n_cells: int | None = None
    # Subtask 08 — name of the zone this driver was scored against, or None
    # for whole-domain rules. Surfaced in the audit trail so a reader can
    # tell at a glance which region a verdict came from.
    zone_name: str | None = None
    # Subtask 19b — the threshold's rule_kind, when set. ``"feature_predicate"``
    # for the new feature-detection rules; None for legacy
    # metric_threshold rules. Used by the shadow-verdict engine to route
    # feature_predicate drivers to scaling_unreliable (the feature SET may
    # change non-linearly under linear-Q scaling — see subtask 19a Final
    # report concern #3).
    rule_kind: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def _parse_vfat_threshold(stat: str) -> float:
    """Parse the numeric threshold out of a 'vfat:<value>' stat string."""
    if not stat.startswith("vfat:"):
        raise ValueError(f"Not a vfat stat: {stat!r}")
    return float(stat.split(":", 1)[1])


# Subtask 50 (2026-05-14): generic asterisk note appended to a driver's
# location_hint when its threshold block carries ``_provisional: true``.
# Distinct from the width-specific note baked into ``_evaluate_patch_attraction``
# (subtask 41) — patch_attraction's wording stays specific because it names
# the width side of a two-condition rule. The dispatchers below
# (_score_legacy / _score_vfat / _evaluate_pocket_count / _evaluate_feature_predicate)
# use this generic note for single-criterion rules where there's nothing to
# name beyond "the threshold itself."
_PROVISIONAL_ASTERISK_NOTE = (
    " (*threshold provisional, pending source review)"
)


def _maybe_append_provisional_note(
    location_hint: str, threshold_obj: dict,
) -> str:
    """Append the generic provisional-asterisk note if ``_provisional`` is set.

    Single chokepoint so the wording stays consistent across dispatchers.
    Returns the location_hint unchanged when the flag is absent or falsy.
    """
    if bool(threshold_obj.get("_provisional")):
        return f"{location_hint}{_PROVISIONAL_ASTERISK_NOTE}"
    return location_hint


def _score_legacy(rule: ThresholdRule, threshold_obj: dict, metric_value: float,
                  units: str, source: str, confidence: str,
                  metric_label: str) -> Driver:
    """Score a max/mean/p95/p99-style driver against a fixed threshold value."""
    threshold_value = float(threshold_obj["value"])

    if rule.direction == "upper":
        if metric_value > threshold_value:
            status = "failed"
            margin_pct = (threshold_value - metric_value) / threshold_value * 100.0
        else:
            margin_pct = (threshold_value - metric_value) / threshold_value * 100.0
            status = "marginal" if margin_pct < 20.0 else "passed"
    elif rule.direction == "lower":
        if metric_value < threshold_value:
            status = "failed"
            margin_pct = (metric_value - threshold_value) / threshold_value * 100.0
        else:
            margin_pct = (metric_value - threshold_value) / threshold_value * 100.0
            status = "marginal" if margin_pct < 20.0 else "passed"
    else:
        raise ValueError(f"Unknown direction: {rule.direction!r}")

    return Driver(
        check=rule.check_category,
        metric=metric_label,
        value=round(metric_value, 6),
        units=units,
        threshold_name=rule.threshold_name,
        threshold_value=threshold_value,
        threshold_source=source,
        status=status,
        margin_pct=round(margin_pct, 2),
        location_hint=_maybe_append_provisional_note(
            rule.location_hint, threshold_obj
        ),
        source_confidence=confidence,
    )


def _score_vfat(rule: ThresholdRule, threshold_obj: dict, fraction: float,
                source: str, confidence: str) -> Driver:
    """Score a vfat-style driver: status from fraction vs vfat_max_fraction."""
    threshold_value = float(threshold_obj["value"])  # the numeric the field is compared to
    max_frac = rule.vfat_max_fraction
    # Direction is always "upper" for vfat (above-fraction is bad)
    if fraction > max_frac:
        status = "failed"
        margin_pct = (max_frac - fraction) / max_frac * 100.0 if max_frac > 0 else -100.0
    else:
        margin_pct = (max_frac - fraction) / max_frac * 100.0 if max_frac > 0 else 100.0
        status = "marginal" if margin_pct < 20.0 else "passed"

    return Driver(
        check=rule.check_category,
        metric=f"{rule.metric_field}_vfat_above_{threshold_value}",
        value=round(fraction, 6),
        units="fraction",
        threshold_name=rule.threshold_name,
        threshold_value=threshold_value,
        threshold_source=source,
        status=status,
        margin_pct=round(margin_pct, 2),
        location_hint=_maybe_append_provisional_note(
            rule.location_hint, threshold_obj
        ),
        source_confidence=confidence,
    )


# ── Subtask 28: pocket_count rule dispatch ───────────────────────────────────

def _evaluate_pocket_count(
    rule: ThresholdRule,
    threshold_obj: dict,
    metrics: dict,
    user_parameters: dict | None,
) -> tuple[Driver | None, str | None]:
    """Score a `rule_kind: pocket_count` rule against `metrics.pockets`.

    Subtask 28 (Z2 of converge-and-detect). The rule asks whether the
    detected resting-pocket count meets the threshold, where the threshold
    value is sourced from a `user_parameters` key declared in
    `threshold_obj.value_source` (e.g. ``"user_parameters.pool_count"`` →
    one resting pocket per declared ladder pool). Comparator defaults to
    ``>=``; the rule fails when fewer pockets are detected than required.

    Returns ``(driver, error_message)``. Error is non-None when:
      * value_source is malformed or missing
      * the named user_parameters key isn't present (typical missed-input
        path — surfaces in unassessed_thresholds rather than scoring against
        a sentinel)
    """
    value_source = threshold_obj.get("value_source")
    comparator = threshold_obj.get("comparator", ">=")
    source = threshold_obj.get("source", "unknown")
    confidence = threshold_obj.get("confidence", "medium")

    if not isinstance(value_source, str) or "." not in value_source:
        return None, (
            f"{rule.threshold_name} not assessed — pocket_count rule needs "
            "a `value_source` like 'user_parameters.pool_count'"
        )
    namespace, _, key = value_source.partition(".")
    if namespace != "user_parameters":
        return None, (
            f"{rule.threshold_name} not assessed — value_source namespace "
            f"{namespace!r} unsupported (only 'user_parameters' for now)"
        )
    if not isinstance(user_parameters, dict) or key not in user_parameters:
        return None, (
            f"{rule.threshold_name} not assessed — required "
            f"`{value_source}` not supplied to compute_verdict "
            "(input.json must declare it)"
        )

    try:
        threshold_value = float(int(user_parameters[key]))
    except (TypeError, ValueError):
        return None, (
            f"{rule.threshold_name} not assessed — `{value_source}` "
            f"value {user_parameters[key]!r} is not an integer"
        )

    pockets = metrics.get("pockets")
    if pockets is None:
        return None, (
            f"{rule.threshold_name} not assessed — `metrics.pockets` not "
            "produced by the extractor (thresholds + user_parameters must "
            "be passed to extract_metrics for pocket detection)"
        )
    # Subtask 51 (2026-05-14): the detector emits both tiers (strong + broader)
    # into metrics.pockets. The verdict scores against the broader tier
    # (biology audit 1a: anchored to Bell-1991 §34 p.34.4 + NMFS-2023
    # §5.9.2.3.3 — both codify V ≤ 1.0 × pocket-velocity-ceiling, not a
    # tighter 0.5× sub-criterion). The strong tier is diagnostic-only and
    # surfaces in the report table alongside.
    #
    # Filter:
    #   - tier == target_tier           (default "broader" per audit 1a)
    #   - validity == "valid"           (exclude too_small, too_uniform)
    #
    # Both `tier` and `validity` are required fields on the pocket dict;
    # the extractor always populates them. There is no defaulting — this
    # is the post-subtask-51 contract.
    target_tier = threshold_obj.get("filter_params", {}).get(
        "verdict_target_tier", "broader"
    )
    scored = [
        p for p in pockets
        if p["tier"] == target_tier and p["validity"] == "valid"
    ]
    observed = float(len(scored))

    # Score
    if comparator == ">=":
        if observed < threshold_value:
            status = "failed"
            margin_pct = (
                (observed - threshold_value) / max(threshold_value, 1.0)
                * 100.0
            )
        else:
            margin_pct = (
                (observed - threshold_value) / max(threshold_value, 1.0)
                * 100.0
            )
            # Count is integer-valued — even hitting the threshold cleanly
            # is "passed", not "marginal" (no near-miss in the count check).
            status = "passed"
    elif comparator == "<=":
        if observed > threshold_value:
            status = "failed"
            margin_pct = (
                (threshold_value - observed) / max(threshold_value, 1.0)
                * 100.0
            )
        else:
            margin_pct = (
                (threshold_value - observed) / max(threshold_value, 1.0)
                * 100.0
            )
            status = "passed"
    else:
        return None, (
            f"{rule.threshold_name} not assessed — unrecognized comparator "
            f"{comparator!r} for pocket_count rule"
        )

    expected = int(threshold_value)
    detected = int(observed)
    # Subtask 51: surface the tier + validity-filter accounting so a reader
    # can tell which pockets entered the count and why others were excluded.
    n_total_target_tier = sum(
        1 for p in pockets if p["tier"] == target_tier
    )
    n_excluded = n_total_target_tier - detected
    excluded_note = (
        f"; {n_excluded} {target_tier}-tier pocket(s) excluded by validity filter"
        if n_excluded > 0 else ""
    )
    location_hint = (
        f"{detected} valid {target_tier}-tier resting pocket(s) detected "
        f"vs {expected} required ({value_source}){excluded_note}"
    )
    location_hint = _maybe_append_provisional_note(location_hint, threshold_obj)
    metric_label = f"pockets__count_vs_{key}"

    return Driver(
        check=rule.check_category,
        metric=metric_label,
        value=round(observed, 6),
        units="count",
        threshold_name=rule.threshold_name,
        threshold_value=threshold_value,
        threshold_source=source,
        status=status,
        margin_pct=round(margin_pct, 2),
        location_hint=location_hint,
        source_confidence=confidence,
        zone_name=None,
        rule_kind="pocket_count",
    ), None


# ── Subtask 29 (Z3): patch_attraction rule dispatch ──────────────────────────


def _evaluate_patch_attraction(
    rule: ThresholdRule,
    threshold_obj: dict,
    thresholds: dict,
    metrics: dict,
    user_parameters: dict | None,
) -> tuple["Driver | None", str | None]:
    """Score a ``rule_kind: patch_attraction`` rule against patch metrics.

    Two-condition pass:

    * mean velocity over the patch ≥ ``velocity_min_mps``
    * total attraction-band width ≥ ``width_min_fork_length_factor × fork_length_m``
      (subtask 53 — replaces the prior slot-width-relative threshold;
      fork_length resolved from ``thresholds.size_assumptions.fork_length_mm.typical``)

    The rule fails when either condition fails; the driver's location_hint
    names which criterion (or both) drove the failure.

    Returns ``(driver, error_message)``. Error is non-None when:
      * the patch isn't present in ``metrics.patches`` (extractor didn't run
        the patch pass — typical missed-input path)
      * fork_length isn't declared in ``thresholds.size_assumptions``
      * the rule's required fields are malformed

    Unlike the legacy feature_predicate rule, this evaluator NEVER routes
    to "no valid features → unassessed" on an at-Q-too-low input — the
    patch always carries cell V values, so a low Q produces a clean FAIL
    on both criteria.
    """
    patch_name = threshold_obj.get("patch_name")
    if not isinstance(patch_name, str) or not patch_name:
        return None, (
            f"{rule.threshold_name} not assessed — patch_attraction rule "
            "missing required `patch_name` field"
        )

    velocity_min_raw = threshold_obj.get("velocity_min_mps")
    width_factor_raw = threshold_obj.get("width_min_fork_length_factor")
    is_provisional = bool(threshold_obj.get("_provisional"))
    source = threshold_obj.get("source", "unknown")
    confidence = threshold_obj.get("confidence", "medium")

    try:
        velocity_min = float(velocity_min_raw)
    except (TypeError, ValueError):
        return None, (
            f"{rule.threshold_name} not assessed — `velocity_min_mps` "
            f"missing or not numeric (got {velocity_min_raw!r})"
        )
    try:
        width_factor = float(width_factor_raw) if width_factor_raw is not None else None
    except (TypeError, ValueError):
        width_factor = None
    if width_factor is None:
        return None, (
            f"{rule.threshold_name} not assessed — `width_min_fork_length_factor` "
            f"missing or not numeric (got {width_factor_raw!r})"
        )

    # Subtask 53 (2026-05-15): resolve fork_length from species size_assumptions.
    # The width threshold is now fork-length-relative (biology-anchored to
    # NMFS-2023 §5.2.2.6 chinook entrance minimums + Wang-2010 vena contracta);
    # supersedes the prior slot-width-relative formula. See thresholds.json
    # `source_note` for the literature-pass derivation.
    fork_length_mm = (
        thresholds.get("size_assumptions", {})
                  .get("fork_length_mm", {})
                  .get("typical")
    )
    if not fork_length_mm:
        return None, (
            f"{rule.threshold_name} not assessed — "
            "`size_assumptions.fork_length_mm.typical` not declared in "
            "thresholds.json (subtask 53: width threshold derives from "
            "species fork length)"
        )
    try:
        fork_length_m = float(fork_length_mm) / 1000.0
    except (TypeError, ValueError):
        return None, (
            f"{rule.threshold_name} not assessed — "
            f"`size_assumptions.fork_length_mm.typical` value "
            f"{fork_length_mm!r} is not numeric"
        )
    width_min = width_factor * fork_length_m

    # Resolve patch metrics.
    patches = metrics.get("patches")
    if not isinstance(patches, dict) or patch_name not in patches:
        return None, (
            f"{rule.threshold_name} not assessed — `metrics.patches[{patch_name!r}]` "
            "not produced by the extractor (thresholds must be passed to "
            "extract_metrics for patch-aware rules; ensure foamToVTK wrote "
            f"VTK/{patch_name}/ for this case)"
        )
    patch = patches[patch_name]

    # Subtask 41 (2026-05-13): read the extractor-derived jet scalar
    # rather than the patch-mean. ``attraction_velocity_mps`` is the
    # strongest detected band's p95 |U|; ``band_p95_velocities_mps`` is
    # the per-band breakdown (index-aligned with ``band_widths_m``)
    # surfaced for transparency in the driver's location_hint.
    observed_velocity = patch.get("attraction_velocity_mps")
    if not isinstance(observed_velocity, (int, float)):
        return None, (
            f"{rule.threshold_name} not assessed — patch {patch_name!r} "
            "missing `attraction_velocity_mps` (band detector didn't run; "
            "check thresholds + extractor wiring)"
        )
    observed_velocity = float(observed_velocity)
    band_p95s = patch.get("band_p95_velocities_mps") or ()

    observed_width = patch.get("attraction_width_m")
    if not isinstance(observed_width, (int, float)):
        # Extractor didn't run the band detector — caller didn't pass
        # velocity_min_mps, or the patch field structure was unexpected.
        return None, (
            f"{rule.threshold_name} not assessed — patch {patch_name!r} "
            "missing `attraction_width_m` (band detector didn't run; check "
            "thresholds + extractor wiring)"
        )
    observed_width = float(observed_width)

    velocity_pass = observed_velocity >= velocity_min
    width_pass = observed_width >= width_min

    # Margin: report the binding (worst) criterion's margin so the verdict's
    # confidence rubric and the threshold-sensitivity call-out have a single
    # number to read. Margin is in % relative to its own threshold, with the
    # standard 0–20% marginal band.
    v_margin_pct = (
        (observed_velocity - velocity_min) / max(velocity_min, 1e-9) * 100.0
    )
    if width_min > 0:
        w_margin_pct = (
            (observed_width - width_min) / width_min * 100.0
        )
    else:
        # Pathological config (fork_length = 0 or width_factor = 0). Treat width as auto-passing
        # so the velocity check binds.
        w_margin_pct = 100.0
        width_pass = True

    if velocity_pass and width_pass:
        binding_margin = min(v_margin_pct, w_margin_pct)
        # Marginal band: passed-but-near-threshold (0–20% above).
        status = "marginal" if binding_margin < 20.0 else "passed"
    else:
        status = "failed"
        # Binding margin = the most-failed criterion (most negative).
        if not velocity_pass and not width_pass:
            binding_margin = min(v_margin_pct, w_margin_pct)
        elif not velocity_pass:
            binding_margin = v_margin_pct
        else:
            binding_margin = w_margin_pct

    failed_criteria = []
    if not velocity_pass:
        failed_criteria.append(
            f"strongest-band p95 V {observed_velocity:.3f} < "
            f"{velocity_min:.2f} m/s"
        )
    if not width_pass:
        failed_criteria.append(
            f"attraction width {observed_width:.3f} < "
            f"{width_min:.3f} m (= {width_factor:g} × fork_length {fork_length_m:.2f} m)"
        )
    if failed_criteria:
        location_hint = (
            f"Outlet patch {patch_name!r} fails: " + " AND ".join(failed_criteria)
        )
    else:
        location_hint = (
            f"Outlet patch {patch_name!r} passes: strongest-band p95 V "
            f"{observed_velocity:.3f} ≥ {velocity_min:.2f} m/s; "
            f"attraction width {observed_width:.3f} ≥ {width_min:.3f} m "
            f"({patch.get('n_attraction_bands') or 0} band(s))"
        )

    # Subtask 41: append per-band p95 diagnostic so asymmetric multi-jet
    # configs are visible at a glance (one strong + one weak masks a
    # symmetric "both strong" jet under a single scalar).
    if band_p95s:
        band_breakdown = ", ".join(f"{float(v):.2f}" for v in band_p95s)
        location_hint += (
            f" (band p95s: [{band_breakdown}] m/s; "
            f"strongest={observed_velocity:.2f})"
        )
    else:
        location_hint += " (no bands above velocity_min)"

    # Subtask 41: provisional-flag asterisk. When the threshold block sets
    # ``_provisional: true`` (currently the width side — see thresholds.json
    # source_note), append a marker so downstream readers know one of the
    # rule's anchors is pending source review.
    if is_provisional:
        location_hint += (
            " (*width threshold provisional, pending source review)"
        )

    metric_label = (
        f"patches.{patch_name}.attraction_velocity_mps"
        "+attraction_width_m"
    )

    return Driver(
        check=rule.check_category,
        metric=metric_label,
        value=round(observed_velocity, 6),
        units=str(threshold_obj.get("units", "m/s")),
        threshold_name=rule.threshold_name,
        threshold_value=velocity_min,
        threshold_source=source,
        status=status,
        margin_pct=round(binding_margin, 2),
        location_hint=location_hint,
        source_confidence=confidence,
        zone_name=None,
        rule_kind="patch_attraction",
    ), None


# ── Subtask 19b: feature_predicate rule dispatch ─────────────────────────────

def _evaluate_feature_predicate(
    rule: ThresholdRule, threshold_obj: dict, metrics: dict,
) -> tuple[Driver | None, str | None]:
    """Score a `rule_kind: feature_predicate` rule against detected features.

    Reads ``metrics["features"]`` (populated by ``extract_metrics`` when
    thresholds + user_parameters are supplied) and selects features matching
    ``threshold_obj.feature_type`` AND overlapping ``threshold_obj.zone``.
    Filters to ``validity == "valid"``. Then aggregates per the rule's
    aggregation policy:

      * ``aggregation: "union_mean"`` — concatenate all valid features' raw
        values; the rule's metric_stat is computed over the union. Was used
        by the legacy ``design_max_in_pool`` rule (retired in subtask 28,
        replaced by ``pocket_count_minimum``); kept for any future rule
        that needs union-of-features aggregation.

      * No aggregation field — default "max-over-features of metric_stat".
        Was used by the legacy ``attraction_flow_min`` rule (retired in
        subtask 29, replaced by ``patch_attraction`` / ``outlet_attraction``);
        kept for any future rule that needs max-over-features.

    Comparator:
      * ``>=`` (lower-bound rule): observed must be at least value
      * ``<=`` (upper-bound rule): observed must be at most value

    No-valid-features semantics: the rule **fails** decisively. For pockets,
    that's "no resting region exists in the pool body"; for jets, "no
    coherent attraction stream reaches the entrance". Both are correct
    not_fish_friendly verdicts. The driver's `value` is set to the
    observed-from-empty-set sentinel (∞ for upper-bound failures, 0 for
    lower-bound) so the comparator math produces a sensible margin_pct.

    Returns ``(driver, error_message)``. The error is non-None when the
    rule's required zone isn't declared (caller routes to unassessed_thresholds);
    in that case the driver is None.
    """
    feature_type = threshold_obj.get("feature_type")
    zone = threshold_obj.get("zone")
    metric_stat = threshold_obj.get("metric_stat", "mean")
    aggregation = threshold_obj.get("aggregation")  # may be None
    comparator = threshold_obj.get("comparator", ">=")
    threshold_value = float(threshold_obj["value"])
    units = threshold_obj.get("units", "")
    source = threshold_obj.get("source", "unknown")
    confidence = threshold_obj.get("confidence", "medium")

    if not feature_type or not zone:
        return None, (
            f"{rule.threshold_name} not assessed — rule_kind=feature_predicate "
            "missing feature_type or zone"
        )

    # Subtask 24: zone == "<whole>" means whole-domain detection — no zone
    # filter on features. Used by problematic_eddy detection where eddies
    # form throughout the mesh and the size filter (rather than the zone)
    # does the biological scoping (slot eddies are too small for adults; pool
    # recirculation eddies are in the problematic 0.50–0.85 m range).
    whole_domain = zone == "<whole>"

    # Verify the zone is declared in this run's metrics (mirror of subtask 08
    # zone-missing semantics) — except for <whole>, which is always valid.
    if not whole_domain:
        zones_in_metrics = metrics.get("zones") or {}
        if zone not in zones_in_metrics:
            return None, (
                f"{rule.threshold_name} not assessed — required zone "
                f"'{zone}' not declared in mesh's zones.json"
            )

    # Pull all detected features (extractor populates this when thresholds +
    # user_parameters are provided). When absent, surface as unassessed —
    # the same semantics the engine already uses for missing metrics.
    all_features = metrics.get("features")
    if all_features is None:
        return None, (
            f"{rule.threshold_name} not assessed — no features detected "
            "(extract_metrics needs thresholds + user_parameters; pipeline "
            "must thread these through)"
        )

    # Match feature_type AND zone overlap; partition by validity. With
    # zone == "<whole>", drop the overlap filter — every detected feature
    # of the matching feature_type counts (subtask 24 problematic_eddy).
    matching = [
        f for f in all_features
        if f.get("feature_type") == feature_type
        and (whole_domain or zone in (f.get("overlapping_zones") or ()))
    ]
    valid = [f for f in matching if f.get("validity") == "valid"]
    n_valid = len(valid)
    n_total = len(matching)

    # Subtask 24: count_valid aggregation has flipped semantics for the
    # "no valid features" case. For pockets / jets, "no valid feature" means
    # "no resting region exists" / "no coherent attraction stream" → fails
    # decisively. For problematic_eddy with count_valid + comparator=<= 0,
    # "no valid feature" means "no problematic-sized eddy detected" → PASSES
    # cleanly (count == 0 satisfies count <= 0). Handle count_valid first
    # so the standard "no-valid → fail" path doesn't fire.
    if aggregation == "count_valid":
        observed = float(n_valid)
        if comparator == "<=":
            if observed > threshold_value:
                status = "failed"
                margin_pct = (
                    (threshold_value - observed) / max(observed, 1.0) * 100.0
                )
            elif observed == threshold_value:
                # Exactly at the threshold (e.g., count==0 for value=0):
                # cleanly passing per the "no problematic eddies detected"
                # biology framing; report 100% margin to match downstream
                # confidence-rubric expectations of clearly-passing drivers.
                status = "passed"
                margin_pct = 100.0
            else:
                status = "passed"
                # margin_pct as "headroom relative to the count we'd need
                # to reach the threshold"; for value=0 the "any count ≥ 1
                # would fail" framing makes 100% the natural max-margin
                # value when n_valid is 0.
                margin_pct = 100.0
        elif comparator == ">=":
            if observed < threshold_value:
                status = "failed"
                margin_pct = (
                    (observed - threshold_value)
                    / max(threshold_value, 1.0) * 100.0
                )
            else:
                margin_pct = (
                    (observed - threshold_value)
                    / max(threshold_value, 1.0) * 100.0
                )
                status = "marginal" if margin_pct < 20.0 else "passed"
        else:
            return None, (
                f"{rule.threshold_name} not assessed — unrecognized "
                f"comparator {comparator!r} for count_valid aggregation"
            )
        location_hint = (
            f"{n_valid} valid {feature_type} feature(s) (size in range); "
            f"{n_total - n_valid} detected but failed size criterion"
            + (f" — {zone}" if not whole_domain else " (whole-domain)")
        )
        location_hint = _maybe_append_provisional_note(location_hint, threshold_obj)
        metric_label = f"{feature_type}__{zone}__count_valid"
        return Driver(
            check=rule.check_category,
            metric=metric_label,
            value=round(observed, 6),
            units=units,
            threshold_name=rule.threshold_name,
            threshold_value=threshold_value,
            threshold_source=source,
            status=status,
            margin_pct=round(margin_pct, 2),
            location_hint=location_hint,
            source_confidence=confidence,
            zone_name=None if whole_domain else zone,
            rule_kind="feature_predicate",
        ), None

    # No valid features → rule fails decisively. Set observed to the worst
    # value relative to the comparator so margin_pct math reads sensibly.
    if not valid:
        if comparator == ">=":
            observed = 0.0   # nothing met the seed → effectively V=0
        else:                # "<="
            # No valid pockets means no resting region; observed pegged at
            # +inf would make margin_pct unbounded. Use the threshold itself
            # × 10 as a recognizable "decisively over" sentinel.
            observed = threshold_value * 10.0

        # Status: failed; margin_pct vs threshold_value (signed by direction)
        if comparator == ">=":
            margin_pct = (observed - threshold_value) / threshold_value * 100.0
        else:
            margin_pct = (threshold_value - observed) / threshold_value * 100.0
        status = "failed"
        location_hint = (
            f"{n_total} {feature_type}(s) detected in {zone}; 0 met the size "
            "criterion (no valid features → rule fails decisively)"
        )
        location_hint = _maybe_append_provisional_note(location_hint, threshold_obj)
        metric_label = f"{feature_type}__{zone}__no_valid_features"
        return Driver(
            check=rule.check_category,
            metric=metric_label,
            value=round(observed, 6),
            units=units,
            threshold_name=rule.threshold_name,
            threshold_value=threshold_value,
            threshold_source=source,
            status=status,
            margin_pct=round(margin_pct, 2),
            location_hint=location_hint,
            source_confidence=confidence,
            zone_name=zone,
            rule_kind="feature_predicate",
        ), None

    # Aggregate
    if aggregation == "union_mean":
        # Concatenate raw values from every valid feature; recompute metric_stat
        all_values = []
        for f in valid:
            vs = f.get("values") or ()
            all_values.extend(vs)
        if not all_values:
            return None, (
                f"{rule.threshold_name} not assessed — valid features have "
                "no per-cell values (Feature.values was stripped before "
                "engine evaluation; reach the engine before serialization)"
            )
        observed = _aggregate_values(all_values, metric_stat)
        agg_label = f"union_{metric_stat}"
    else:
        # Default: max-over-features of the per-feature stat (e.g. "any
        # single jet whose p95 ≥ velocity_min"). Use min for `<=` rules so
        # the worst valid feature decides — but in practice the rules with
        # no aggregation field are all `>=` (jet) and use max.
        per_feature_stat_values = [float(f[metric_stat]) for f in valid
                                    if metric_stat in f]
        if not per_feature_stat_values:
            return None, (
                f"{rule.threshold_name} not assessed — valid features lack "
                f"the requested stat '{metric_stat}'"
            )
        if comparator == ">=":
            observed = max(per_feature_stat_values)
            agg_label = f"max_{metric_stat}"
        else:
            observed = min(per_feature_stat_values)
            agg_label = f"min_{metric_stat}"

    # Score
    if comparator == ">=":
        if observed < threshold_value:
            status = "failed"
            margin_pct = (observed - threshold_value) / threshold_value * 100.0
        else:
            margin_pct = (observed - threshold_value) / threshold_value * 100.0
            status = "marginal" if margin_pct < 20.0 else "passed"
    elif comparator == "<=":
        if observed > threshold_value:
            status = "failed"
            margin_pct = (threshold_value - observed) / threshold_value * 100.0
        else:
            margin_pct = (threshold_value - observed) / threshold_value * 100.0
            status = "marginal" if margin_pct < 20.0 else "passed"
    else:
        return None, (
            f"{rule.threshold_name} not assessed — unrecognized "
            f"comparator {comparator!r}"
        )

    location_hint = (
        f"{n_valid}/{n_total} valid {feature_type}(s) in {zone} "
        f"(aggregation: {aggregation or f'max over {metric_stat}'})"
    )
    location_hint = _maybe_append_provisional_note(location_hint, threshold_obj)
    metric_label = f"{feature_type}__{zone}__{agg_label}"

    return Driver(
        check=rule.check_category,
        metric=metric_label,
        value=round(float(observed), 6),
        units=units,
        threshold_name=rule.threshold_name,
        threshold_value=threshold_value,
        threshold_source=source,
        status=status,
        margin_pct=round(margin_pct, 2),
        location_hint=location_hint,
        source_confidence=confidence,
        zone_name=zone,
        rule_kind="feature_predicate",
    ), None


def _aggregate_values(values, stat: str) -> float:
    """Compute mean / max / pXX over a flat list of values."""
    import numpy as _np
    arr = _np.asarray(values, dtype=float)
    if arr.size == 0:
        return 0.0
    if stat == "mean":
        return float(arr.mean())
    if stat == "max":
        return float(arr.max())
    if stat == "min":
        return float(arr.min())
    if stat in ("p50", "p90", "p95", "p99"):
        q = float(stat[1:])
        return float(_np.percentile(arr, q))
    raise ValueError(f"Unsupported aggregation stat: {stat!r}")


# Kept for backward compatibility with existing tests that import _score_driver
def _score_driver(rule: ThresholdRule, threshold_obj: dict, metric_value: float) -> Driver:
    """Compute status + margin_pct for one threshold/metric pair (legacy entry).

    Status convention:
      - failed: value crosses threshold in the bad direction
      - marginal: value within 20% of threshold on the safe side
      - passed: value safely on the safe side
    margin_pct convention:
      - passed → positive (safety margin)
      - failed → negative (excess in bad direction)
      - marginal → positive small number (proximity)
    """
    units = threshold_obj.get("units", "")
    source = threshold_obj.get("source", "unknown")
    confidence = threshold_obj.get("confidence", "medium")
    return _score_legacy(
        rule, threshold_obj, metric_value, units, source, confidence,
        metric_label=f"{rule.metric_field}_{rule.metric_stat}",
    )


# ── Verdict + confidence ──────────────────────────────────────────────────────

_STATUS_SEVERITY = {"passed": 0, "marginal": 1, "failed": 2}
_SEVERITY_TO_VERDICT = {0: "fish_friendly", 1: "marginal", 2: "not_fish_friendly"}
_CONFIDENCE_LEVEL = {"high": 1.0, "medium": 0.7, "low-medium": 0.5, "low": 0.3}


def _verdict_from_drivers(drivers: list[Driver]) -> str:
    if not drivers:
        return "marginal"  # no comparable thresholds — can't say either way
    worst = max(_STATUS_SEVERITY[d.status] for d in drivers)
    return _SEVERITY_TO_VERDICT[worst]


def _proximity_factor(drivers: list[Driver]) -> float:
    """Smallest |margin| among drivers determines threshold proximity factor.

    Maps from gap-percentage to confidence cap:
      - >50% gap (robust on either side)  → 1.0
      - 20–50% gap (clear)                 → 0.8
      - <20% gap (tight)                   → 0.5
      - failed (negative margin)           → 0.3
    """
    if not drivers:
        return 0.3
    if any(d.status == "failed" for d in drivers):
        return 0.3
    smallest_gap = min(d.margin_pct for d in drivers)
    if smallest_gap > 50.0:
        return 1.0
    if smallest_gap >= 20.0:
        return 0.8
    return 0.5


def _source_factor(deciding_drivers: list[Driver]) -> float:
    if not deciding_drivers:
        return 0.7
    levels = [_CONFIDENCE_LEVEL.get(d.source_confidence, 0.5) for d in deciding_drivers]
    return sum(levels) / len(levels)


def _deciding_drivers(drivers: list[Driver]) -> list[Driver]:
    if not drivers:
        return []
    worst = max(_STATUS_SEVERITY[d.status] for d in drivers)
    return [d for d in drivers if _STATUS_SEVERITY[d.status] == worst]


def _compute_confidence(
    drivers: list[Driver], sim_fidelity: float,
    scaffold_state: bool = False,
) -> float:
    """Compute verdict confidence as min over (proximity, sim_fidelity, source,
    optional scaffold cap).

    Multi-species scaffold (2026-05-15): when the loaded thresholds.json carries
    `_scaffold_state: true` (non-chinook species with placeholder / minimally-
    sourced rule values), cap the confidence at 0.5 to flag that the verdict is
    screening-only-with-known-data-gaps. Chinook bypasses this cap since its
    thresholds are individually audited.
    """
    proximity = _proximity_factor(drivers)
    factors = [proximity, sim_fidelity]
    if proximity < 1.0:
        deciding = _deciding_drivers(drivers)
        factors.append(_source_factor(deciding))
    if scaffold_state:
        factors.append(0.5)
    return round(min(factors), 3)


# ── Public entry point ────────────────────────────────────────────────────────

@dataclass(frozen=True)
class DeterministicVerdict:
    verdict: str
    confidence: float
    screening_only: bool
    drivers: list[Driver]
    unassessed_thresholds: list[str]
    sim_fidelity: float

    def to_dict(self) -> dict:
        return {
            "verdict": self.verdict,
            "confidence": self.confidence,
            "screening_only": self.screening_only,
            "drivers": [d.to_dict() for d in self.drivers],
            "unassessed_thresholds": self.unassessed_thresholds,
            "sim_fidelity": self.sim_fidelity,
        }


def _get_field_obj(metrics: dict, field: str) -> dict | None:
    fobj = metrics.get(field)
    if not isinstance(fobj, dict):
        return None
    return fobj


def _resolve_field_source(
    metrics: dict, rule: ThresholdRule
) -> tuple[dict | None, str | None]:
    """Pick the dict the rule's field stats live in.

    Returns ``(source_dict, error_message)``. When the rule has no
    ``zone_name`` the source is ``metrics`` itself (whole-domain). When the
    rule names a zone, we look it up under ``metrics["zones"][zone_name]``.
    A zone-scoped rule whose zone is missing returns
    ``(None, "<msg>")`` so ``compute_verdict`` can surface a precise
    unassessed-threshold entry — silently falling back to whole-domain
    would defeat the point of zone scoping (see subtask 08).
    """
    if rule.zone_name is None:
        return metrics, None
    zones = metrics.get("zones")
    if not isinstance(zones, dict) or rule.zone_name not in zones:
        return None, (
            f"{rule.threshold_name} not assessed — required zone "
            f"'{rule.zone_name}' not declared in mesh's zones.json"
        )
    zone_obj = zones[rule.zone_name]
    if not isinstance(zone_obj, dict):
        return None, (
            f"{rule.threshold_name} not assessed — zone '{rule.zone_name}' "
            "in metrics has unexpected shape"
        )
    return zone_obj, None


def _resolve_metric(metrics: dict, raw_values: dict | None,
                    rule: ThresholdRule) -> tuple[float | None, str, str | None]:
    """Look up the value used by the rule.

    Returns ``(value_or_None, metric_label, error_message_or_None)``. The
    error message is non-None only for zone-scoped rules whose zone is
    missing — callers surface it in ``unassessed_thresholds``.
    """
    source, err = _resolve_field_source(metrics, rule)
    if err is not None:
        return None, "", err
    assert source is not None  # narrowed by err check

    field_obj = _get_field_obj(source, rule.metric_field)
    if field_obj is None:
        return None, "", None

    stat = rule.metric_stat
    if stat in ("max", "mean", "p50", "p90", "p95", "p99"):
        v = field_obj.get(stat)
        return (v if v is not None else None,
                f"{rule.metric_field}_{stat}",
                None)

    if stat.startswith("vfat:"):
        try:
            threshold_num = _parse_vfat_threshold(stat)
        except ValueError:
            return None, "", None
        # Try raw_values first; fall back to embedded values key. raw_values
        # is whole-domain — for zone-scoped vfat rules, only the embedded
        # zone-stats `values` key works (no current rules exercise this path,
        # but the logic is symmetrical for future use).
        values = None
        if rule.zone_name is None and raw_values is not None:
            values = raw_values.get(rule.metric_field)
        if values is None:
            values = field_obj.get("values")
        if values is None:
            return None, f"{rule.metric_field}_vfat_above_{threshold_num}", None
        fraction = volume_fraction_above(values, threshold_num)
        return fraction, f"{rule.metric_field}_vfat_above_{threshold_num}", None

    return None, "", None


def compute_verdict(
    metrics: dict,
    thresholds: dict,
    sim_fidelity: float = 0.7,
    raw_values: dict | None = None,
    user_parameters: dict | None = None,
    geometric_descriptors: dict | None = None,
) -> DeterministicVerdict:
    """Score every applicable rule and produce a deterministic verdict.

    metrics: dict from extract_metrics() (via _metrics_to_dict in biology.py).
             Each field has min/max/mean keys plus Phase A percentile + spatial
             keys (p50, p90, p95, p99, centroid_xy_above_p95,
             largest_cluster_n_cells_above_p95).
    thresholds: dict loaded from species thresholds.json.
    sim_fidelity: max-confidence cap for the simulation type.
                  0.7 for current MVP (2D depth-averaged single-phase).
    raw_values: optional dict mapping field name → list of per-cell values.
                Required for `vfat:*` rules; may be omitted otherwise. If a
                vfat rule has no raw values available, it surfaces in
                `unassessed_thresholds` rather than failing silently.
    user_parameters: optional dict from the input JSON's `user_parameters`
                block. Required for `rule_kind: pocket_count` rules whose
                threshold value is sourced from a user_parameters key
                (subtask 28). Other rule_kinds ignore this argument.
    geometric_descriptors: optional dict from
                ``case_dir/geometric_descriptors.json`` (subtask 47).
                Required for ``rule_kind: patch_attraction`` rules that
                derive a width threshold from the STL-measured slot.
                Other rule_kinds ignore this argument.
    """
    drivers: list[Driver] = []
    unassessed: list[str] = []

    for rule in RULES:
        group = thresholds.get(rule.threshold_group)
        if not group:
            continue
        threshold_obj = group.get(rule.threshold_name)
        if not threshold_obj:
            continue

        if "_placeholder_note" in threshold_obj:
            unassessed.append(
                f"{rule.threshold_name} not assessed — metric extraction not yet implemented"
            )
            continue

        # Subtask 19b — when the threshold has rule_kind=feature_predicate,
        # dispatch to the feature evaluator instead of the legacy path-based
        # _resolve_metric. Other rule_kind values fall through unchanged.
        if threshold_obj.get("rule_kind") == "feature_predicate":
            driver, fp_err = _evaluate_feature_predicate(rule, threshold_obj, metrics)
            if fp_err is not None:
                if fp_err not in unassessed:
                    unassessed.append(fp_err)
                continue
            assert driver is not None  # narrowed by err check
            drivers.append(driver)
            continue

        # Subtask 28 — pocket_count rule consumes `metrics.pockets` (the Z1
        # lasso output) and compares the detected count against a value
        # sourced from `user_parameters` (typically `pool_count`).
        if threshold_obj.get("rule_kind") == "pocket_count":
            driver, pc_err = _evaluate_pocket_count(
                rule, threshold_obj, metrics, user_parameters,
            )
            if pc_err is not None:
                if pc_err not in unassessed:
                    unassessed.append(pc_err)
                continue
            assert driver is not None
            drivers.append(driver)
            continue

        # Subtask 29 — patch_attraction rule consumes
        # `metrics.patches.<patch>.{attraction_velocity_mps, attraction_width_m}`
        # and the species fork_length to compute the width threshold (subtask 53).
        if threshold_obj.get("rule_kind") == "patch_attraction":
            driver, pa_err = _evaluate_patch_attraction(
                rule, threshold_obj, thresholds, metrics, user_parameters,
            )
            if pa_err is not None:
                if pa_err not in unassessed:
                    unassessed.append(pa_err)
                continue
            assert driver is not None
            drivers.append(driver)
            continue

        metric_value, metric_label, err = _resolve_metric(metrics, raw_values, rule)
        if err is not None:
            if err not in unassessed:
                unassessed.append(err)
            continue
        if metric_value is None:
            zone_suffix = f" in zone '{rule.zone_name}'" if rule.zone_name else ""
            unassessed.append(
                f"{rule.threshold_name} not assessed — metric "
                f"'{rule.metric_field}.{rule.metric_stat}'{zone_suffix} not in extracted metrics"
            )
            continue

        units = threshold_obj.get("units", "")
        source = threshold_obj.get("source", "unknown")
        confidence = threshold_obj.get("confidence", "medium")

        if rule.metric_stat.startswith("vfat:"):
            driver = _score_vfat(rule, threshold_obj, metric_value, source, confidence)
        else:
            driver = _score_legacy(
                rule, threshold_obj, metric_value, units, source, confidence,
                metric_label=metric_label,
            )

        from dataclasses import replace

        # Attach spatial summary for p95/p99/vfat drivers — read from the same
        # source the metric came from (zone-scoped if zone_name set).
        if (rule.metric_stat in ("p95", "p99")
                or rule.metric_stat.startswith("vfat:")):
            spatial_source, _ = _resolve_field_source(metrics, rule)
            if spatial_source is not None:
                field_obj = _get_field_obj(spatial_source, rule.metric_field) or {}
                centroid = field_obj.get("centroid_xy_above_p95")
                cluster = field_obj.get("largest_cluster_n_cells_above_p95")
                if centroid is not None or cluster is not None:
                    driver = replace(
                        driver,
                        spatial_centroid_xy=(tuple(centroid) if centroid is not None else None),
                        spatial_cluster_n_cells=(int(cluster) if cluster is not None else None),
                    )

        # Always tag the driver with its zone (None for whole-domain rules)
        driver = replace(driver, zone_name=rule.zone_name)

        drivers.append(driver)

    # Surface placeholders in groups we did iterate
    for group_name, group in thresholds.items():
        if not isinstance(group, dict):
            continue
        for tname, tobj in group.items():
            if not isinstance(tobj, dict):
                continue
            if "_placeholder_note" not in tobj:
                continue
            msg = f"{tname} not assessed — metric extraction not yet implemented"
            if msg not in unassessed:
                unassessed.append(msg)

    verdict = _verdict_from_drivers(drivers)
    confidence = _compute_confidence(
        drivers, sim_fidelity,
        scaffold_state=bool(thresholds.get("_scaffold_state")),
    )
    screening_only = confidence <= 0.7

    return DeterministicVerdict(
        verdict=verdict,
        confidence=confidence,
        screening_only=screening_only,
        drivers=drivers,
        unassessed_thresholds=unassessed,
        sim_fidelity=sim_fidelity,
    )
